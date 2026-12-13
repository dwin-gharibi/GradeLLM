from __future__ import annotations

LABELS: dict[str, dict[str, str]] = {
    "en": {
        "report_title": "Evaluation report",
        "learner": "Learner",
        "assignment": "Assignment",
        "rubric": "Rubric",
        "submitted": "Submitted",
        "attempt": "Attempt",
        "late": "Late submission",
        "grade": "Grade",
        "result": "Result",
        "passed": "Pass",
        "failed": "Fail",
        "confidence": "Confidence",
        "interval": "Likely range",
        "criteria": "Criterion breakdown",
        "criterion": "Criterion",
        "score": "Score",
        "max": "Out of",
        "ratio": "Ratio",
        "review": "Review",
        "needs_review": "Held for human review",
        "review_reasons": "Reasons this grade was held",
        "adjustments": "Adjustments applied",
        "feedback": "Feedback",
        "summary": "Summary",
        "strengths": "What went well",
        "weaknesses": "Where marks were lost",
        "suggestions": "What to do next",
        "resources": "Learning resources",
        "notes": "Notes",
        "evidence": "Evidence",
        "citations": "Based on",
        "no_feedback": "No feedback items were recorded for this run.",
        "overrides": "Instructor overrides",
        "original": "Original",
        "revised": "Revised",
        "reason": "Reason",
        "provenance": "Provenance",
        "run_id": "Run",
        "fingerprint": "Rubric fingerprint",
        "generated": "Generated",
        "anonymised": "Anonymised for moderation",
        "disagreement": "Judge disagreement",
        "points_impact": "Points",
        "assets": "Submitted files",
    },
    "fa": {
        "report_title": "گزارش ارزیابی",
        "learner": "دانشجو",
        "assignment": "تکلیف",
        "rubric": "روبریک",
        "submitted": "زمان ارسال",
        "attempt": "تلاش",
        "late": "ارسال با تأخیر",
        "grade": "نمره",
        "result": "نتیجه",
        "passed": "قبول",
        "failed": "مردود",
        "confidence": "اطمینان",
        "interval": "بازهٔ محتمل",
        "criteria": "تفکیک معیارها",
        "criterion": "معیار",
        "score": "امتیاز",
        "max": "از",
        "ratio": "نسبت",
        "review": "بازبینی",
        "needs_review": "نگهداشته شده برای بازبینی انسانی",
        "review_reasons": "دلایل نگهداشتن این نمره",
        "adjustments": "تعدیل‌های اعمال‌شده",
        "feedback": "بازخورد",
        "summary": "خلاصه",
        "strengths": "نقاط قوت",
        "weaknesses": "جاهایی که نمره از دست رفت",
        "suggestions": "گام بعدی",
        "resources": "منابع یادگیری",
        "notes": "یادداشت‌ها",
        "evidence": "شواهد",
        "citations": "بر پایهٔ",
        "no_feedback": "برای این اجرا بازخوردی ثبت نشده است.",
        "overrides": "اصلاحات مدرس",
        "original": "مقدار اولیه",
        "revised": "مقدار اصلاح‌شده",
        "reason": "دلیل",
        "provenance": "منشأ",
        "run_id": "اجرا",
        "fingerprint": "اثر انگشت روبریک",
        "generated": "تاریخ تولید",
        "anonymised": "ناشناس‌سازی‌شده برای بازبینی",
        "disagreement": "اختلاف داوران",
        "points_impact": "امتیاز",
        "assets": "فایل‌های ارسالی",
    },
    "ar": {
        "report_title": "تقرير التقييم",
        "learner": "الطالب",
        "assignment": "الواجب",
        "rubric": "معيار التقييم",
        "submitted": "وقت التسليم",
        "attempt": "المحاولة",
        "late": "تسليم متأخر",
        "grade": "الدرجة",
        "result": "النتيجة",
        "passed": "ناجح",
        "failed": "راسب",
        "confidence": "الثقة",
        "interval": "المدى المرجح",
        "criteria": "تفصيل المعايير",
        "criterion": "المعيار",
        "score": "النقاط",
        "max": "من",
        "ratio": "النسبة",
        "review": "المراجعة",
        "needs_review": "محجوزة للمراجعة البشرية",
        "review_reasons": "أسباب حجز هذه الدرجة",
        "adjustments": "التعديلات المطبقة",
        "feedback": "التغذية الراجعة",
        "summary": "الملخص",
        "strengths": "نقاط القوة",
        "weaknesses": "مواضع فقدان الدرجات",
        "suggestions": "الخطوة التالية",
        "resources": "مصادر التعلم",
        "notes": "ملاحظات",
        "evidence": "الأدلة",
        "citations": "استنادا إلى",
        "no_feedback": "لم تسجل أي ملاحظات لهذا التقييم.",
        "overrides": "تعديلات المدرس",
        "original": "الأصل",
        "revised": "المعدل",
        "reason": "السبب",
        "provenance": "المصدر",
        "run_id": "التشغيل",
        "fingerprint": "بصمة معيار التقييم",
        "generated": "تاريخ الإنشاء",
        "anonymised": "مجهول الهوية للمراجعة",
        "disagreement": "اختلاف المحكمين",
        "points_impact": "النقاط",
        "assets": "الملفات المسلمة",
    },
}

