"""Enforce Bedrock structured-output limits on our schemas (from the Bedrock user guide):
every object has additionalProperties=false; no min/max/minLength/maxLength/multipleOf; minItems in {0,1};
<= 12 optional properties overall (we use none); <= 16 properties using type arrays / anyOf."""
import json

import pytest

from resume_match.schemas import ASSESSMENT_SCHEMA, REQUIREMENTS_SCHEMA, SUGGESTIONS_SCHEMA

UNSUPPORTED = {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf",
               "minLength", "maxLength", "maxItems", "uniqueItems", "patternProperties"}


def walk(node, path="$"):
    yield path, node
    if isinstance(node, dict):
        for k, v in node.get("properties", {}).items():
            yield from walk(v, f"{path}.{k}")
        if "items" in node:
            yield from walk(node["items"], f"{path}[]")


@pytest.mark.parametrize("schema", [REQUIREMENTS_SCHEMA, ASSESSMENT_SCHEMA, SUGGESTIONS_SCHEMA])
def test_schema_respects_bedrock_limits(schema):
    optional = union_like = 0
    for path, node in walk(schema):
        assert not (UNSUPPORTED & node.keys()), f"{path} uses unsupported keyword"
        if node.get("minItems", 0) not in (0, 1):
            pytest.fail(f"{path}: minItems must be 0 or 1")
        if isinstance(node.get("type"), list) or "anyOf" in node:
            union_like += 1
        if node.get("type") == "object":
            assert node.get("additionalProperties") is False, f"{path} must set additionalProperties=false"
            optional += len(set(node["properties"]) - set(node.get("required", [])))
    assert optional == 0 and union_like <= 16
    json.loads(json.dumps(schema))  # serializable as the string Bedrock expects
