"""Lambda handlers against moto (emulated DynamoDB + S3), following the exact payload shapes the
state machine passes (see statemachine/analysis.asl.json)."""
import json

import boto3
import pytest
from conftest import make_pdf
from fakes import JOB_TEXT, fake_client
from moto import mock_aws

import handlers.api as api
import handlers.steps as steps
from resume_match.llm import JsonLLM

BUCKET = "uploads-test"


@pytest.fixture
def aws(monkeypatch):
    with mock_aws():
        monkeypatch.setenv("TABLE_NAME", "t")
        monkeypatch.setenv("UPLOADS_BUCKET", BUCKET)
        monkeypatch.setenv("AWS_REGION", "ca-central-1")
        monkeypatch.setenv("DAILY_ANALYSIS_LIMIT", "3")
        monkeypatch.setenv("PER_IP_DAILY_LIMIT", "2")
        monkeypatch.setenv("IP_HASH_SALT", "salt")
        monkeypatch.setenv("MODEL_ID", "us.anthropic.claude-haiku-4-5-20251001-v1:0")
        ddb = boto3.resource("dynamodb", region_name="ca-central-1")
        table = ddb.create_table(TableName="t", KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}],
                                 AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}],
                                 BillingMode="PAY_PER_REQUEST")
        s3 = boto3.client("s3", region_name="ca-central-1")
        s3.create_bucket(Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": "ca-central-1"})
        for mod in (api, steps):
            monkeypatch.setattr(mod, "_table", None)
            monkeypatch.setattr(mod, "_s3", None)
        # every JsonLLM created by the step handlers talks to the fake model
        monkeypatch.setattr(steps, "JsonLLM", lambda: JsonLLM(model_id="m", client=fake_client()))
        yield table, s3


def post(body, ip="1.2.3.4"):
    return api.handler({"routeKey": "POST /analyses", "body": json.dumps(body),
                        "requestContext": {"http": {"sourceIp": ip}}}, None)


def get(analysis_id):
    r = api.handler({"routeKey": "GET /analyses/{id}", "pathParameters": {"id": analysis_id}}, None)
    return r["statusCode"], json.loads(r["body"])


def s3_event(key):
    return {"detail": {"bucket": {"name": BUCKET}, "object": {"key": key}}}


def run_workflow(state):
    """Replays the state machine's data flow for the happy path."""
    req_out = steps.requirements({"job_text": state["job_text"]}, None)
    assess_out = steps.assess({"resume_text": state["resume_text"], "requirements": req_out["step1"]["requirements"]}, None)
    score_out = steps.score({"requirements": req_out["step1"]["requirements"],
                             "assessments": assess_out["assessments"]}, None)
    suggest_out = steps.suggest({"resume_text": state["resume_text"], "job": req_out["step1"]["job"],
                                 "requirements": score_out["requirements"]}, None)
    return steps.finalize({**{k: state[k] for k in ("analysis_id", "bucket", "key", "cache_key", "started",
                                                     "resume_truncated")},
                           "req_out": req_out, "assess_out": {"usage": assess_out["usage"]},
                           "score_out": score_out, "suggest_out": suggest_out}, None)


def create_and_upload(s3, pdf=None):
    r = post({"job_text": JOB_TEXT})
    assert r["statusCode"] == 201, r
    body = json.loads(r["body"])
    key = body["upload"]["fields"]["key"]
    s3.put_object(Bucket=BUCKET, Key=key, Body=pdf or make_pdf())
    return body["analysis_id"], key


# ---------------------------------------------------------------- API
def test_create_returns_regional_sigv4_presigned_post(aws):
    body = json.loads(post({"job_text": JOB_TEXT})["body"])
    up = body["upload"]
    assert up["url"] == f"https://{BUCKET}.s3.ca-central-1.amazonaws.com/"
    assert up["fields"]["key"] == f"uploads/{body['analysis_id']}.pdf"
    assert up["fields"]["x-amz-algorithm"] == "AWS4-HMAC-SHA256"
    policy = json.loads(__import__("base64").b64decode(up["fields"]["policy"]))
    assert ["content-length-range", 1, 5 * 1024 * 1024] in policy["conditions"]
    assert get(body["analysis_id"]) == (200, {"analysis_id": body["analysis_id"], "status": "AWAITING_UPLOAD"})


@pytest.mark.parametrize("payload,code", [({"job_text": "short"}, "JOB_TOO_SHORT"), ([1, 2], "JOB_TOO_SHORT")])
def test_create_validates_input(aws, payload, code):
    r = post(payload)
    assert r["statusCode"] == 400 and json.loads(r["body"])["error"]["code"] == code


def test_per_ip_and_global_daily_limits(aws):
    assert [post({"job_text": JOB_TEXT}, ip="9.9.9.9")["statusCode"] for _ in range(3)] == [201, 201, 429]
    assert post({"job_text": JOB_TEXT}, ip="8.8.8.8")["statusCode"] == 201   # 3rd overall: global limit is 3
    assert post({"job_text": JOB_TEXT}, ip="7.7.7.7")["statusCode"] == 429   # global limit reached


def test_get_rejects_bad_ids(aws):
    assert get("../../etc")[0] == 404 and get("a" * 32)[0] == 404


# ---------------------------------------------------------------- workflow
def test_happy_path_end_to_end(aws):
    _, s3 = aws
    analysis_id, key = create_and_upload(s3)
    state = steps.start(s3_event(key), None)
    assert state["done"] is False and state["input_error"] is None and "PointClickCare" in state["resume_text"]
    assert get(analysis_id)[1]["status"] == "PROCESSING"

    run_workflow(state)
    code, body = get(analysis_id)
    assert body["status"] == "COMPLETE" and body["result"]["score"]["overall"] == 86
    assert body["result"]["diagnostics"]["usage"]["calls"] == 3
    assert "Contents" not in s3.list_objects_v2(Bucket=BUCKET)           # resume deleted
    item = aws[0].get_item(Key={"pk": f"ANALYSIS#{analysis_id}"})["Item"]
    assert "job_text" not in item                                         # job text removed after completion


def test_duplicate_event_is_ignored(aws):
    _, s3 = aws
    _, key = create_and_upload(s3)
    assert steps.start(s3_event(key), None)["skip"] is False
    assert steps.start(s3_event(key), None)["skip"] is True


def test_unexpected_key_is_ignored(aws):
    assert steps.start(s3_event("uploads/../../x.pdf"), None)["skip"] is True


def test_same_resume_and_job_served_from_cache(aws):
    _, s3 = aws
    _, key1 = create_and_upload(s3)
    run_workflow(steps.start(s3_event(key1), None))
    analysis2, key2 = create_and_upload(s3)
    state = steps.start(s3_event(key2), None)
    assert state["done"] is True
    body = get(analysis2)[1]
    assert body["status"] == "COMPLETE" and body["result"]["diagnostics"]["cached"] is True
    assert body["result"]["score"]["overall"] == 86


def test_bad_pdf_reports_friendly_error_and_is_a_user_problem(aws):
    _, s3 = aws
    analysis_id, key = create_and_upload(s3, pdf=make_pdf(text=False))
    state = steps.start(s3_event(key), None)
    assert state["input_error"]["code"] == "NO_TEXT"
    out = steps.fail(state, None)
    assert out["user_problem"] is True
    body = get(analysis_id)[1]
    assert body["status"] == "FAILED" and "scanned" in body["error"]["message"]
    assert "Contents" not in s3.list_objects_v2(Bucket=BUCKET)


def test_lambda_error_cause_is_translated(aws):
    _, s3 = aws
    analysis_id, key = create_and_upload(s3)
    state = steps.start(s3_event(key), None)
    # What Step Functions puts in ResultPath $.error when a Lambda raises ModelOutputError
    cause = {"errorMessage": json.dumps({"code": "NO_REQUIREMENTS", "message": "No clear requirements were found."}),
             "errorType": "ModelOutputError", "stackTrace": []}
    out = steps.fail({**state, "error": {"Error": "ModelOutputError", "Cause": json.dumps(cause)}}, None)
    assert out["user_problem"] is False
    assert get(analysis_id)[1]["error"] == {"code": "NO_REQUIREMENTS", "message": "No clear requirements were found."}


@pytest.mark.parametrize("error,code", [
    ({"Error": "States.Timeout", "Cause": ""}, "TIMEOUT"),
    ({"Error": "Lambda.Unknown", "Cause": "not json"}, "ANALYSIS_FAILED"),
    ({"Error": "KeyError", "Cause": json.dumps({"errorMessage": "'x'", "errorType": "KeyError"})}, "ANALYSIS_FAILED"),
])
def test_internal_errors_never_leak(error, code):
    err, user_problem = steps.user_error_from({"error": error})
    assert err["code"] == code and not user_problem
    assert "KeyError" not in err["message"]
