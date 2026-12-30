import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASL = json.loads((ROOT / "statemachine" / "analysis.asl.json").read_text())
STATES = ASL["States"]


def targets(st):
    t = [st.get("Next"), st.get("Default")] + [c["Next"] for c in st.get("Choices", []) + st.get("Catch", [])]
    return [x for x in t if x]


def test_graph_is_connected_and_terminates():
    seen, todo = set(), [ASL["StartAt"]]
    while todo:
        name = todo.pop()
        if name not in seen:
            seen.add(name)
            todo += targets(STATES[name])
    assert seen == set(STATES)
    for name, st in STATES.items():
        assert st["Type"] in ("Succeed", "Fail") or targets(st), f"{name} is a dead end"


def test_substitutions_exist_in_template():
    used = set(re.findall(r"\$\{(\w+)\}", json.dumps(ASL)))
    template = (ROOT / "template.yaml").read_text()
    block = template[template.index("DefinitionSubstitutions:"):template.index("Tracing:", template.index("DefinitionSubstitutions:"))]
    defined = set(re.findall(r"^\s+(\w+):", block, re.M)) - {"DefinitionSubstitutions"}
    assert used == defined


def test_payloads_match_handler_inputs():
    payload = lambda s: set(STATES[s]["Parameters"]["Payload"])  # noqa: E731
    assert payload("ExtractRequirements") == {"job_text.$"}
    assert payload("AssessResume") == {"resume_text.$", "requirements.$"}
    assert payload("ScoreInCode") == {"requirements.$", "assessments.$"}
    assert payload("WriteSuggestions") == {"resume_text.$", "job.$", "requirements.$"}
    assert payload("SaveResult") == {"analysis_id.$", "bucket.$", "key.$", "cache_key.$", "started.$",
                                     "resume_truncated.$", "req_out.$", "assess_out", "score_out.$", "suggest_out.$"}


def test_model_steps_retry_throttling_and_have_timeouts():
    for name in ("ExtractRequirements", "AssessResume", "WriteSuggestions"):
        st = STATES[name]
        assert any("RetryableModelError" in r["ErrorEquals"] for r in st["Retry"]), name
        assert st["TimeoutSeconds"] > 300  # must exceed the Lambda timeout
        assert st["Catch"][0]["Next"] == "MarkFailed"


def test_user_input_errors_do_not_fail_the_execution():
    choice = STATES["UserOrSystemProblem"]
    assert choice["Choices"][0]["Next"] == "InputRejected" and STATES["InputRejected"]["Type"] == "Succeed"
    assert choice["Default"] == "Failed" and STATES["Failed"]["Type"] == "Fail"
