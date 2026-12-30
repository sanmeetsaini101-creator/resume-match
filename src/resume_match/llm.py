"""Bedrock Converse client that returns schema-conforming JSON (Bedrock structured outputs).

Request shape (outputConfig.textFormat, schema passed as a JSON *string*) matches the Bedrock
Converse API in botocore >= 1.44 and the structured-outputs user guide.
"""
from __future__ import annotations

import json
import os
import random
import sys
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from botocore.config import Config
from botocore.exceptions import ClientError, ConnectTimeoutError, ReadTimeoutError

from resume_match.errors import ConfigurationError, ModelOutputError, RetryableModelError

DEFAULT_MODEL_ID = "us.anthropic.claude-haiku-4-5-20251001-v1:0"

# Modeled Converse errors (botocore service model). AccessDenied/Validation/ResourceNotFound are config
# or input problems and are not retried.
_RETRYABLE_CODES = {"ThrottlingException", "ServiceUnavailableException", "ModelNotReadyException",
                    "InternalServerException", "ModelTimeoutException", "ModelErrorException"}


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0

    def add(self, u: dict) -> None:
        self.input_tokens += int(u.get("inputTokens", 0))
        self.output_tokens += int(u.get("outputTokens", 0))
        self.calls += 1

    def to_dict(self) -> dict:
        return {"input_tokens": self.input_tokens, "output_tokens": self.output_tokens, "calls": self.calls}


@dataclass
class JsonLLM:
    model_id: str = field(default_factory=lambda: os.environ.get("MODEL_ID", DEFAULT_MODEL_ID))
    client: Any = None
    region: str | None = None
    usage: Usage = field(default_factory=Usage)
    # Retries on throttling/temporary errors. 0 in Lambda (Step Functions owns retries there);
    # the local CLI and eval runner use more, because new AWS accounts start with low Bedrock quotas.
    throttle_retries: int = 0
    sleep: Callable[[float], None] = time.sleep

    def __post_init__(self) -> None:
        if self.client is None:
            import boto3

            # A new schema can take up to ~90 s to compile on first use (Bedrock docs), so the read
            # timeout is generous. SDK retries are off (total_max_attempts=1 includes the first try, per
            # botocore's Config docs): Step Functions retries RetryableModelError, and one 180 s attempt
            # fits in the 300 s Lambda timeout, while two would not.
            self.client = boto3.client(
                "bedrock-runtime", region_name=self.region,
                config=Config(read_timeout=180, connect_timeout=10,
                              retries={"total_max_attempts": 1, "mode": "standard"}),
            )

    def generate(self, *, system: str, prompt: str, schema: dict, name: str, max_tokens: int) -> dict:
        for attempt in range(self.throttle_retries + 1):
            try:
                return self._generate_once(system=system, prompt=prompt, schema=schema, name=name,
                                           max_tokens=max_tokens)
            except RetryableModelError as err:
                if attempt == self.throttle_retries:
                    raise
                wait = min(60.0, 4.0 * 2 ** attempt) * random.uniform(0.5, 1.0)  # exponential backoff + jitter
                print(f"  Bedrock is busy ({(err.detail or '').split(':')[0]}); retrying {name} in {wait:.0f}s "
                      f"[{attempt + 1}/{self.throttle_retries}]", file=sys.stderr, flush=True)
                self.sleep(wait)
        raise AssertionError("unreachable")

    def _generate_once(self, *, system: str, prompt: str, schema: dict, name: str, max_tokens: int) -> dict:
        request = {
            "modelId": self.model_id,
            "system": [{"text": system}],
            "messages": [{"role": "user", "content": [{"text": prompt}]}],
            "inferenceConfig": {"maxTokens": max_tokens, "temperature": 0.0},
            "outputConfig": {"textFormat": {"type": "json_schema", "structure": {"jsonSchema": {
                "schema": json.dumps(schema), "name": name}}}},
        }
        try:
            resp = self.client.converse(**request)
        except ClientError as err:
            code = err.response.get("Error", {}).get("Code", "")
            if code in _RETRYABLE_CODES:
                raise RetryableModelError("The AI service is busy. Please try again in a minute.",
                                          detail=f"{code}: {err}") from err
            if code in ("AccessDeniedException", "ResourceNotFoundException"):
                # Typical causes: the one-time Anthropic use-case form hasn't been submitted, the first
                # call was made without AWS Marketplace permissions, the IAM policy doesn't cover this
                # inference profile, or the profile id isn't available in this region.
                raise ConfigurationError(
                    "The AI service isn't set up for this account yet.",
                    detail=f"{code}: {err.response.get('Error', {}).get('Message', '')} (model={self.model_id}). "
                           "See README > 'Before you deploy'.") from err
            raise
        except (ReadTimeoutError, ConnectTimeoutError) as err:
            raise RetryableModelError("The AI service took too long to respond.", detail=str(err)) from err

        self.usage.add(resp.get("usage", {}))
        stop = resp.get("stopReason")
        if stop == "max_tokens":
            raise ModelOutputError("The analysis was too long to complete. Try a shorter job posting.",
                                   code="MODEL_OUTPUT_TRUNCATED", detail=f"{name}: hit maxTokens={max_tokens}")
        if stop in ("content_filtered", "guardrail_intervened", "malformed_model_output"):
            raise ModelOutputError("The AI couldn't process this document.", detail=f"{name}: stopReason={stop}")

        text = "".join(b.get("text", "") for b in resp["output"]["message"]["content"])
        try:
            data = json.loads(text)
        except json.JSONDecodeError as err:
            raise ModelOutputError("The AI returned an unreadable response.", detail=f"{name}: {err}") from err
        if not isinstance(data, dict):
            raise ModelOutputError("The AI returned an unreadable response.", detail=f"{name}: not an object")
        return data
