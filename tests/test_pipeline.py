import json

import pytest
from conftest import make_pdf
from fakes import JOB_TEXT, fake_client

from resume_match import cli
from resume_match.errors import InputError, ModelOutputError
from resume_match.llm import JsonLLM
from resume_match.pipeline import analyze, cache_key, extract_requirements, validate_job_text


@pytest.fixture
def result(resume_text):
    return analyze(resume_text, JOB_TEXT, JsonLLM(model_id="m", client=fake_client()))


def test_hallucinated_and_duplicate_requirements_removed(result):
    names = [r["requirement"] for r in result["requirements"]]
    assert "Master's degree in nursing" not in names                 # quote not in posting
    assert names.count("PointClickCare documentation") == 1          # duplicate merged
    assert [r["id"] for r in result["requirements"]] == [f"r{i}" for i in range(1, 7)]
    assert result["diagnostics"]["dropped_requirements"] == 1


def test_unverifiable_evidence_downgrades_status(result):
    wound = next(r for r in result["requirements"] if r["id"] == "r5")
    assert wound["status"] == "not_met" and wound["evidence_quotes"] == []
    assert "evidence_not_found_in_resume" in wound["flags"]
    assert wound["reasoning"].startswith("No matching text was found")  # model's "Certified." is not shown
    french = next(r for r in result["requirements"] if r["id"] == "r6")
    assert french["status"] == "not_met" and french["flags"] == ["not_assessed"]
    assert result["diagnostics"]["downgraded_assessments"] == 1


def test_score_is_computed_from_verified_statuses(result):
    s = result["score"]
    # required: r1..r4 met (4*3=12); preferred: r5,r6 not met (0 of 2) -> 12/14 = 85.7 -> 86
    assert s["overall"] == 86 and s["band"] == "strong" and s["dealbreakers"] == []


def test_suggestions_are_filtered(result):
    sug = result["suggestions"]
    assert [x["type"] for x in sug] == ["highlight", "reword", "gap"]
    assert sug[2]["resume_quote"] == ""                 # gap quotes are cleared
    assert result["diagnostics"]["dropped_suggestions"] == 3


def test_missing_mandatory_licence_caps_score(resume_text):
    from fakes import ASSESSMENT
    bad = json.loads(json.dumps(ASSESSMENT))
    bad["assessments"][0] = {"requirement_id": "r1", "status": "not_met", "evidence_quotes": [], "reasoning": "none"}
    out = analyze(resume_text, JOB_TEXT, JsonLLM(model_id="m", client=fake_client(resume_assessment=bad)))
    assert out["score"]["overall"] == 40 and out["score"]["dealbreakers"][0]["id"] == "r1"


def test_no_verifiable_requirements_is_a_clear_error():
    bogus = {"job_title": "x", "field": "y", "seniority": "mid", "requirements": [
        {"requirement": "a", "category": "skill", "importance": "required", "mandatory": False,
         "source_quote": "not in the posting at all"}]}
    with pytest.raises(ModelOutputError) as e:
        extract_requirements(JOB_TEXT, JsonLLM(model_id="m", client=fake_client(job_requirements=bogus)))
    assert e.value.code == "NO_REQUIREMENTS"


def test_job_text_validation():
    with pytest.raises(InputError):
        validate_job_text("too short")
    with pytest.raises(InputError):
        validate_job_text("x" * 20_001)


def test_cache_key_ignores_formatting_but_not_content(resume_text):
    a = cache_key(resume_text, JOB_TEXT, "m")
    assert a == cache_key(resume_text.upper().replace("\n", "  \n"), JOB_TEXT, "m")
    assert a != cache_key(resume_text + " Python", JOB_TEXT, "m")
    assert a != cache_key(resume_text, JOB_TEXT, "other-model")


def test_prompts_wrap_documents_and_send_ids(resume_text):
    client = fake_client()
    analyze(resume_text, JOB_TEXT, JsonLLM(model_id="m", client=client))
    assert "<job_posting>" in client.calls[0]["messages"][0]["content"][0]["text"]
    assessment_prompt = client.calls[1]["messages"][0]["content"][0]["text"]
    assert "<resume>" in assessment_prompt and '"id": "r6"' in assessment_prompt
    assert "Master" not in assessment_prompt  # dropped requirement never reaches the next step


def test_cli_end_to_end(tmp_path, monkeypatch, capsys):
    (tmp_path / "r.pdf").write_bytes(make_pdf())
    (tmp_path / "j.txt").write_text(JOB_TEXT)
    monkeypatch.setattr(cli, "JsonLLM", lambda model_id, region, **kw: JsonLLM(model_id=model_id, client=fake_client()))
    code = cli.main(["--resume", str(tmp_path / "r.pdf"), "--job", str(tmp_path / "j.txt"),
                     "--json", str(tmp_path / "out.json")])
    out = capsys.readouterr().out
    assert code == 0 and "MATCH SCORE: 86/100" in out and '"RPN, College of Nurses of Ontario"' in out
    assert json.loads((tmp_path / "out.json").read_text())["score"]["overall"] == 86


def test_cli_reports_input_errors(tmp_path, capsys):
    (tmp_path / "r.pdf").write_bytes(b"not a pdf")
    (tmp_path / "j.txt").write_text(JOB_TEXT)
    assert cli.main(["--resume", str(tmp_path / "r.pdf"), "--job", str(tmp_path / "j.txt")]) == 2
    assert "NOT_PDF" in capsys.readouterr().err


def test_long_genuine_quotes_are_verified_before_being_shortened():
    from resume_match.pipeline import verify_assessments
    long_line = " ".join(f"word{i}" for i in range(120))  # ~800 chars, longer than the 400-char display cap
    resume = "Intro\n" + long_line + "\nEnd"
    out = verify_assessments(resume, [{"id": "r1"}], [
        {"requirement_id": "r1", "status": "met", "evidence_quotes": [long_line], "reasoning": "ok"}])
    assert out["r1"]["status"] == "met"
    assert len(out["r1"]["evidence_quotes"][0]) == 400
