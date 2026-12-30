import io
import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("AWS_DEFAULT_REGION", "ca-central-1")
os.environ.setdefault("AWS_ACCESS_KEY_ID", "testing")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "testing")
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "evals")]

RESUME_LINES = [
    "Priya Nair (fictional)",
    "Registered Practical Nurse - Toronto, ON",
    "EXPERIENCE",
    "Practical Nurse, Lakeview Long-Term Care, 2021 - present",
    "- Administered medications to 30 residents per shift and documented care in PointClickCare.",
    "- Led wound-care rounds and trained 4 new staff on infection-control procedures.",
    "EDUCATION",
    "Practical Nursing Diploma, Humber College, 2021",
    "CERTIFICATIONS",
    "RPN, College of Nurses of Ontario (registration #000000)",
    "BLS / CPR for Healthcare Providers, 2025",
    "Languages: English, Malayalam",
]


def make_pdf(lines=RESUME_LINES, pages=1, encrypt=None, text=True) -> bytes:
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter, encrypt=encrypt)
    for _ in range(pages):
        if text:
            y = 740
            for line in lines:
                c.drawString(60, y, line)
                y -= 18
        else:
            c.rect(60, 400, 300, 200, fill=1)  # image-like page with no text layer
        c.showPage()
    c.save()
    return buf.getvalue()


@pytest.fixture
def resume_pdf() -> bytes:
    return make_pdf()


@pytest.fixture
def resume_text() -> str:
    return "\n".join(RESUME_LINES)
