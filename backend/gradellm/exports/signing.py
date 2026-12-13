from __future__ import annotations

from django.core import signing

SALT = "gradellm.exports.download"


class InvalidDownloadToken(Exception):
    pass


def issue_token(job) -> str:
    return signing.dumps(
        {"job": str(job.id), "tenant": str(job.tenant_id), "key": job.storage_key},
        salt=SALT,
    )


def resolve_token(token: str, *, max_age_seconds: int):
    from gradellm.exports.models import ExportJob

    try:
        payload = signing.loads(token, salt=SALT, max_age=max_age_seconds)
    except signing.SignatureExpired as exc:
        raise InvalidDownloadToken("this download link has expired") from exc
    except signing.BadSignature as exc:
        raise InvalidDownloadToken("this download link is not valid") from exc

    job = (
        ExportJob.objects.filter(id=payload.get("job"), tenant__is_active=True)
        .select_related("tenant")
        .first()
    )
    if job is None:
        raise InvalidDownloadToken("this export no longer exists")
    if str(job.tenant_id) != payload.get("tenant") or job.storage_key != payload.get("key"):
        raise InvalidDownloadToken("this download link no longer matches the export")
    if not job.is_downloadable:
        raise InvalidDownloadToken("this export is not available for download")
    return job
