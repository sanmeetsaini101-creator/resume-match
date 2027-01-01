"""Run AWS SAM's real template translator and check what CloudFormation will actually receive.

cfn-lint and `sam validate` passed while the deployed API had no CORS at all: SAM mistranslated a
conditional (!If) inside HttpApi CorsConfiguration. Browsers then failed with "Failed to fetch".
This test checks the *translated* output, so that class of bug is caught before deploying.
"""
import os
from pathlib import Path

import pytest

samtranslator = pytest.importorskip("samtranslator")
from samtranslator.translator.transform import transform  # noqa: E402
from samtranslator.yaml_helper import yaml_parse  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
POLICIES = {
    "AWSLambdaBasicExecutionRole": "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole",
    "AWSXrayWriteOnlyAccess": "arn:aws:iam::aws:policy/AWSXrayWriteOnlyAccess",
    "AWSLambdaRole": "arn:aws:iam::aws:policy/service-role/AWSLambdaRole",
}


class _Policies:
    def load(self):
        return POLICIES


@pytest.fixture(scope="module")
def translated(monkeypatch_module=None):
    os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-2")
    t = yaml_parse((ROOT / "template.yaml").read_text())
    t["Globals"]["Function"]["CodeUri"] = "s3://bucket/code.zip"          # as `sam deploy` uploads it
    t["Resources"]["AnalysisWorkflow"]["Properties"]["DefinitionUri"] = "s3://bucket/definition.json"
    return transform(t, {}, _Policies())


def test_http_api_cors_is_a_real_object(translated):
    cors = translated["Resources"]["Api"]["Properties"]["Body"]["x-amazon-apigateway-cors"]
    assert isinstance(cors, dict), f"CORS was mistranslated: {cors!r}"
    assert cors["allowOrigins"] == [{"Fn::Sub": "https://${SiteDistribution.DomainName}"}]
    assert set(cors["allowMethods"]) == {"GET", "POST"}
    assert [h.lower() for h in cors["allowHeaders"]] == ["content-type"]


def test_routes_and_per_route_throttling_survive_translation(translated):
    assert set(translated["Resources"]["Api"]["Properties"]["Body"]["paths"]) == {"/analyses", "/analyses/{id}"}
    stage = translated["Resources"]["ApiApiGatewayDefaultStage"]["Properties"]
    assert stage["RouteSettings"]["POST /analyses"]["ThrottlingRateLimit"] == 2


def test_upload_bucket_cors_allows_the_site(translated):
    rule = translated["Resources"]["UploadsBucket"]["Properties"]["CorsConfiguration"]["CorsRules"][0]
    assert rule["AllowedOrigins"] == [{"Fn::Sub": "https://${SiteDistribution.DomainName}"}]
    assert rule["AllowedMethods"] == ["POST"]
