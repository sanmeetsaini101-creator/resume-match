from resume_match.evidence import ResumeIndex, normalize


def test_exact_and_formatting_insensitive_matches(resume_text):
    idx = ResumeIndex(resume_text)
    assert idx.contains("Administered medications to 30 residents per shift")
    # case, punctuation, curly quotes and line-break differences don't matter
    assert idx.contains("ADMINISTERED MEDICATIONS to 30 residents — per shift")
    assert idx.contains("RPN, College of Nurses of Ontario")
    assert idx.contains("BLS/CPR for Healthcare Providers")


def test_different_words_never_match(resume_text):
    idx = ResumeIndex(resume_text)
    assert not idx.contains("Administered medications to 50 residents per shift")  # changed number
    assert not idx.contains("Registered Nurse (RN), College of Nurses of Ontario")    # upgraded credential
    assert not idx.contains("")
    assert not idx.contains("...")


def test_word_boundaries(resume_text):
    idx = ResumeIndex(resume_text)
    assert idx.contains("Malayalam")
    assert not idx.contains("Mala")          # partial word
    assert idx.contains("led wound")         # same words as "Led wound-care", only case/punctuation differ
    assert not idx.contains("ed wound")      # starts mid-word


def test_ellipsis_joins_parts_in_order(resume_text):
    idx = ResumeIndex(resume_text)
    assert idx.contains("Practical Nurse, Lakeview ... documented care in PointClickCare")
    assert not idx.contains("documented care in PointClickCare ... Practical Nurse, Lakeview")  # wrong order


def test_programming_symbols_are_kept():
    assert normalize("C++ and C#") == "c++ and c#"
    idx = ResumeIndex("Languages: C, Python")
    assert not idx.contains("C++")


def test_verified_filters(resume_text):
    idx = ResumeIndex(resume_text)
    assert idx.verified(["Humber College", "Harvard University"]) == ["Humber College"]
