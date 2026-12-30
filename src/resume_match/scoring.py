"""Deterministic scoring. The model never produces a number; this module does.

Inputs are the job's requirements and the (evidence-verified) assessment of each one.
Same inputs -> same score, every time. All rules are constants so they're easy to explain,
test and tune.
"""
from __future__ import annotations

from collections import OrderedDict

SCORING_VERSION = "1"

WEIGHTS = {"required": 3, "preferred": 1}
CREDIT = {"met": 1.0, "partially_met": 0.5, "not_met": 0.0}
DEALBREAKER_CAP = 40  # a missing mandatory requirement (e.g. a licence) caps the overall score
BANDS = [(80, "strong", "Strong match"), (60, "good", "Good match"),
         (40, "partial", "Partial match"), (0, "weak", "Weak match")]

CATEGORY_LABELS = OrderedDict([
    ("certification_license", "Certifications & licences"),
    ("skill", "Skills"),
    ("tool", "Tools & technologies"),
    ("experience", "Experience"),
    ("education", "Education"),
    ("language", "Languages"),
    ("other", "Other requirements"),
])


def _pct(earned: float, possible: float) -> int:
    return round(100 * earned / possible) if possible else 0


def band_for(score: int) -> tuple[str, str]:
    for threshold, key, label in BANDS:
        if score >= threshold:
            return key, label
    return BANDS[-1][1], BANDS[-1][2]


def score(requirements: list[dict], assessments: dict[str, dict]) -> dict:
    """
    requirements: [{"id", "requirement", "category", "importance", "mandatory", ...}]
    assessments:  {requirement_id: {"status": "met|partially_met|not_met", ...}}
                  Missing entries are treated as not_met.
    """
    if not requirements:
        raise ValueError("cannot score without requirements")

    earned = possible = 0.0
    by_cat: dict[str, list[float]] = {}
    counts = {"met": 0, "partially_met": 0, "not_met": 0}
    dealbreakers = []

    for req in requirements:
        status = assessments.get(req["id"], {}).get("status", "not_met")
        weight = WEIGHTS[req["importance"]]
        credit = CREDIT[status]
        earned += weight * credit
        possible += weight
        counts[status] += 1
        cat = by_cat.setdefault(req["category"], [0.0, 0.0])
        cat[0] += weight * credit
        cat[1] += weight
        if req.get("mandatory") and status == "not_met":
            dealbreakers.append({"id": req["id"], "requirement": req["requirement"]})

    raw = _pct(earned, possible)
    overall = min(raw, DEALBREAKER_CAP) if dealbreakers else raw
    band_key, band_label = band_for(overall)

    categories = [
        {"category": key, "label": CATEGORY_LABELS[key], "score": _pct(*by_cat[key]),
         "requirements": sum(1 for r in requirements if r["category"] == key)}
        for key in CATEGORY_LABELS if key in by_cat
    ]
    return {
        "overall": overall,
        "uncapped": raw,
        "capped_by_dealbreaker": bool(dealbreakers) and raw > DEALBREAKER_CAP,
        "band": band_key,
        "band_label": band_label,
        "dealbreakers": dealbreakers,
        "categories": categories,
        "counts": counts,
        "scoring_version": SCORING_VERSION,
    }
