from __future__ import annotations

import pytest

from gradellm.detection.authorship import inspect

ASSISTANT_PROSE = """\
Certainly! Here's a breakdown of the approach I took for this assignment.

The solution leverages a rich tapestry of design patterns to deliver a robust,
scalable, and maintainable result. It's important to note that navigating the
complexities of concurrent access requires careful thought. Let's dive in.

**Architecture Overview**

- The parser reads the input file line by line.
- The tokenizer converts each line into a stream of tokens.
- The evaluator walks the resulting tree and produces a value.

**Design Decisions**

- I chose a recursive descent parser for clarity, simplicity, and extension.
- Error handling is centralised in a single module.
- Tests cover the happy path, the edge cases, and the failure modes.

**Trade-offs**

- Performance was traded for readability in the tokenizer.
- Memory usage is higher than a streaming approach would be.
- The design is a testament to the value of separating concerns.

In summary, this delivers a clean, well-tested, extensible solution. I hope this helps!
"""

STUDENT_PROSE = """\
ok so the parser was the hard part here.

i started with a big regex and that fell apart the second i had nested parens,
so i rewrote it as recursive descent. took two evenings. the tokenizer is still
ugly - i know it allocates a new list per line and that's dumb but i ran out of time.

what works: arithmetic, variables, the if/else form. what doesn't: functions. i
got about halfway and the scoping got confusing so i left the stub in eval.py, sorry.

testing: i wrote tests for the arithmetic path. the parser tests are thin. there's
one failing test i left in on purpose (test_nested_call) because i wanted to show
where i got to rather than delete it.

the thing i'd change with another week is the error messages. right now a syntax
error just says 'bad input' which is useless. i'd want line and column at minimum.
"""

ASSISTANT_CODE = '''\
def process_data(items):
    """Process the given items and return the result.

    Args:
        items: A list of items to process.
    """
    # Step 1: Initialize the result list
    result = []

    # Step 2: Iterate over the items
    for item in items:
        # Step 3: Process the item
        result.append(transform(item))

    # Step 4: Return the result
    return result


def transform(item):
    """Transform a single item."""
    # Define the multiplier
    multiplier = 2
    # Return the transformed value
    return item * multiplier


class DataProcessor:
    """A class for processing data."""

    def __init__(self, config):
        """Initialize the processor."""
        self.config = config

    def run(self, items):
        """Run the processor."""
        return process_data(items)
'''

STUDENT_CODE = """\
import re

TOKEN = re.compile(r"\\d+|[+*/()-]|\\s+")


def tokenize(src):
    out = []
    for m in TOKEN.finditer(src):
        t = m.group()
        if t.strip():
            out.append(t)
    return out


def parse(tokens):
    # TODO this only does left assoc, fix for pow
    pos = 0

    def expr():
        nonlocal pos
        left = term()
        while pos < len(tokens) and tokens[pos] in "+-":
            op = tokens[pos]
            pos += 1
            left = (op, left, term())
        return left

    def term():
        nonlocal pos
        # print(pos, tokens[pos])
        left = atom()
        while pos < len(tokens) and tokens[pos] in "*/":
            op = tokens[pos]
            pos += 1
            left = (op, left, atom())
        return left

    def atom():
        nonlocal pos
        t = tokens[pos]
        pos += 1
        if t == "(":
            e = expr()
            pos += 1
            return e
        return int(t)

    return expr()
"""


class TestWritingThatCameFromAModel:
    def test_the_assistant_register_is_picked_up(self):
        report = inspect(ASSISTANT_PROSE)

        assert report.score >= 0.7, (
            "an answer that opens with 'Certainly! Here's a breakdown', hedges, "
            "and signs off with 'I hope this helps' is the clearest case there is"
        )

    def test_a_person_writing_about_their_own_work_is_left_alone(self):
        report = inspect(STUDENT_PROSE)

        assert report.score == 0.0, (
            "a detector that flags someone's honest write-up of what they did "
            "not finish is worse than no detector at all"
        )

    def test_the_reasons_are_specific_enough_to_show_a_reviewer(self):
        report = inspect(ASSISTANT_PROSE)

        details = [signal.detail for signal in report.signals]
        assert details, "a flag with no stated reason cannot be reviewed"
        assert all(len(detail) > 12 for detail in details)

    def test_a_line_number_comes_back_for_signals_found_in_the_text(self):
        report = inspect(ASSISTANT_PROSE)

        located = [signal for signal in report.signals if signal.where]
        assert located, "a reviewer needs somewhere to look, not just a score"
        assert all(line >= 1 for signal in located for line in signal.where)


class TestSourceFiles:
    def test_narrated_steps_and_uniform_docstrings_are_noticed(self):
        report = inspect(ASSISTANT_CODE, is_code=True)

        assert report.score >= 0.5
        keys = {signal.key for signal in report.signals}
        assert "every_definition_documented" in keys

    def test_unfinished_work_reads_as_a_person(self):
        report = inspect(STUDENT_CODE, is_code=True)

        assert report.score == 0.0, (
            "a TODO and a commented-out print are the residue of someone "
            "working, and they should pull the score down, not up"
        )

    def test_prose_rules_do_not_fire_on_ordinary_code(self):
        report = inspect(STUDENT_CODE, is_code=True)

        keys = {signal.key for signal in report.signals}
        assert "typographic_quotes" not in keys
        assert "uniform_structure" not in keys


class TestHiddenMarkers:
    def test_a_run_of_zero_width_characters_is_reported(self):
        report = inspect("This\u200b\u200bis an answer with hidden marks in it.")

        assert any(signal.key == "invisible_run" for signal in report.signals)

    def test_one_stray_zero_width_character_is_not_enough(self):
        report = inspect("A pasted\u200bword should not condemn anyone.")

        assert not any(signal.key == "invisible_run" for signal in report.signals)


class TestScoring:
    def test_the_score_stays_inside_zero_and_one(self):
        for text, is_code in (
            (ASSISTANT_PROSE, False),
            (STUDENT_PROSE, False),
            (ASSISTANT_CODE, True),
            (STUDENT_CODE, True),
            ("", False),
        ):
            report = inspect(text, is_code=is_code)
            assert 0.0 <= report.score <= 1.0

    def test_empty_input_is_not_an_accusation(self):
        assert inspect("").score == 0.0

    @pytest.mark.parametrize(
        "text",
        [
            "See attached.",
            "Done - ran out of time on part 3.",
            "# Notes\n\nStill working on this.",
        ],
    )
    def test_short_notes_are_not_flagged(self, text: str):
        assert inspect(text).score == 0.0
