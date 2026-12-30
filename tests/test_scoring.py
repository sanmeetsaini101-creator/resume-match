import pytest

from resume_match.scoring import DEALBREAKER_CAP, band_for, score


def req(i, importance="required", category="skill", mandatory=False):
    return {"id": f"r{i}", "requirement": f"Requirement {i}", "importance": importance,
            "category": category, "mandatory": mandatory}


def test_weighted_score():
    reqs = [req(1), req(2), req(3, "preferred")]
    out = score(reqs, {"r1": {"status": "met"}, "r2": {"status": "partially_met"}, "r3": {"status": "not_met"}})
    # (3*1 + 3*0.5 + 1*0) / (3+3+1) = 4.5/7 = 64.3% -> 64
    assert out["overall"] == 64 and out["band"] == "good"
    assert out["counts"] == {"met": 1, "partially_met": 1, "not_met": 1}


def test_missing_assessment_counts_as_not_met():
    assert score([req(1), req(2)], {"r1": {"status": "met"}})["overall"] == 50


def test_dealbreaker_caps_score():
    reqs = [req(1, category="certification_license", mandatory=True)] + [req(i) for i in range(2, 10)]
    statuses = {f"r{i}": {"status": "met"} for i in range(2, 10)}
    out = score(reqs, statuses)
    assert out["uncapped"] == 89
    assert out["overall"] == DEALBREAKER_CAP and out["capped_by_dealbreaker"]
    assert out["dealbreakers"] == [{"id": "r1", "requirement": "Requirement 1"}]
    assert out["band"] == "partial"


def test_partially_met_mandatory_is_not_a_dealbreaker():
    out = score([req(1, mandatory=True)], {"r1": {"status": "partially_met"}})
    assert out["dealbreakers"] == [] and out["overall"] == 50


def test_category_breakdown_and_order():
    reqs = [req(1, category="tool"), req(2, category="certification_license"), req(3, category="tool")]
    out = score(reqs, {"r1": {"status": "met"}, "r2": {"status": "met"}, "r3": {"status": "not_met"}})
    assert [c["category"] for c in out["categories"]] == ["certification_license", "tool"]
    assert out["categories"][1] == {"category": "tool", "label": "Tools & technologies", "score": 50,
                                    "requirements": 2}


def test_deterministic():
    reqs = [req(i, importance="preferred" if i % 3 else "required") for i in range(12)]
    st = {f"r{i}": {"status": ["met", "partially_met", "not_met"][i % 3]} for i in range(12)}
    assert all(score(reqs, st) == score(reqs, st) for _ in range(5))


def test_bands_and_empty():
    assert [band_for(s)[0] for s in (100, 80, 79, 60, 59, 40, 39, 0)] == \
        ["strong", "strong", "good", "good", "partial", "partial", "weak", "weak"]
    with pytest.raises(ValueError):
        score([], {})
