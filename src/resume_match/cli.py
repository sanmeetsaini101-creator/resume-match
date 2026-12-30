"""Run an analysis locally against Amazon Bedrock - no deployment needed.

  python -m resume_match --resume my_resume.pdf --job job_posting.txt
  python -m resume_match --resume my_resume.pdf --job job_posting.txt --json result.json

Uses your normal AWS credentials (aws configure / AWS_PROFILE). The region must be one where the
inference profile is available (for the default us.* profile: ca-central-1, us-east-1, us-east-2, us-west-2...).
"""
from __future__ import annotations

import argparse
import json
import sys
import textwrap
from pathlib import Path

from botocore.exceptions import ClientError, NoCredentialsError

from resume_match.errors import AnalysisError
from resume_match.llm import DEFAULT_MODEL_ID, JsonLLM
from resume_match.pdf_text import extract_text
from resume_match.pipeline import analyze

_ICON = {"met": "[x]", "partially_met": "[~]", "not_met": "[ ]"}


def render(result: dict) -> str:
    s, job = result["score"], result["job"]
    out = [f"\n{job['job_title']}  ({job['field']}, {job['seniority']})",
           f"MATCH SCORE: {s['overall']}/100 - {s['band_label']}"]
    if s["dealbreakers"]:
        out.append("Missing mandatory: " + "; ".join(d["requirement"] for d in s["dealbreakers"])
                   + (f"  (score capped; would be {s['uncapped']})" if s["capped_by_dealbreaker"] else ""))
    out.append("\n" + textwrap.fill(result["summary"], 100))
    out.append("\nBy category: " + ", ".join(f"{c['label']} {c['score']}%" for c in s["categories"]))
    out.append("\nRequirements  ([x] met  [~] partial  [ ] not met)")
    for r in result["requirements"]:
        tag = "MANDATORY" if r["mandatory"] else r["importance"]
        out.append(f"  {_ICON[r['status']]} {r['requirement']}  ({tag})")
        for q in r["evidence_quotes"]:
            out.append(f'        "{q}"')
    out.append("\nSuggestions")
    for i, sug in enumerate(result["suggestions"], 1):
        out.append(textwrap.fill(f"{i}. [{sug['type']}] {sug['advice']}", 100, subsequent_indent="   "))
        if sug["resume_quote"]:
            out.append(f'   on: "{sug["resume_quote"]}"')
    d = result["diagnostics"]
    out.append(f"\nmodel={d['model_id']}  tokens in/out={d['usage']['input_tokens']}/{d['usage']['output_tokens']}"
               f"  calls={d['usage']['calls']}  time={d['seconds']}s  checks: dropped_requirements="
               f"{d['dropped_requirements']} downgraded={d['downgraded_assessments']} "
               f"dropped_suggestions={d['dropped_suggestions']}")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="resume_match", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--resume", required=True, type=Path, help="resume PDF")
    ap.add_argument("--job", required=True, type=Path, help="job posting as a .txt file")
    ap.add_argument("--region", default=None, help="AWS region (default: your configured region)")
    ap.add_argument("--model", default=DEFAULT_MODEL_ID, help="Bedrock inference profile id")
    ap.add_argument("--json", type=Path, help="also write the full result as JSON")
    a = ap.parse_args(argv)

    try:
        resume = extract_text(a.resume.read_bytes())
        result = analyze(resume.text, a.job.read_text(encoding="utf-8"), JsonLLM(model_id=a.model, region=a.region, throttle_retries=6),
                         resume_truncated=resume.truncated)
    except AnalysisError as err:
        print(f"Error ({err.code}): {err.user_message}", file=sys.stderr)
        if err.detail and err.detail != err.user_message:
            print(f"  detail: {err.detail}", file=sys.stderr)
        return 2
    except NoCredentialsError:
        print("Error: no AWS credentials found. Run `aws configure` (or set AWS_PROFILE) first.", file=sys.stderr)
        return 3
    except ClientError as err:
        e = err.response.get("Error", {})
        print(f"AWS error ({e.get('Code')}): {e.get('Message')}", file=sys.stderr)
        return 3
    print(render(result))
    if a.json:
        a.json.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(f"\nFull result written to {a.json}")
    return 0
