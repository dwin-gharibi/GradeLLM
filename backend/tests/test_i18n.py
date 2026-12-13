from __future__ import annotations

import pytest

from gradellm.i18n.text import (
    ZWNJ,
    detect_language,
    fix_persian_spacing,
    is_rtl,
    normalize,
    normalize_for_comparison,
    profile,
    readability,
    rtl_ratio,
    sentences,
    words,
)


class TestNormalisation:
    def test_arabic_letters_unify_to_persian(self):
        arabic = "كتاب علي"
        assert normalize(arabic) == "کتاب علی"

    def test_digits_unify_to_ascii(self):
        assert normalize("۱۲۳ و ٤٥٦") == "123 و 456"

    def test_diacritics_are_stripped(self):
        assert normalize("مُحَمَّد") == "محمد"

    def test_tatweel_is_removed(self):
        assert normalize("سـلام") == "سلام"

    def test_zwnj_is_preserved(self):
        text = f"می{ZWNJ}رود"
        assert ZWNJ in normalize(text)
        assert len(words(text)) == 1

    def test_invisible_marks_are_removed(self):
        assert normalize("a​b‎") == "ab"

    def test_paragraph_breaks_survive_but_runs_collapse(self):
        assert normalize("a  \t b\n\n\n\nc") == "a b\n\nc"

    def test_comparison_form_ignores_punctuation_and_case(self):
        left = normalize_for_comparison("The Quick, Brown Fox!")
        right = normalize_for_comparison("the quick brown fox")
        assert left == right


class TestTokenisation:
    def test_persian_word_count_counts_zwnj_words_once(self):
        text = f"او می{ZWNJ}رود و کتاب{ZWNJ}ها را می{ZWNJ}خواند"
        assert words(text) == [
            "او",
            f"می{ZWNJ}رود",
            "و",
            f"کتاب{ZWNJ}ها",
            "را",
            f"می{ZWNJ}خواند",
        ]

    def test_persian_sentence_split_uses_persian_punctuation(self):
        text = "سلام. حال شما چطور است؟ خوبم!"
        assert len(sentences(text)) == 3

    def test_english_sentence_split(self):
        assert len(sentences("One. Two! Three?")) == 3


class TestLanguageDetection:
    def test_detects_persian(self):
        text = "این یک متن فارسی است که برای آزمایش نوشته شده است و باید تشخیص داده شود"
        language, confidence = detect_language(text)
        assert language == "fa"
        assert confidence > 0

    def test_detects_english(self):
        text = "This is an English document that should be detected by the language identifier"
        assert detect_language(text)[0] == "en"

    def test_distinguishes_arabic_from_persian(self):
        assert detect_language("هذا نص عربي في هذه الصفحة على أن يكون")[0] == "ar"
        assert detect_language("این متن فارسی است و چند واژه پارسی دارد")[0] == "fa"

    def test_empty_text_is_undetectable(self):
        assert detect_language("")[0] == ""


class TestDirection:
    def test_persian_is_rtl(self):
        assert is_rtl("سلام دنیا")

    def test_english_is_not_rtl(self):
        assert not is_rtl("hello world")

    def test_persian_with_latin_identifiers_is_still_rtl(self):
        text = "برای اجرای برنامه از دستور python manage.py runserver استفاده کنید"
        assert 0 < rtl_ratio(text) < 0.9
        assert is_rtl(text)


class TestProfile:
    def test_profile_reports_mixed_script(self):
        result = profile("این کد از React استفاده می‌کند")
        assert result.language == "fa"
        assert result.is_rtl
        assert result.is_mixed_script
        assert "arabic" in result.scripts
        assert "latin" in result.scripts

    def test_profile_counts_words_and_sentences(self):
        result = profile("One sentence here. And a second one.")
        assert result.sentence_count == 2
        assert result.word_count == 7


class TestReadability:
    def test_english_uses_flesch(self):
        scores = readability("The cat sat on the mat. It was a fine day.", language="en")
        assert scores["method"] == "flesch-reading-ease"
        assert 0 <= scores["score"] <= 100

    def test_persian_uses_its_own_heuristic(self):
        scores = readability("این یک جمله ساده است. جمله دوم هم کوتاه است.", language="fa")
        assert scores["method"] == "persian-heuristic"
        assert 0 <= scores["score"] <= 100

    def test_empty_text_has_no_score(self):
        assert readability("")["score"] is None


class TestPersianOrthography:
    def test_detects_space_where_zwnj_belongs(self):
        issues = fix_persian_spacing("او می رود")
        assert any(issue["type"] == "space_instead_of_zwnj" for issue in issues)

    def test_detects_arabic_letter_forms(self):
        issues = fix_persian_spacing("كتاب")
        assert any(issue["type"] == "arabic_characters" for issue in issues)

    def test_detects_space_before_punctuation(self):
        issues = fix_persian_spacing("سلام ، دنیا")
        assert any(issue["type"] == "space_before_punctuation" for issue in issues)

    def test_correct_text_produces_no_issues(self):
        assert fix_persian_spacing(f"او می{ZWNJ}رود و کتاب{ZWNJ}ها را خواند.") == []


@pytest.mark.django_db
def test_persian_submission_is_profiled_and_reported_rtl(tenant, assignment, rubric):
    from gradellm.evaluation.orchestrator import run_evaluation
    from gradellm.evaluation.services import create_run
    from gradellm.evidence.models import Evidence
    from gradellm.feedback.models import FeedbackReport
    from gradellm.submissions.services import IncomingFile, ingest_submission

    essay = (
        "# گزارش پروژه\n\n"
        "در این پروژه یک سامانه مدیریت موجودی پیاده‌سازی شده است. "
        "این سامانه از یک ساختار داده مبتنی بر جدول درهم‌سازی استفاده می‌کند "
        "تا عملیات جست‌وجو در زمان ثابت انجام شود.\n\n"
        "## روش کار\n\n"
        "ابتدا نیازمندی‌ها بررسی شد و سپس معماری سامانه طراحی گردید. "
        "برای آزمون واحد از کتابخانه pytest استفاده کرده‌ایم.\n"
    )
    submission = ingest_submission(
        tenant=tenant,
        assignment=assignment,
        files=[IncomingFile(path="گزارش.md", data=essay.encode("utf-8"))],
    )

    asset = submission.assets.get()
    assert asset.detected["text_language"] == "fa"
    assert asset.detected["is_rtl"] is True

    run = run_evaluation(create_run(submission=submission, rubric=rubric))

    detected = Evidence.objects.filter(run=run, key="lang.detected").first()
    assert detected is not None
    assert detected.value["language"] == "fa"
    assert detected.value["rtl"] is True

    report = FeedbackReport.objects.get(run=run)
    assert report.language == "fa"
    assert report.is_rtl is True
