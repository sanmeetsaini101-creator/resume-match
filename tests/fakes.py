"""A fake Bedrock runtime client that returns canned structured outputs by schema name."""
import copy
import json

from botocore.exceptions import ClientError


class FakeBedrock:
    def __init__(self, responses: dict, stop_reason="end_turn", error_code=None):
        self.responses, self.stop_reason, self.error_code = responses, stop_reason, error_code
        self.calls = []

    def converse(self, **kwargs):
        self.calls.append(copy.deepcopy(kwargs))
        if self.error_code:
            raise ClientError({"Error": {"Code": self.error_code, "Message": "x"}}, "Converse")
        name = kwargs["outputConfig"]["textFormat"]["structure"]["jsonSchema"]["name"]
        body = self.responses[name]
        text = body if isinstance(body, str) else json.dumps(body)
        return {"output": {"message": {"role": "assistant", "content": [{"text": text}]}},
                "stopReason": self.stop_reason, "usage": {"inputTokens": 1000, "outputTokens": 200}}


JOB_TEXT = """Registered Practical Nurse - Long-Term Care (fictional posting)
We are hiring an RPN for our Toronto home.
Requirements:
- Current registration with the College of Nurses of Ontario (RPN) is mandatory.
- 2+ years of long-term care experience.
- Experience with PointClickCare documentation.
- Valid BLS/CPR certification.
Assets:
- Wound care certification is an asset.
- French language skills are an asset.
"""

REQUIREMENTS = {
    "job_title": "Registered Practical Nurse - Long-Term Care", "field": "Healthcare", "seniority": "mid",
    "requirements": [
        {"requirement": "RPN registration with CNO", "category": "certification_license", "importance": "required",
         "mandatory": True, "source_quote": "Current registration with the College of Nurses of Ontario (RPN) is mandatory."},
        {"requirement": "2+ years long-term care experience", "category": "experience", "importance": "required",
         "mandatory": False, "source_quote": "2+ years of long-term care experience"},
        {"requirement": "PointClickCare documentation", "category": "tool", "importance": "required",
         "mandatory": False, "source_quote": "Experience with PointClickCare documentation"},
        {"requirement": "BLS/CPR certification", "category": "certification_license", "importance": "required",
         "mandatory": False, "source_quote": "Valid BLS/CPR certification."},
        {"requirement": "Wound care certification", "category": "certification_license", "importance": "preferred",
         "mandatory": False, "source_quote": "Wound care certification is an asset."},
        {"requirement": "French language", "category": "language", "importance": "preferred",
         "mandatory": False, "source_quote": "French language skills are an asset."},
        # hallucinated requirement: quote is not in the posting -> must be dropped
        {"requirement": "Master's degree in nursing", "category": "education", "importance": "required",
         "mandatory": False, "source_quote": "Master's degree in Nursing required"},
        # duplicate -> merged
        {"requirement": "PointClickCare documentation", "category": "tool", "importance": "required",
         "mandatory": False, "source_quote": "Experience with PointClickCare documentation"},
    ],
}

ASSESSMENT = {"assessments": [
    {"requirement_id": "r1", "status": "met", "evidence_quotes": ["RPN, College of Nurses of Ontario"],
     "reasoning": "Registered."},
    {"requirement_id": "r2", "status": "met", "evidence_quotes": ["Practical Nurse, Lakeview Long-Term Care, 2021 - present"],
     "reasoning": "Since 2021."},
    {"requirement_id": "r3", "status": "met", "evidence_quotes": ["documented care in PointClickCare"],
     "reasoning": "Uses it."},
    {"requirement_id": "r4", "status": "met", "evidence_quotes": ["BLS / CPR for Healthcare Providers, 2025"],
     "reasoning": "Current."},
    # claims a wound-care certification with a quote that is NOT in the resume -> downgraded to not_met
    {"requirement_id": "r5", "status": "met", "evidence_quotes": ["Certified Wound Care Specialist (2024)"],
     "reasoning": "Certified."},
    # r6 (French) intentionally omitted by the model -> not_met / not_assessed
    {"requirement_id": "r99", "status": "met", "evidence_quotes": [], "reasoning": "unknown id"},
]}

SUGGESTIONS = {"summary": "Strong fit for the core clinical requirements.", "suggestions": [
    {"type": "highlight", "requirement_id": "r3", "resume_quote": "documented care in PointClickCare",
     "advice": "Move your PointClickCare experience into your summary."},
    {"type": "reword", "requirement_id": "r2",
     "resume_quote": "Administered medications to 30 residents per shift and documented care in PointClickCare.",
     "advice": "Administered medications for 30 long-term care residents per shift; documented all care in PointClickCare."},
    # invents a number (45) -> dropped
    {"type": "reword", "requirement_id": "r2", "resume_quote": "Led wound-care rounds and trained 4 new staff on infection-control procedures.",
     "advice": "Led wound-care rounds for 45 residents and trained 4 new staff."},
    # quote not in resume -> dropped
    {"type": "highlight", "requirement_id": "", "resume_quote": "Managed a team of 12 nurses", "advice": "Highlight leadership."},
    {"type": "gap", "requirement_id": "r5", "resume_quote": "ignored", "advice": "Consider a wound care certificate course."},
    # gap for a requirement that is met -> dropped
    {"type": "gap", "requirement_id": "r1", "resume_quote": "", "advice": "Get registered."},
]}


def fake_client(**overrides):
    responses = {"job_requirements": REQUIREMENTS, "resume_assessment": ASSESSMENT, "resume_suggestions": SUGGESTIONS}
    responses.update(overrides)
    return FakeBedrock(responses)
