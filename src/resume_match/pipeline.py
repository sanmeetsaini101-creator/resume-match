"""The analysis pipeline. Each step is a plain function so it can run in one process (CLI, tests)
or as separate Step Functions states (Lambda handlers call the same functions).

Every model output is post-processed in code:
  requirements -> keep only those whose source quote is really in the job posting
  assessments  -> keep only evidence quotes really in the resume; no verified evidence => not_met
  suggestions  -> highlight/reword must quote the resume; rewording may not introduce new numbers
"""
from __future__ import annotations

import hashlib
import re
import time

from resume_match import prompts, schemas
from resume_match.errors import InputError, ModelOutputError
from resume_match.evidence import ResumeIndex, normalize
from resume_match.llm import JsonLLM
from resume_match.scoring import SCORING_VERSION, score

MAX_REQUIREMENTS = 20
MAX_QUOTES = 3
MAX_SUGGESTIONS = 6
JOB_MIN_CHARS, JOB_MAX_CHARS = 100, 20_000
UNVERIFIED_REASON = "No matching text was found in your resume, so this is counted as not shown."
NOT_ASSESSED_REASON = "This requirement couldn't be checked, so it's counted as not shown."
_TEXT_CAPS = {"requirement": 200, "source_quote": 400, "reasoning": 400, "advice": 600, "resume_quote": 400,
              "summary": 800, "job_title": 150, "field": 80}


def _cap(value: str, key: str) -> str:
    value = " ".join(str(value).split())
    limit = _TEXT_CAPS.get(key)
    return value[:limit] if limit else value


def validate_job_text(job_text: str) -> str:
    text = (job_text or "").strip()
    if len(text) < JOB_MIN_CHARS:
        raise InputError("Please paste the full job posting (at least a few sentences).", code="JOB_TOO_SHORT")
    if len(text) > JOB_MAX_CHARS:
        raise InputError(f"The job posting is too long (limit {JOB_MAX_CHARS:,} characters).", code="JOB_TOO_LONG")
    return text


def cache_key(resume_text: str, job_text: str, model_id: str) -> str:
    material = "\x1f".join([normalize(resume_text), normalize(job_text), model_id,
                            prompts.PROMPT_VERSION, SCORING_VERSION])
    return hashlib.sha256(material.encode()).hexdigest()


# --------------------------------------------------------------------------- step 1
def extract_requirements(job_text: str, llm: JsonLLM) -> dict:
    data = llm.generate(system=prompts.REQUIREMENTS_SYSTEM, prompt=prompts.requirements_prompt(job_text),
                        schema=schemas.REQUIREMENTS_SCHEMA, name="job_requirements", max_tokens=4000)
    job_index = ResumeIndex(job_text)  # same verifier, applied to the posting
    kept, dropped, seen = [], [], set()
    for item in data.get("requirements", []):
        # Verify the model's full quote first; only then shorten fields for storage and display
        # (capping first could cut a word in half and make a genuine quote fail the check).
        source_ok = job_index.contains(item["source_quote"])
        req = {k: _cap(item[k], k) if isinstance(item[k], str) else item[k] for k in item}
        key = normalize(req["requirement"])
        if not key or key in seen:
            continue
        seen.add(key)
        if not source_ok:
            dropped.append(req["requirement"])
            continue
        kept.append(req)
    kept = kept[:MAX_REQUIREMENTS]
    if not kept:
        raise ModelOutputError("No clear requirements were found in this job posting. "
                               "Please paste the full posting, including the qualifications section.",
                               code="NO_REQUIREMENTS")
    for i, req in enumerate(kept, 1):
        req["id"] = f"r{i}"
    return {
        "job": {"job_title": _cap(data.get("job_title", ""), "job_title") or "Untitled role",
                "field": _cap(data.get("field", ""), "field"), "seniority": data.get("seniority", "unspecified")},
        "requirements": kept,
        "dropped_requirements": dropped,
    }


# --------------------------------------------------------------------------- step 2
def assess(resume_text: str, requirements: list[dict], llm: JsonLLM) -> dict:
    data = llm.generate(system=prompts.ASSESSMENT_SYSTEM, prompt=prompts.assessment_prompt(resume_text, requirements),
                        schema=schemas.ASSESSMENT_SCHEMA, name="resume_assessment", max_tokens=6000)
    return {"assessments": verify_assessments(resume_text, requirements, data.get("assessments", []))}


