"""Errors with a stable code and a message that is safe to show to the person using the tool."""
from __future__ import annotations

import json


class AnalysisError(Exception):
    """Base class. `code` is machine-readable; `user_message` never contains internals."""

    code = "ANALYSIS_FAILED"
    retryable = False

    def __init__(self, user_message: str, *, code: str | None = None, detail: str | None = None):
        super().__init__(detail or user_message)
        self.user_message = user_message
        if code:
            self.code = code
        self.detail = detail

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.user_message}

    def __str__(self) -> str:
        # Lambda reports str(exc) as errorMessage; Step Functions passes it to the failure handler,
        # which shows `message` to the user. Internal `detail` is logged, never returned.
        return json.dumps(self.to_dict())


class InputError(AnalysisError):
    """The person's input can't be used (bad PDF, empty job posting...). Not retryable."""

    code = "INVALID_INPUT"


class ModelOutputError(AnalysisError):
    """The model returned something unusable (truncated, failed validation)."""

    code = "MODEL_OUTPUT_INVALID"


class RetryableModelError(AnalysisError):
    """Throttling / temporary service errors. Step Functions retries on this error name."""

    code = "MODEL_TEMPORARILY_UNAVAILABLE"
    retryable = True


class ConfigurationError(AnalysisError):
    """Account/permission setup problem (model access form, IAM, wrong model id). Not retryable."""

    code = "SERVICE_NOT_CONFIGURED"
