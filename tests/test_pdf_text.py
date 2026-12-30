import pytest
from conftest import make_pdf
from reportlab.lib.pdfencrypt import StandardEncryption

from resume_match.errors import InputError
from resume_match.pdf_text import clean_text, extract_text


def test_extracts_text_from_a_normal_pdf(resume_pdf):
    out = extract_text(resume_pdf)
    assert out.pages == 1 and not out.truncated
    assert "Registered Practical Nurse" in out.text
    assert "PointClickCare" in out.text


@pytest.mark.parametrize("data,code", [
    (b"", "EMPTY_FILE"),
    (b"PK\x03\x04 this is a docx/zip", "NOT_PDF"),
    (b"%PDF-1.7\n garbage that is not a real pdf", "PDF_UNREADABLE"),
])
def test_rejects_bad_files(data, code):
    with pytest.raises(InputError) as e:
        extract_text(data)
    assert e.value.code == code
    assert e.value.user_message  # always a human-readable message


def test_scanned_pdf_without_text_layer_gets_clear_error():
    with pytest.raises(InputError) as e:
        extract_text(make_pdf(text=False))
    assert e.value.code == "NO_TEXT" and "scanned" in e.value.user_message


def test_page_limit():
    with pytest.raises(InputError) as e:
        extract_text(make_pdf(pages=7))
    assert e.value.code == "TOO_MANY_PAGES"


def test_password_protected_pdf_is_rejected():
    enc = StandardEncryption(userPassword="secret", ownerPassword="owner")
    with pytest.raises(InputError) as e:
        extract_text(make_pdf(encrypt=enc))
    assert e.value.code == "PDF_ENCRYPTED"


def test_owner_only_encryption_is_readable():
    # "Encrypted" only to block editing: empty user password -> must still work.
    enc = StandardEncryption(userPassword="", ownerPassword="owner")
    assert "Humber College" in extract_text(make_pdf(encrypt=enc)).text


def test_truncation_flag():
    out = extract_text(make_pdf(lines=["Experienced warehouse lead " * 4] * 35, pages=3), max_chars=1000)
    assert out.truncated and len(out.text) == 1000


def test_clean_text_fixes_pdf_artifacts():
    raw = "Conﬁgured   manage-\nment systems­ and​ reports\n\n\n\nEducation"
    assert clean_text(raw) == "Configured management systems and reports\n\nEducation"
    # a real hyphen between words on one line is kept
    assert clean_text("long-term care") == "long-term care"
