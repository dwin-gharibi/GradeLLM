from __future__ import annotations

import io
import random

import pytest

from gradellm.detection import perceptual, plagiarism

ORIGINAL = """
import math


def mean(values):
    total = 0.0
    for value in values:
        total += value
    return total / len(values)


def variance(values):
    m = mean(values)
    acc = 0.0
    for value in values:
        acc += (value - m) ** 2
    return acc / len(values)


def stddev(values):
    return math.sqrt(variance(values))


class Stats:
    def __init__(self, values):
        self.values = list(values)

    def summary(self):
        return {
            "mean": mean(self.values),
            "variance": variance(self.values),
            "stddev": stddev(self.values),
        }
"""

RENAMED = """
import math


def average(numbers):
    running = 0.0
    for number in numbers:
        running += number
    return running / len(numbers)


def spread(numbers):
    avg = average(numbers)
    accumulator = 0.0
    for number in numbers:
        accumulator += (number - avg) ** 2
    return accumulator / len(numbers)


def deviation(numbers):
    return math.sqrt(spread(numbers))


class Summary:
    def __init__(self, numbers):
        self.numbers = list(numbers)

    def report(self):
        return {
            "mean": average(self.numbers),
            "variance": spread(self.numbers),
            "stddev": deviation(self.numbers),
        }
"""

REORDERED = '''
"""Statistics helpers for the assignment."""
import math


class Stats:
    # Holds the sample.
    def __init__(self, values):
        self.values = list(values)

    def summary(self):
        # Everything the report needs.
        return {
            "mean": mean(self.values),
            "variance": variance(self.values),
            "stddev": stddev(self.values),
        }


def stddev(values):
    # Square root of the variance.
    return math.sqrt(variance(values))


def variance(values):
    m = mean(values)
    acc = 0.0
    for value in values:
        acc += (value - m) ** 2
    return acc / len(values)


def mean(values):
    total = 0.0
    for value in values:
        total += value
    return total / len(values)
'''

UNRELATED = """
import json
from pathlib import Path


def load_config(path):
    with open(path) as handle:
        return json.load(handle)


def save_config(path, data):
    Path(path).write_text(json.dumps(data, indent=2))


class ConfigStore:
    def __init__(self, root):
        self.root = Path(root)

    def read(self, name):
        return load_config(self.root / f"{name}.json")

    def write(self, name, data):
        save_config(self.root / f"{name}.json", data)
"""


class TestCopiesThatTryToHide:
    def test_renaming_every_identifier_changes_nothing(self):
        result = plagiarism.compare(ORIGINAL, RENAMED)

        assert result.score >= 0.95, (
            "renaming is the first thing anyone tries; a detector that reads "
            "identifiers rather than structure is worth nothing"
        )

    def test_reordering_and_commenting_still_matches(self):
        result = plagiarism.compare(ORIGINAL, REORDERED)

        assert result.score >= 0.85
        assert result.longest_run >= 20

    def test_both_evasions_at_once_still_matches(self):
        result = plagiarism.compare(RENAMED, REORDERED)

        assert result.score >= 0.85

    def test_reformatting_alone_is_invisible(self):
        squashed = "\n".join(line.strip() for line in ORIGINAL.splitlines() if line.strip())

        assert plagiarism.compare(ORIGINAL, squashed).score >= 0.98


class TestWorkThatIsSimplyDifferent:
    def test_a_different_program_does_not_look_copied(self):
        result = plagiarism.compare(ORIGINAL, UNRELATED)

        assert result.score < 0.55, (
            "two students writing ordinary Python share boilerplate; the "
            "threshold has to sit above that or every cohort is an incident"
        )

    def test_an_empty_file_matches_nothing(self):
        assert plagiarism.compare("", ORIGINAL).score == 0.0
        assert plagiarism.compare(ORIGINAL, "").score == 0.0


class TestTheTwoMethodsSeparately:
    def test_fingerprints_survive_renaming(self):
        left = plagiarism.fingerprint(ORIGINAL)
        right = plagiarism.fingerprint(RENAMED)

        assert plagiarism.containment(left, right) >= 0.95
        assert plagiarism.jaccard(left, right) >= 0.9

    def test_winnowing_picks_a_bounded_sample_not_every_gram(self):
        tokens = [str(n % 7) for n in range(500)]

        selected = plagiarism.winnow(tokens, k=5, window=4)

        assert selected, "winnowing must keep something to compare"
        assert len(selected) < 500, "the point of winnowing is to keep a fraction"
        assert all(0 <= position < 500 for _, position in selected)

    def test_the_same_text_fingerprints_the_same_way_every_run(self):
        first = plagiarism.fingerprint(ORIGINAL).hashes
        second = plagiarism.fingerprint(ORIGINAL).hashes

        assert first == second, (
            "fingerprints are compared across processes and runs, so a salted "
            "hash would make two identical files look unrelated"
        )

    def test_tiling_reports_where_the_shared_run_is(self):
        result = plagiarism.compare(ORIGINAL, REORDERED)

        assert result.regions
        assert all(region["tokens"] > 0 for region in result.regions)
        assert all(region["left_line"] >= 1 for region in result.regions)

    def test_tiling_will_not_reuse_a_token_in_two_tiles(self):
        left = ["a"] * 40
        right = ["a"] * 40

        report = plagiarism.greedy_string_tiling(left, right, minimum=5)

        assert report.covered <= 40


