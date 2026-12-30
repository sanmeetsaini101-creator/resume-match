"""JSON schemas for Bedrock structured outputs.

Bedrock's supported subset (verified against the docs, Dec 2026) shapes these schemas:
- every object must set "additionalProperties": false
- no minimum/maximum/minLength/maxLength/multipleOf; minItems only 0 or 1
- at most 12 optional properties in total  -> every property here is required
So length and count limits are enforced in code (see pipeline.py), not in the schema.
tests/test_schemas.py checks these rules so a future edit can't break them silently.
"""
from __future__ import annotations

CATEGORIES = ["skill", "tool", "certification_license", "education", "experience", "language", "other"]
SENIORITY = ["entry", "mid", "senior", "lead_or_manager", "executive", "unspecified"]
STATUSES = ["met", "partially_met", "not_met"]
SUGGESTION_TYPES = ["highlight", "reword", "gap"]

REQUIREMENTS_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "job_title": {"type": "string", "description": "Job title as written in the posting"},
        "field": {"type": "string", "description": "Industry or field, e.g. Healthcare, Accounting, Software"},
        "seniority": {"type": "string", "enum": SENIORITY},
        "requirements": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "requirement": {"type": "string", "description": "One requirement, stated briefly"},
                    "category": {"type": "string", "enum": CATEGORIES},
                    "importance": {"type": "string", "enum": ["required", "preferred"]},
                    "mandatory": {"type": "boolean",
                                  "description": "True only for hard gates such as a legally required licence"},
                    "source_quote": {"type": "string",
                                     "description": "Exact text copied from the posting that states this requirement"},
                },
                "required": ["requirement", "category", "importance", "mandatory", "source_quote"],
            },
        },
    },
    "required": ["job_title", "field", "seniority", "requirements"],
}

ASSESSMENT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "assessments": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "requirement_id": {"type": "string"},
                    "status": {"type": "string", "enum": STATUSES},
                    "evidence_quotes": {"type": "array", "items": {"type": "string"},
                                        "description": "Exact text copied from the resume; empty if none"},
                    "reasoning": {"type": "string", "description": "One or two sentences"},
                },
                "required": ["requirement_id", "status", "evidence_quotes", "reasoning"],
            },
        },
    },
    "required": ["assessments"],
}

SUGGESTIONS_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "summary": {"type": "string", "description": "2-3 sentence overview of fit, no numbers or scores"},
        "suggestions": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "type": {"type": "string", "enum": SUGGESTION_TYPES},
                    "requirement_id": {"type": "string", "description": "Related requirement id, or empty string"},
                    "resume_quote": {"type": "string",
                                     "description": "Exact resume text this refers to; empty string for gaps"},
                    "advice": {"type": "string"},
                },
                "required": ["type", "requirement_id", "resume_quote", "advice"],
            },
        },
    },
    "required": ["summary", "suggestions"],
}