SENTIMENT_ORDER = ("strength", "weakness", "suggestion", "resource", "note")

SENTIMENT_LABEL_KEY = {
    "strength": "strengths",
    "weakness": "weaknesses",
    "suggestion": "suggestions",
    "resource": "resources",
    "note": "notes",
}


def labels(language: str) -> dict[str, str]:
    return LABELS.get((language or "en").split("-")[0], LABELS["en"])


def points(value: float | None, digits: int = 1) -> str:
    return "" if value is None else f"{value:.{digits}f}"


def percent(ratio: float | None, digits: int = 0) -> str:
    return "" if ratio is None else f"{ratio * 100:.{digits}f}%"


def percentage_value(value: float | None, digits: int = 1) -> str:
    return "" if value is None else f"{value:.{digits}f}%"


def citation_line(citation: dict) -> str:
    parts = [citation.get("key", "")]
    locator = citation.get("locator") or {}
    where = locator_text(locator)
    if where:
        parts.append(where)
    producer = citation.get("producer", "")
    if producer:
        parts.append(producer)
    severity = citation.get("severity")
    if severity and severity != "info":
        parts.append(severity)
    return " · ".join(part for part in parts if part)


def locator_text(locator: dict) -> str:
    if not locator:
        return ""
    path = locator.get("path") or locator.get("file") or locator.get("asset") or ""
    line = locator.get("line") or locator.get("start_line")
    page = locator.get("page")
    timestamp = locator.get("timestamp") or locator.get("time_ms")
    selector = locator.get("selector") or locator.get("node")

    if path and line:
        return f"{path}:{line}"
    if path and page:
        return f"{path} p.{page}"
    if path:
        return str(path)
    if page:
        return f"p.{page}"
    if timestamp is not None:
        return f"@{timestamp}"
    if selector:
        return str(selector)
    return ", ".join(f"{key}={value}" for key, value in sorted(locator.items()))[:120]


def breakdown_lines(breakdown: dict) -> list[str]:
    lines: list[str] = []
    for entry in (breakdown or {}).get("modalities", []) or []:
        if not isinstance(entry, dict):
            continue
        lines.append(
            f"{entry.get('modality', '?')} {percent(entry.get('ratio'))} "
            f"({percent(entry.get('weight'))} of the criterion, "
            f"{entry.get('evidence_count', 0)} observations)"
        )
    return lines


def breakdown_notes(breakdown: dict) -> list[str]:
    breakdown = breakdown or {}
    notes: list[str] = []
    if breakdown.get("blocked"):
        notes.append("A blocking check failed, which capped this criterion.")
    for error in breakdown.get("errors") or []:
        notes.append(str(error))
    ignored = breakdown.get("unweighted_modalities") or []
    if ignored:
        notes.append(
            "Evidence from "
            + ", ".join(str(item) for item in ignored)
            + " was recorded but carries no weight for this criterion."
        )
    return notes


def grouped_feedback(snapshot: dict) -> list[tuple[str, list[dict]]]:
    items = snapshot.get("feedback", {}).get("items", [])
    grouped: list[tuple[str, list[dict]]] = []
    for sentiment in SENTIMENT_ORDER:
        matching = [item for item in items if item.get("sentiment") == sentiment]
        if matching:
            grouped.append((sentiment, matching))
    return grouped
