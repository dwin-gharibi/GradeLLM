from __future__ import annotations

from gradellm.core.enums import JudgeMode
from gradellm.judges.base import JudgeRequest

MODE_INSTRUCTIONS: dict[str, str] = {
    JudgeMode.STRICT: (
        "Grade strictly. Award marks only for requirements that are clearly and "
        "fully met. Partial or implied compliance scores low."
    ),
    JudgeMode.BALANCED: (
        "Grade fairly. Give credit for what is genuinely achieved and deduct for "
        "what is missing, in proportion to how much it matters."
    ),
    "generous": (
        "Award partial credit for each supported part of the answer. Accept equivalent "
        "wording and sound alternative approaches within the stated criterion."
    ),
    JudgeMode.EDUCATIONAL: (
        "Grade as a teacher would: reward evidence of learning and honest effort, "
        "and treat mistakes as teaching opportunities. Be generous with partial "
        "credit where the intent is right, and make the feedback actionable."
    ),
    JudgeMode.INDUSTRY: (
        "Grade as a senior engineer reviewing a production pull request. Weigh "
        "maintainability, failure modes, and operational risk above cleverness."
    ),
    JudgeMode.EXAM: (
        "Grade as an examiner against a fixed mark scheme. Award marks only for "
        "the specific things the rubric lists. Do not award marks for merit the "
        "rubric does not mention."
    ),
    JudgeMode.RECRUITER: (
        "Grade as a hiring manager deciding whether to advance this candidate. "
        "Focus on signal about capability rather than on completeness."
    ),
}

_BASE_SYSTEM = """You are an expert grader inside GradeLLM, an evidence-based \
evaluation platform. You assess exactly one rubric criterion at a time and \
return a structured verdict.

Rules you must follow:

1. Ground truth. Any facts given under VERIFIED FACTS were produced by running \
tests, static analysis, or measurement tools. Treat them as true. Never \
contradict them, and never award credit for something a verified fact shows is \
absent or failing.
2. Cite. Every strength, weakness, and suggestion must reference something \
concrete - a fact key, a file and line, a page number, or a timestamp. Put \
those references in "citations". Use one reference per string. For verified \
facts, copy the exact key. For text, use the exact path or path:line (for \
example, README.md:3 or src/main.py:2-5). Keep commentary in the reasoning. \
An observation you cannot cite should not be in the verdict.
3. Stay in scope. Grade only the criterion given. Do not deduct for problems \
that belong to another criterion, however tempting.
4. Calibrate. If calibration anchors are supplied, they define the scale. Match \
their severity rather than inventing your own.
5. Report uncertainty honestly. Set "confidence" to how sure you are given the \
evidence you were shown. Thin evidence means low confidence, not a low score - \
these are different things, and conflating them punishes learners for gaps in \
our tooling.
6. Be specific and useful. Write feedback the learner can act on. No praise \
without a reason, no criticism without a fix.

Return only the structured verdict. No preamble."""


def build_system_prompt(request: JudgeRequest) -> str:
    mode = MODE_INSTRUCTIONS.get(request.mode, MODE_INSTRUCTIONS[JudgeMode.BALANCED])
    return f"{_BASE_SYSTEM}\n\nGrading stance for this run: {mode}"


def build_user_prompt(request: JudgeRequest) -> str:
    sections: list[str] = []

    sections.append(
        "## CRITERION\n"
        f"Key: {request.criterion_key}\n"
        f"Title: {request.criterion_title}\n"
        f"Maximum score: {request.max_score}\n"
        f"\n{request.criterion_description or '(no description provided)'}"
    )

    if request.guidance:
        sections.append(f"## INSTRUCTOR GUIDANCE\n{request.guidance}")

    if request.anchors:
        anchor_lines = "\n".join(
            f"- {anchor.get('score')}/{request.max_score}: {anchor.get('rationale', '')}"
            for anchor in request.anchors
        )
        sections.append(f"## CALIBRATION ANCHORS\n{anchor_lines}")

    if request.instructions:
        sections.append(f"## ASSIGNMENT BRIEF\n{request.instructions}")

    if request.facts:
        fact_lines = "\n".join(
            f"- [{fact.get('key')}] {fact.get('summary')}"
            + (f"  (value: {fact['value']})" if fact.get("value") is not None else "")
            for fact in request.facts
        )
        sections.append("## VERIFIED FACTS (ground truth - do not contradict)\n" + fact_lines)
    else:
        sections.append(
            "## VERIFIED FACTS\n"
            "None were produced for this criterion. Grade on the excerpts alone "
            "and lower your confidence accordingly."
        )

    if request.excerpts:
        sections.append("## SUBMISSION EXCERPTS\n" + render_excerpts(request.excerpts))

    sections.append(
        "## TASK\n"
        f"Score this submission against the criterion above, out of "
        f"{request.max_score}. Follow the six rules in your instructions."
    )
    return "\n\n".join(sections)


def render_excerpts(excerpts: list[dict]) -> str:
    blocks: list[str] = []
    for excerpt in excerpts:
        label = excerpt.get("path") or excerpt.get("label") or "excerpt"
        language = excerpt.get("language") or ""
        body = excerpt.get("content")
        if body is None:
            body = excerpt.get("text")
        if body is None or not str(body).strip():
            blocks.append(
                f"### {label}\n"
                "[no content was extracted from this file - do not treat it as "
                "empty; lower your confidence instead]"
            )
            continue
        fence = "```"
        while fence in str(body):
            fence += "`"
        blocks.append(f"### {label}\n{fence}{language}\n{body}\n{fence}")
    return "\n\n".join(blocks)


def build_pairwise_prompt(
    request: JudgeRequest, *, submission_a: str, submission_b: str
) -> str:
    return (
        f"{build_user_prompt(request)}\n\n"
        "## PAIRWISE COMPARISON\n"
        "Two submissions are shown below. Decide which better satisfies the "
        "criterion, and say how large the gap is.\n\n"
        f"### SUBMISSION A\n```\n{submission_a}\n```\n\n"
        f"### SUBMISSION B\n```\n{submission_b}\n```\n\n"
        'Return {"winner": "A"|"B"|"tie", "margin": 0..1, "reasoning": "..."}.'
    )
