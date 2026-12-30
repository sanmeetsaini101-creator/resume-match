import json

import pytest
from fakes import FakeBedrock

from resume_match.errors import ModelOutputError, RetryableModelError
from resume_match.llm import JsonLLM
from resume_match.schemas import REQUIREMENTS_SCHEMA


def gen(client):
    return JsonLLM(model_id="m", client=client).generate(system="s", prompt="p", schema=REQUIREMENTS_SCHEMA,
                                                         name="job_requirements", max_tokens=100)


def test_request_uses_structured_outputs():
    client = FakeBedrock({"job_requirements": {"ok": 1}})
    assert gen(client) == {"ok": 1}
    req = client.calls[0]
    fmt = req["outputConfig"]["textFormat"]
    assert fmt["type"] == "json_schema"
    assert json.loads(fmt["structure"]["jsonSchema"]["schema"]) == REQUIREMENTS_SCHEMA  # sent as a string
    assert req["inferenceConfig"] == {"maxTokens": 100, "temperature": 0.0}
    assert req["system"] == [{"text": "s"}]


def test_truncated_output_is_an_error_not_partial_json():
    with pytest.raises(ModelOutputError) as e:
        gen(FakeBedrock({"job_requirements": '{"requirements": ['}, stop_reason="max_tokens"))
    assert e.value.code == "MODEL_OUTPUT_TRUNCATED"


@pytest.mark.parametrize("code,exc", [("ThrottlingException", RetryableModelError),
                                      ("ModelErrorException", RetryableModelError)])
def test_retryable_errors(code, exc):
    with pytest.raises(exc):
        gen(FakeBedrock({}, error_code=code))


@pytest.mark.parametrize("code", ["AccessDeniedException", "ResourceNotFoundException"])
def test_setup_problems_get_an_actionable_error(code):
    from resume_match.errors import ConfigurationError
    with pytest.raises(ConfigurationError) as e:
        gen(FakeBedrock({}, error_code=code))
    assert not e.value.retryable and "README" in e.value.detail


def test_other_client_errors_propagate():
    from botocore.exceptions import ClientError
    with pytest.raises(ClientError):
        gen(FakeBedrock({}, error_code="ValidationException"))


def test_usage_accumulates():
    llm = JsonLLM(model_id="m", client=FakeBedrock({"a": {}, "b": {}}))
    llm.generate(system="s", prompt="p", schema={}, name="a", max_tokens=1)
    llm.generate(system="s", prompt="p", schema={}, name="b", max_tokens=1)
    assert llm.usage.to_dict() == {"input_tokens": 2000, "output_tokens": 400, "calls": 2}


def test_request_is_valid_against_the_real_bedrock_api_model():
    """botocore's Stubber validates our parameters against the actual bedrock-runtime service model."""
    import boto3
    from botocore.stub import Stubber

    client = boto3.client("bedrock-runtime", region_name="ca-central-1")
    with Stubber(client) as stub:
        stub.add_response("converse", {
            "output": {"message": {"role": "assistant", "content": [{"text": '{"job_title": "x"}'}]}},
            "stopReason": "end_turn",
            "usage": {"inputTokens": 10, "outputTokens": 5, "totalTokens": 15},
            "metrics": {"latencyMs": 100},
        })
        out = JsonLLM(model_id="us.anthropic.claude-haiku-4-5-20251001-v1:0", client=client).generate(
            system="s", prompt="p", schema=REQUIREMENTS_SCHEMA, name="job_requirements", max_tokens=4000)
    assert out == {"job_title": "x"}


def test_sdk_makes_exactly_one_attempt_so_lambda_timeout_holds():
    """One 180 s read fits in the 300 s Lambda timeout; Step Functions owns retries."""
    from unittest import mock

    from botocore.exceptions import ReadTimeoutError

    llm = JsonLLM(model_id="m", region="ca-central-1")
    cfg = llm.client.meta.config
    assert cfg.read_timeout == 180 and cfg.retries["total_max_attempts"] == 1
    calls = []

    def boom(*a, **k):
        calls.append(1)
        raise ReadTimeoutError(endpoint_url="https://bedrock-runtime.ca-central-1.amazonaws.com")

    with mock.patch("botocore.httpsession.URLLib3Session.send", side_effect=boom):
        with pytest.raises(RetryableModelError):
            llm.generate(system="s", prompt="p", schema={}, name="x", max_tokens=1)
    assert len(calls) == 1


def test_local_runs_retry_throttling_with_backoff():
    from botocore.exceptions import ClientError

    class Flaky:
        def __init__(self):
            self.n = 0

        def converse(self, **kw):
            self.n += 1
            if self.n < 3:
                raise ClientError({"Error": {"Code": "ThrottlingException", "Message": "Too many requests"}}, "Converse")
            return {"output": {"message": {"content": [{"text": "{}"}]}}, "stopReason": "end_turn", "usage": {}}

    waits = []
    llm = JsonLLM(model_id="m", client=Flaky(), throttle_retries=6, sleep=waits.append)
    assert llm.generate(system="s", prompt="p", schema={}, name="x", max_tokens=1) == {}
    assert len(waits) == 2 and waits[1] > waits[0] * 0.9 / 2  # backoff grows (with jitter)
    # Lambda default: no in-process retries
    with pytest.raises(RetryableModelError):
        JsonLLM(model_id="m", client=FakeBedrock({}, error_code="ThrottlingException")).generate(
            system="s", prompt="p", schema={}, name="x", max_tokens=1)
