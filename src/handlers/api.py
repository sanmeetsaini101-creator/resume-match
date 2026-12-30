"""HTTP API.

POST /analyses        {"job_text": "..."} -> {"analysis_id", "upload": {"url", "fields"}}
                      The browser then uploads the PDF straight to S3 with the presigned POST
                      (size and content type are enforced by S3, not by this code). The upload
                      triggers the Step Functions workflow through EventBridge.
GET  /analyses/{id}   -> {"status": "AWAITING_UPLOAD|PROCESSING|COMPLETE|FAILED", "result"?, "error"?}

Abuse limits (the endpoint is public and every analysis costs Bedrock tokens):
API Gateway throttling + a per-day global cap + a per-day cap per client IP (IP stored only as a
salted hash, expiring after 2 days).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import uuid
from datetime import datetime, timezone

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from resume_match.errors import InputError
from resume_match.pdf_text import MAX_BYTES
from resume_match.pipeline import validate_job_text

_ID = re.compile(r"^[0-9a-f]{32}$")
ANALYSIS_TTL_SECONDS = 7 * 24 * 3600
UPLOAD_URL_SECONDS = 300

_table = None
_s3 = None


def _deps():
    global _table, _s3
    if _table is None:
        _table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
        region = os.environ["AWS_REGION"]
        # Regional endpoint + SigV4: the default presigned POST URL uses the global s3.amazonaws.com
        # host, which can redirect for new buckets outside us-east-1 (browsers fail CORS on redirects),
        # and in us-east-1 the default signs with deprecated SigV2.
        _s3 = boto3.client("s3", region_name=region, endpoint_url=f"https://s3.{region}.amazonaws.com",
                           config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}))
    return _table, _s3


def _resp(status: int, body: dict) -> dict:
    return {"statusCode": status, "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"},
            "body": json.dumps(body)}


def _error(status: int, code: str, message: str) -> dict:
    return _resp(status, {"error": {"code": code, "message": message}})


class LimitReached(Exception):
    pass


def _take(table, pk: str, limit: int, ttl: int) -> None:
    """Atomically count one use against `pk`; raise LimitReached if the limit is already used up."""
    try:
        table.update_item(
            Key={"pk": pk},
            UpdateExpression="ADD used :one SET #ttl = if_not_exists(#ttl, :ttl)",
            ConditionExpression="attribute_not_exists(used) OR used < :limit",
            ExpressionAttributeNames={"#ttl": "ttl"},
            ExpressionAttributeValues={":one": 1, ":limit": limit, ":ttl": ttl},
        )
    except ClientError as err:
        if err.response["Error"]["Code"] == "ConditionalCheckFailedException":
            raise LimitReached from err
        raise


def create_analysis(event: dict, table, s3, now: float | None = None) -> dict:
    now = now or time.time()
    try:
        body = json.loads(event.get("body") or "{}")
        if event.get("isBase64Encoded"):
            raise ValueError
    except (ValueError, json.JSONDecodeError):
        return _error(400, "BAD_REQUEST", "Request body must be JSON.")
    try:
        job_text = validate_job_text(body.get("job_text", "") if isinstance(body, dict) else "")
    except InputError as err:
        return _error(400, err.code, err.user_message)

    day = datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%d")
    expires = int(now) + 2 * 24 * 3600
    ip = event.get("requestContext", {}).get("http", {}).get("sourceIp", "unknown")
    ip_hash = hashlib.sha256(f"{os.environ['IP_HASH_SALT']}:{ip}".encode()).hexdigest()[:32]
    try:
        _take(table, f"LIMIT#ip#{ip_hash}#{day}", int(os.environ["PER_IP_DAILY_LIMIT"]), expires)
        _take(table, f"LIMIT#global#{day}", int(os.environ["DAILY_ANALYSIS_LIMIT"]), expires)
    except LimitReached:
        return _error(429, "DAILY_LIMIT_REACHED", "The daily limit for this demo has been reached. Please try tomorrow.")

    analysis_id = uuid.uuid4().hex
    table.put_item(Item={"pk": f"ANALYSIS#{analysis_id}", "status": "AWAITING_UPLOAD", "job_text": job_text,
                         "created_at": int(now), "ttl": int(now) + ANALYSIS_TTL_SECONDS})
    upload = s3.generate_presigned_post(
        Bucket=os.environ["UPLOADS_BUCKET"], Key=f"uploads/{analysis_id}.pdf",
        Fields={"Content-Type": "application/pdf"},
        Conditions=[{"Content-Type": "application/pdf"}, ["content-length-range", 1, MAX_BYTES]],
        ExpiresIn=UPLOAD_URL_SECONDS,
    )
    return _resp(201, {"analysis_id": analysis_id, "upload": upload, "max_bytes": MAX_BYTES})


def get_analysis(event: dict, table) -> dict:
    analysis_id = (event.get("pathParameters") or {}).get("id", "")
    if not _ID.match(analysis_id):
        return _error(404, "NOT_FOUND", "Analysis not found.")
    item = table.get_item(Key={"pk": f"ANALYSIS#{analysis_id}"}).get("Item")
    if not item:
        return _error(404, "NOT_FOUND", "Analysis not found or expired.")
    body = {"analysis_id": analysis_id, "status": item["status"]}
    if item["status"] == "COMPLETE":
        body["result"] = json.loads(item["result"])
    elif item["status"] == "FAILED":
        body["error"] = json.loads(item["error"])
    return _resp(200, body)


def handler(event, _context):
    table, s3 = _deps()
    route = event.get("routeKey", "")
    if route == "POST /analyses":
        return create_analysis(event, table, s3)
    if route == "GET /analyses/{id}":
        return get_analysis(event, table)
    return _error(404, "NOT_FOUND", "Unknown route.")
