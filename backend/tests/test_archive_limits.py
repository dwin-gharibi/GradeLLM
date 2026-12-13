from __future__ import annotations

import io
import zipfile

import pytest
from django.conf import settings

from gradellm.core.exceptions import ConfigurationError
from gradellm.submissions.services import IncomingFile, expand_archives, ingest_submission

pytestmark = pytest.mark.django_db


def archive(count: int, *, size: int = 32, name: str = "bundle.zip") -> IncomingFile:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as handle:
        for index in range(count):
            handle.writestr(f"f{index}.txt", "x" * size)
    return IncomingFile(path=name, data=buffer.getvalue())


class TestAnArchiveCannotOutrunTheLimits:
    def test_it_cannot_carry_more_files_than_a_submission_may_hold(self, settings):
        settings.GRADELLM = {**settings.GRADELLM, "MAX_ASSETS_PER_SUBMISSION": 50}

        with pytest.raises(ConfigurationError, match="expands past"):
            expand_archives([archive(200)])

    def test_it_cannot_unpack_to_more_bytes_than_a_submission_may_hold(self, settings):
        settings.GRADELLM = {**settings.GRADELLM, "MAX_EXPANDED_BYTES": 1024}

        with pytest.raises(ConfigurationError, match="expands past"):
            expand_archives([archive(200, size=64)])

    def test_nested_archives_share_one_budget(self, settings):
        settings.GRADELLM = {**settings.GRADELLM, "MAX_ASSETS_PER_SUBMISSION": 30}

        inner = archive(20, name="inner.zip")
        outer = io.BytesIO()
        with zipfile.ZipFile(outer, "w") as handle:
            for index in range(3):
                handle.writestr(f"inner{index}.zip", inner.data)

        with pytest.raises(ConfigurationError, match="expands past"):
            expand_archives([IncomingFile(path="outer.zip", data=outer.getvalue())])

    def test_an_ordinary_archive_still_comes_through(self):
        expanded = expand_archives([archive(20)])

        assert len(expanded) == 21, "the archive is kept alongside the 20 files in it"
        assert all(item.data for item in expanded), "an entry was expanded with no content"
        assert len({item.data for item in expanded}) > 1, (
            "every entry carries identical bytes, so they would all share one "
            "content hash and one storage key"
        )


class TestIngestingAnArchive:
    def test_the_limit_is_enforced_on_what_the_archive_holds(
        self, tenant, assignment, settings
    ):
        settings.GRADELLM = {**settings.GRADELLM, "MAX_ASSETS_PER_SUBMISSION": 25}

        with pytest.raises(ConfigurationError):
            ingest_submission(tenant=tenant, assignment=assignment, files=[archive(400)])

    def test_an_archive_within_the_limit_is_ingested(self, tenant, assignment):
        submission = ingest_submission(
            tenant=tenant, assignment=assignment, files=[archive(12)]
        )

        assert submission.assets.count() >= 12
        assert settings.GRADELLM["MAX_ASSETS_PER_SUBMISSION"] >= 12
