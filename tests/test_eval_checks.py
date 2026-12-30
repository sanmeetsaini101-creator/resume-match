import json
from pathlib import Path

from run_eval import check_case

ROOT = Path(__file__).resolve().parents[1]


def result(score=30, dealbreakers=True, reqs=None):
    return {"score": {"overall": score, "dealbreakers": [{"requirement": "RPN"}] if dealbreakers else []},
            "requirements": reqs or [
                {"requirement": "Registration with College of Nurses", "source_quote": "x", "status": "not_met"},
                {"requirement": "PointClickCare", "source_quote": "x", "status": "met"}]}


CASE = {"score_range": [0, 40], "dealbreaker": True,
        "checks": [{"keyword": "College of Nurses", "any_of": ["not_met"]}, {"keyword": "PointClickCare", "any_of": ["met"]}]}


def test_passing_case():
    assert check_case(CASE, result()) == []


def test_failures_are_reported():
    problems = check_case(CASE, result(score=75, dealbreakers=False, reqs=[
        {"requirement": "PointClickCare", "source_quote": "x", "status": "not_met"}]))
    assert len(problems) == 4  # score, dealbreaker, missing requirement, wrong status


def test_cases_file_references_existing_samples():
    import sys
    sys.path.insert(0, str(ROOT / "samples"))
    from sample_data import JOBS, RESUMES
    for c in json.loads((ROOT / "evals" / "cases.json").read_text())["cases"]:
        assert c["resume"] in RESUMES and c["job"] in JOBS
