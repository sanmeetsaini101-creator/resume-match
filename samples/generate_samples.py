"""Builds samples/resumes/*.pdf and samples/jobs/*.txt from sample_data.py.

  pip install reportlab && python samples/generate_samples.py
"""
from pathlib import Path

from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas
from sample_data import JOBS, RESUMES

HERE = Path(__file__).resolve().parent
HEADINGS = {"SUMMARY", "EXPERIENCE", "EDUCATION", "CERTIFICATIONS", "SKILLS", "LANGUAGES"}


def write_pdf(path: Path, text: str) -> None:
    c = canvas.Canvas(str(path), pagesize=letter)
    c.setTitle(path.stem.replace("_", " "))
    y = 10.3 * inch
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if i == 0:
            c.setFont("Helvetica-Bold", 16)
        elif line in HEADINGS:
            y -= 6
            c.setFont("Helvetica-Bold", 11)
        else:
            c.setFont("Helvetica", 10)
        c.drawString(0.8 * inch, y, line)
        y -= 20 if i == 0 else 15
    c.save()


if __name__ == "__main__":
    (HERE / "resumes").mkdir(exist_ok=True)
    (HERE / "jobs").mkdir(exist_ok=True)
    for name, text in RESUMES.items():
        write_pdf(HERE / "resumes" / f"{name}.pdf", text)
    for name, text in JOBS.items():
        (HERE / "jobs" / f"{name}.txt").write_text(text + "\n", encoding="utf-8")
    print(f"wrote {len(RESUMES)} resumes and {len(JOBS)} job postings")
