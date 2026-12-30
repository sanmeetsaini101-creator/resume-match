"""Step Functions task handlers. Thin wrappers around resume_match.pipeline.

Error contract: pipeline errors are AnalysisError subclasses whose str() is {"code","message"} JSON.
Lambda reports the class name as the error type (so Step Functions can Retry on
"RetryableModelError") and str() as the message (so the failure handler can show it).
"""
from __future__ import annotations

import json
import logging
import os
import re
import time

import boto3

from resume_match import pipeline
from resume_match.errors import AnalysisError, InputError
from resume_match.llm import JsonLLM
from resume_match.pdf_text import extract_text

log = logging.getLogger()
log.setLevel(logging.INFO)

_KEY = re.compile(r"^uploads/([0-9a-f]{32})\.pdf$")
CACHE_TTL_SECONDS = 7 * 24 * 3600
_table = _s3 = None


def _deps():
    global _table, _s3
    if _table is None:
        _table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
        _s3 = boto3.client("s3")
    return _table, _s3


def _logged(fn):
    def wrapper(event, context):
        try:
            return fn(event, context)
        except AnalysisError as err:
            log.warning(json.dumps({"step": fn.__name__, "code": err.code, "detail": err.detail}))
            raise
    wrapper.__name__ = fn.__name__
    return wrapper


def _complete(table, s3, analysis_id: str, bucket: str, key: str, result: dict) -> None:
    table.update_item(
        Key={"pk": f"ANALYSIS#{analysis_id}"},
        UpdateExpression="SET #s = :s, #r = :r, completed_at = :t REMOVE job_text",
        ExpressionAttributeNames={"#s": "status", "#r": "result"},
        ExpressionAttributeValues={":s": "COMPLETE", ":r": json.dumps(result), ":t": int(time.time())},
    )
    s3.delete_object(Bucket=bucket, Key=key)  # resume PDF is not kept after analysis


# ------------------------------------------------------------------ 1. load + validate inputs
@_logged
def start(event, _context):
    table, s3 = _deps()
    bucket, key = event["detail"]["bucket"]["name"], event["detail"]["object"]["key"]
    m = _KEY.match(key)
    if not m:
        return {"skip": True, "reason": "unexpected key"}
    analysis_id = m.group(1)

    # EventBridge delivers at least once: only the first event moves AWAITING_UPLOAD -> PROCESSING.
    try:
        item = table.update_item(
            Key={"pk": f"ANALYSIS#{analysis_id}"},
            UpdateExpression="SET #s = :p, started_at = :t",
            ConditionExpression="#s = :a",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":p": "PROCESSING", ":a": "AWAITING_UPLOAD", ":t": int(time.time())},
            ReturnValues="ALL_NEW",
        )["Attributes"]
    except table.meta.client.exceptions.ConditionalCheckFailedException:
        return {"skip": True, "reason": "duplicate or unknown analysis"}

    base = {"analysis_id": analysis_id, "bucket": bucket, "key": key, "skip": False}
    try:
        data = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
        resume = extract_text(data)
    except InputError as err:
        # Report through the normal failure path with the user-facing message.
        return {**base, "done": False, "input_error": err.to_dict()}

    model_id = os.environ["MODEL_ID"]
    ckey = pipeline.cache_key(resume.text, item["job_text"], model_id)
    cached = table.get_item(Key={"pk": f"CACHE#{ckey}"}).get("Item")
    if cached:
        result = json.loads(cached["result"])
        result["diagnostics"]["cached"] = True
        _complete(table, s3, analysis_id, bucket, key, result)
        return {**base, "done": True}

    return {**base, "done": False, "input_error": None, "resume_text": resume.text,
            "resume_truncated": resume.truncated, "job_text": item["job_text"], "cache_key": ckey,
            "started": time.time()}


# ------------------------------------------------------------------ 2-5. pipeline steps
@_logged
def requirements(event, _context):
    llm = JsonLLM()
    step1 = pipeline.extract_requirements(event["job_text"], llm)
    return {"step1": step1, "usage": llm.usage.to_dict()}


@_logged
def assess(event, _context):
    llm = JsonLLM()
    out = pipeline.assess(event["resume_text"], event["requirements"], llm)
    return {"assessments": out["assessments"], "usage": llm.usage.to_dict()}


@_logged
def score(event, _context):
    return pipeline.merge_and_score(event["requirements"], event["assessments"])


@_logged
def suggest(event, _context):
    llm = JsonLLM()
    step4 = pipeline.suggest(event["resume_text"], event["job"], event["requirements"], llm)
    return {"step4": step4, "usage": llm.usage.to_dict()}


# ------------------------------------------------------------------ 6. save
@_logged
def finalize(event, _context):
    table, s3 = _deps()
    usage = pipeline.sum_usage(event["req_out"]["usage"], event["assess_out"]["usage"], event["suggest_out"]["usage"])
    result = pipeline.build_result(
        event["req_out"]["step1"], event["score_out"], event["suggest_out"]["step4"],
        model_id=os.environ["MODEL_ID"], usage=usage, resume_truncated=event["resume_truncated"],
        seconds=time.time() - event["started"])
    result["diagnostics"]["cached"] = False
    _complete(table, s3, event["analysis_id"], event["bucket"], event["key"], result)
    table.put_item(Item={"pk": f"CACHE#{event['cache_key']}", "result": json.dumps(result),
                         "ttl": int(time.time()) + CACHE_TTL_SECONDS})
    # One structured line per analysis -> CloudWatch Logs Insights for cost/latency/quality tracking.
    log.info(json.dumps({"metric": "analysis_complete", "score": result["score"]["overall"],
                         **usage, **{k: result["diagnostics"][k] for k in
                                     ("seconds", "dropped_requirements", "downgraded_assessments", "dropped_suggestions")}}))
    return {"status": "COMPLETE"}


# ------------------------------------------------------------------ failure path
GENERIC = {"code": "ANALYSIS_FAILED", "message": "Something went wrong while analyzing. Please try again."}


def user_error_from(event: dict) -> tuple[dict, bool]:
    """Returns (error shown to the user, is_user_input_problem)."""
    if event.get("input_error"):
        return event["input_error"], True
    err = event.get("error") or {}
    name = err.get("Error", "")
    try:
        cause = json.loads(err.get("Cause") or "{}")
        msg = json.loads(cause.get("errorMessage", ""))
        if isinstance(msg, dict) and {"code", "message"} <= msg.keys():
            return {"code": msg["code"], "message": msg["message"]}, name == "InputError"
    except (ValueError, TypeError, AttributeError):
        pass
    if name == "States.Timeout":
        return {"code": "TIMEOUT", "message": "The analysis took too long. Please try again."}, False
    return GENERIC, False


def fail(event, _context):
    table, s3 = _deps()
    error, user_problem = user_error_from(event)
    if event.get("analysis_id"):
        table.update_item(
            Key={"pk": f"ANALYSIS#{event['analysis_id']}"},
            UpdateExpression="SET #s = :s, #e = :e REMOVE job_text",
            ExpressionAttributeNames={"#s": "status", "#e": "error"},
            ExpressionAttributeValues={":s": "FAILED", ":e": json.dumps(error)},
        )
        s3.delete_object(Bucket=event["bucket"], Key=event["key"])
    log.warning(json.dumps({"metric": "analysis_failed", "code": error["code"], "user_problem": user_problem,
                            "raw_error": (event.get("error") or {}).get("Error")}))
    return {"user_problem": user_problem, "error": error}