class TestProse:
    def test_a_copied_essay_is_caught_even_reworded_around_the_edges(self):
        essay = (
            "The industrial revolution reshaped labour in ways that were neither "
            "planned nor understood at the time. Factory owners chased throughput. "
            "Workers absorbed the cost in hours and in health. The state arrived late, "
            "and arrived reluctantly, and what it eventually built was a compromise "
            "between the two. That compromise is still visible in every labour statute "
            "written since, which is why arguments about the working week keep "
            "returning to the same nineteenth century ground."
        )
        edited = essay.replace("Factory owners chased throughput. ", "").replace(
            "which is why", "and that is why"
        )

        result = plagiarism.compare(essay, edited, is_code=False, minimum_match=6)

        assert result.score >= 0.7

    def test_two_essays_on_the_same_topic_are_not_flagged(self):
        first = (
            "The industrial revolution reshaped labour in ways nobody planned. "
            "Owners chased output and workers paid for it in hours and health."
        )
        second = (
            "Between 1780 and 1850 the composition of the English workforce changed "
            "beyond recognition, and the statutes that followed were written in response."
        )

        assert plagiarism.compare(first, second, is_code=False).score < 0.55


def _picture(seed: int, size: tuple[int, int] = (240, 180)) -> bytes:
    from PIL import Image, ImageDraw

    rng = random.Random(seed)
    image = Image.new("RGB", size, (rng.randrange(256), rng.randrange(256), rng.randrange(256)))
    draw = ImageDraw.Draw(image)
    for _ in range(24):
        box = [rng.randrange(size[0]), rng.randrange(size[1])] * 2
        box[2] = rng.randrange(size[0])
        box[3] = rng.randrange(size[1])
        draw.rectangle(
            [
                min(box[0], box[2]),
                min(box[1], box[3]),
                max(box[0], box[2]),
                max(box[1], box[3]),
            ],
            fill=(rng.randrange(256), rng.randrange(256), rng.randrange(256)),
        )
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _resaved(data: bytes, **options) -> bytes:
    from PIL import Image

    image = Image.open(io.BytesIO(data))
    if options.get("scale"):
        image = image.resize(
            (int(image.width * options["scale"]), int(image.height * options["scale"]))
        )
    buffer = io.BytesIO()
    image.save(
        buffer,
        format=options.get("format", "PNG"),
        **({"quality": options["quality"]} if options.get("quality") else {}),
    )
    return buffer.getvalue()


class TestImages:
    def test_re_saving_as_jpeg_does_not_hide_a_copy(self):
        original = _picture(1)

        score = perceptual.similarity(
            perceptual.hashes(original),
            perceptual.hashes(_resaved(original, format="JPEG", quality=55)),
        )

        assert score >= 0.9, (
            "a byte hash is defeated by re-saving, which is why the comparison "
            "has to be perceptual"
        )

    @pytest.mark.parametrize("scale", [0.5, 2.0])
    def test_rescaling_does_not_hide_a_copy(self, scale: float):
        original = _picture(2)

        score = perceptual.similarity(
            perceptual.hashes(original), perceptual.hashes(_resaved(original, scale=scale))
        )

        assert score >= 0.9

    def test_two_different_pictures_score_nothing(self):
        score = perceptual.similarity(
            perceptual.hashes(_picture(3)), perceptual.hashes(_picture(4))
        )

        assert score < 0.3

    def test_generation_settings_left_in_the_file_are_reported(self):
        from PIL import Image, PngImagePlugin

        info = PngImagePlugin.PngInfo()
        info.add_text("parameters", "a cat, steps: 30, sampler: Euler a, cfg_scale: 7")
        buffer = io.BytesIO()
        Image.open(io.BytesIO(_picture(5))).save(buffer, format="PNG", pnginfo=info)

        report = perceptual.provenance(buffer.getvalue())

        assert report.score >= 0.8
        assert report.signals

    def test_a_named_tool_in_the_metadata_is_reported(self):
        from PIL import Image, PngImagePlugin

        info = PngImagePlugin.PngInfo()
        info.add_text("Software", "Midjourney v6")
        buffer = io.BytesIO()
        Image.open(io.BytesIO(_picture(6))).save(buffer, format="PNG", pnginfo=info)

        report = perceptual.provenance(buffer.getvalue())

        assert report.generator == "Midjourney"

    def test_a_picture_with_no_metadata_is_not_accused(self):
        report = perceptual.provenance(_picture(7))

        assert report.score == 0.0, (
            "stripping metadata is trivial, so its absence is not evidence of "
            "anything and must not be treated as such"
        )

    def test_something_that_is_not_an_image_does_not_raise(self):
        assert perceptual.provenance(b"not an image at all").score == 0.0


