"""Run the sample cases against real Amazon Bedrock and check expected outcomes.

  python samples/generate_samples.py
  python evals/run_eval.py --region us-east-2 [--repeat 2] [--only psw_missing_licence]

Checks per case: score inside the expected range, dealbreaker presence, expected status for key
requirements, and (with --repeat) how stable the score is across runs. Exit code 1 if any check fails.
Costs a few cents per case; token usage is printed.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from botocore.exceptions import ClientError, NoCredentialsError  # noqa: E402

from resume_match.errors import AnalysisError  # noqa: E402
from resume_match.llm import DEFAULT_MODEL_ID, JsonLLM  # noqa: E402
from resume_match.pdf_text import extract_text  # noqa: E402
from resume_match.pipeline import analyze  # noqa: E402


def check_case(case: dict, result: dict) -> list[str]:
    problems = []
    s = result["score"]
    lo, hi = case["score_range"]
    if not lo <= s["overall"] <= hi:
        problems.append(f"score {s['overall']} outside {lo}-{hi}")
    if bool(s["dealbreakers"]) != case["dealbreaker"]:
        problems.append(f"dealbreaker expected={case['dealbreaker']} got={[d['requirement'] for d in s['dealbreakers']]}")
    for chk in case["checks"]:
        matches = [r for r in result["requirements"] if chk["keyword"].lower() in r["requirement"].lower()
                   or chk["keyword"].lower() in r["source_quote"].lower()]
        if not matches:
            problems.append(f"no requirement mentioning '{chk['keyword']}' was extracted")
        elif not any(r["status"] in chk["any_of"] for r in matches):
            problems.append(f"'{chk['keyword']}': got {[r['status'] for r in matches]}, expected one of {chk['any_of']}")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--region")
    ap.add_argument("--model", default=DEFAULT_MODEL_ID)
    ap.add_argument("--repeat", type=int, default=1, help="run each case N times to measure score stability")
    ap.add_argument("--only", help="run a single case id")
    ap.add_argument("--out", type=Path, default=Path("eval-results.json"))
    ap.add_argument("--pause", type=float, default=10,
                    help="seconds to wait between analyses, to stay under new-account Bedrock quotas")
    a = ap.parse_args()

    spec = json.loads((ROOT / "evals" / "cases.json").read_text())
    cases = [c for c in spec["cases"] if not a.only or c["id"] == a.only]
    failures, records, tokens = 0, [], [0, 0]
    for case in cases:
        pdf = ROOT / "samples" / "resumes" / f"{case['resume']}.pdf"
        if not pdf.exists():
            print("Sample PDFs missing. Run: python samples/generate_samples.py")
            return 2
        resume = extract_text(pdf.read_bytes())
        job = (ROOT / "samples" / "jobs" / f"{case['job']}.txt").read_text(encoding="utf-8")
        scores, problems = [], []
        for run in range(a.repeat):
            if records or run:
                time.sleep(a.pause)
            llm = JsonLLM(model_id=a.model, region=a.region, throttle_retries=6)
            try:
                result = analyze(resume.text, job, llm)
            except AnalysisError as err:
                problems.append(f"{err.code}: {err.detail or err.user_message}")
                continue
            except NoCredentialsError:
                print("No AWS credentials found. Run `aws configure` (or set AWS_PROFILE) first.")
                return 2
            except ClientError as err:
                problems.append(f"AWS error: {err.response.get('Error', {})}")
                continue
            scores.append(result["score"]["overall"])
            problems += [p for p in check_case(case, result) if p not in problems]
            tokens[0] += result["diagnostics"]["usage"]["input_tokens"]
            tokens[1] += result["diagnostics"]["usage"]["output_tokens"]
            records.append({"case": case["id"], "result": result})
        spread = (max(scores) - min(scores)) if len(scores) > 1 else 0
        status = "PASS" if not problems else "FAIL"
        failures += bool(problems)
        print(f"{status}  {case['id']:<28} scores={scores} spread={spread}")
        for p in problems:
            print(f"        - {p}")

    a.out.write_text(json.dumps(records, indent=2), encoding="utf-8")
    print(f"\n{len(cases) - failures}/{len(cases)} cases passed. Tokens in/out: {tokens[0]}/{tokens[1]}. "
          f"Full results: {a.out}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