def verify_assessments(resume_text: str, requirements: list[dict], raw: list[dict]) -> dict:
    idx = ResumeIndex(resume_text)
    valid_ids = {r["id"] for r in requirements}
    out: dict[str, dict] = {}
    for a in raw:
        rid = a.get("requirement_id")
        if rid not in valid_ids or rid in out:
            continue  # unknown or duplicate id from the model
        quotes = [str(q) for q in a.get("evidence_quotes", []) if str(q).strip()]
        verified = [_cap(q, "resume_quote") for q in idx.verified(quotes)[:MAX_QUOTES]]
        status = a.get("status", "not_met")
        flags = []
        reasoning = _cap(a.get("reasoning", ""), "reasoning")
        if status != "not_met" and not verified:
            # The model's reasoning described evidence we couldn't find, so it must not be shown.
            flags.append("evidence_not_found_in_resume")
            status = "not_met"
            reasoning = UNVERIFIED_REASON
        if len(verified) < len(quotes):
            flags.append(f"{len(quotes) - len(verified)}_quote(s)_not_found")
        out[rid] = {"status": status, "evidence_quotes": verified, "reasoning": reasoning,
                    "model_status": a.get("status"), "flags": flags}
    for rid in valid_ids - out.keys():
        out[rid] = {"status": "not_met", "evidence_quotes": [], "reasoning": NOT_ASSESSED_REASON,
                    "model_status": None, "flags": ["not_assessed"]}
    return out


# --------------------------------------------------------------------------- step 3
def merge_and_score(requirements: list[dict], assessments: dict) -> dict:
    merged = [{**r, **{k: assessments[r["id"]][k] for k in ("status", "evidence_quotes", "reasoning", "flags")}}
              for r in requirements]
    return {"requirements": merged, "score": score(requirements, assessments)}


# --------------------------------------------------------------------------- step 4
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


def suggest(resume_text: str, job: dict, assessed: list[dict], llm: JsonLLM) -> dict:
    data = llm.generate(system=prompts.SUGGESTIONS_SYSTEM, prompt=prompts.suggestions_prompt(resume_text, job, assessed),
                        schema=schemas.SUGGESTIONS_SCHEMA, name="resume_suggestions", max_tokens=3000)
    return verify_suggestions(resume_text, assessed, data)


def verify_suggestions(resume_text: str, assessed: list[dict], data: dict) -> dict:
    idx = ResumeIndex(resume_text)
    resume_numbers = set(_NUMBER.findall(resume_text))
    status = {r["id"]: r["status"] for r in assessed}
    kept, dropped = [], 0
    for raw in data.get("suggestions", []):
        quote_ok = idx.contains(raw["resume_quote"])  # check the full quote before shortening
        s = {k: _cap(v, k) for k, v in raw.items()}
        rid = s["requirement_id"] if s["requirement_id"] in status else ""
        if s["type"] in ("highlight", "reword"):
            if not quote_ok:
                dropped += 1
                continue
            if s["type"] == "reword" and set(_NUMBER.findall(s["advice"])) - resume_numbers:
                dropped += 1  # rewording invented a number that isn't in the resume
                continue
        elif s["type"] == "gap":
            if rid and status[rid] == "met":
                dropped += 1  # can't be a gap if it's met
                continue
            s["resume_quote"] = ""
        s["requirement_id"] = rid
        kept.append(s)
    return {"summary": _cap(data.get("summary", ""), "summary"), "suggestions": kept[:MAX_SUGGESTIONS],
            "dropped_suggestions": dropped}


# --------------------------------------------------------------------------- whole run (CLI / tests)
def analyze(resume_text: str, job_text: str, llm: JsonLLM, *, resume_truncated: bool = False) -> dict:
    job_text = validate_job_text(job_text)
    t0 = time.time()
    step1 = extract_requirements(job_text, llm)
    step2 = assess(resume_text, step1["requirements"], llm)
    step3 = merge_and_score(step1["requirements"], step2["assessments"])
    step4 = suggest(resume_text, step1["job"], step3["requirements"], llm)
    return build_result(step1, step3, step4, model_id=llm.model_id, usage=llm.usage.to_dict(),
                        resume_truncated=resume_truncated, seconds=time.time() - t0)


def sum_usage(*usages: dict) -> dict:
    keys = ("input_tokens", "output_tokens", "calls")
    return {k: sum(int(u.get(k, 0)) for u in usages if u) for k in keys}


def build_result(step1: dict, step3: dict, step4: dict, *, model_id: str, usage: dict, resume_truncated: bool,
                 seconds: float | None = None) -> dict:
    reqs = step3["requirements"]
    return {
        "job": step1["job"],
        "score": step3["score"],
        "summary": step4["summary"],
        "requirements": reqs,
        "suggestions": step4["suggestions"],
        "diagnostics": {
            "model_id": model_id,
            "prompt_version": prompts.PROMPT_VERSION,
            "scoring_version": SCORING_VERSION,
            "usage": usage,
            "dropped_requirements": len(step1["dropped_requirements"]),
            "downgraded_assessments": sum(1 for r in reqs if "evidence_not_found_in_resume" in r["flags"]),
            "dropped_suggestions": step4["dropped_suggestions"],
            "resume_truncated": resume_truncated,
            "seconds": round(seconds, 1) if seconds is not None else None,
        },
    }