class TestContentFamilies:
    def test_every_kind_maps_somewhere(self):
        from gradellm.core.enums import AssetKind
        from gradellm.detection import content

        for kind, _ in AssetKind.choices:
            assert content.family(kind) in (
                content.CODE,
                content.TEXT,
                content.IMAGE,
                content.OPAQUE,
            )

    def test_the_kinds_that_can_be_compared_are_the_ones_with_content(self):
        from gradellm.core.enums import AssetKind
        from gradellm.detection import content

        assert content.is_comparable(AssetKind.SOURCE_CODE)
        assert content.is_comparable(AssetKind.PDF)
        assert content.is_comparable(AssetKind.IMAGE)
        assert not content.is_comparable(AssetKind.VIDEO)


@pytest.mark.django_db
class TestTheWorkerOverAWholeSubmission:
    def _compare(self, tenant, assignment, learner, mine: list, theirs: list):
        from gradellm.evaluation.models import EvaluationRun
        from gradellm.evaluation.orchestrator import asset_view
        from gradellm.submissions.models import Learner
        from gradellm.submissions.services import IncomingFile, ingest_submission
        from gradellm.workers.base import WorkerContext, worker_registry

        other = Learner.objects.create(tenant=tenant, display_name="Someone Else")
        ingest_submission(
            tenant=tenant,
            assignment=assignment,
            learner=other,
            files=[IncomingFile(path=path, data=data) for path, data in theirs],
        )
        submission = ingest_submission(
            tenant=tenant,
            assignment=assignment,
            learner=learner,
            files=[IncomingFile(path=path, data=data) for path, data in mine],
        )
        run = EvaluationRun.objects.create(
            tenant=tenant, submission=submission, rubric=assignment.default_rubric
        )
        views = [asset_view(asset) for asset in submission.assets.all()]
        worker = worker_registry.get("integrity.similarity")
        ctx = WorkerContext(
            run_id=str(run.id), tenant_slug=tenant.slug, assets=views, criteria=[]
        )
        evidence = worker.builder(ctx)
        worker.run(ctx, evidence)
        return {draft.key: draft for draft in evidence.drafts}

    def test_a_renamed_copy_of_a_peers_code_is_reported(self, tenant, assignment, learner):
        drafts = self._compare(
            tenant,
            assignment,
            learner,
            [("stats.py", RENAMED.encode())],
            [("stats.py", ORIGINAL.encode())],
        )

        assert "integrity.high_similarity" in drafts
        match = drafts["integrity.high_similarity"].artifacts["matches"][0]
        assert match["similarity"] >= 0.9
        assert match["method"] == "fingerprints and token runs"

    def test_a_re_saved_copy_of_a_peers_image_is_reported(self, tenant, assignment, learner):
        original = _picture(11)

        drafts = self._compare(
            tenant,
            assignment,
            learner,
            [("diagram.png", _resaved(original, scale=0.5))],
            [("diagram.png", original)],
        )

        assert "integrity.high_similarity" in drafts
        match = drafts["integrity.high_similarity"].artifacts["matches"][0]
        assert match["method"] == "perceptual hashing", (
            "an image that was rescaled has a different byte hash, so only a "
            "perceptual comparison can see it"
        )

    def test_a_mixed_submission_of_original_work_is_left_alone(
        self, tenant, assignment, learner
    ):
        drafts = self._compare(
            tenant,
            assignment,
            learner,
            [
                ("app.py", ORIGINAL.encode()),
                ("notes.md", (b"My own notes about the assignment. " * 40)),
                ("chart.png", _picture(12)),
            ],
            [
                ("app.py", UNRELATED.encode()),
                ("notes.md", (b"Entirely different notes on a different design. " * 40)),
                ("chart.png", _picture(13)),
            ],
        )

        assert "integrity.high_similarity" not in drafts
        assert "integrity.no_matches" in drafts

    def test_a_submission_of_video_and_audio_does_not_break_the_worker(
        self, tenant, assignment, learner
    ):
        drafts = self._compare(
            tenant,
            assignment,
            learner,
            [("demo.mp4", b"\x1a\x45\xdf\xa3" + b"\x00" * 900)],
            [("demo.mp4", b"\x1a\x45\xdf\xa3" + b"\xff" * 900)],
        )

        assert "integrity.no_matches" in drafts, (
            "kinds this platform cannot compare must fall through quietly "
            "rather than failing the step"
        )
