from __future__ import annotations

import os
import re
from contextlib import closing, contextmanager
from io import BytesIO
from urllib.parse import urlsplit

import boto3
import httpx
from botocore.awsrequest import AWSResponse
from botocore.config import Config
from django.conf import settings

from gradellm.integrations import egress

MAX_FETCH_BYTES = 64 * 1024 * 1024
MAX_LIST_BYTES = 4 * 1024 * 1024
MAX_LIST_PAGES = 10
MAX_LIST_OBJECTS = 2000


def limit_error(limit):
    return ValueError(
        f"S3 import exceeds the {limit} limit. Choose a narrower prefix and retry."
    )


def _origin(value: str) -> str:
    parsed = urlsplit(value)
    host = parsed.hostname
    if not host or parsed.scheme not in {"http", "https"}:
        raise ValueError
    authority = f"[{host}]" if ":" in host else host
    if parsed.port is not None:
        authority += f":{parsed.port}"
    origin = f"{parsed.scheme}://{authority}"
    if not origin.isascii() or "\\" in origin or value.lower() not in {origin, origin + "/"}:
        raise ValueError
    return origin


def configuration_errors(config, credentials):
    storage = settings.STORAGES["default"].get("OPTIONS", {})
    bucket = config.get("bucket")
    if (
        not isinstance(bucket, str)
        or not re.fullmatch("[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bucket)
        or ".." in bucket
    ):
        return ["a valid source bucket name"]
    if bucket in {
        storage.get("bucket_name"),
        getattr(settings, "AWS_STORAGE_BUCKET_NAME", None),
        os.environ.get("AWS_STORAGE_BUCKET_NAME"),
    }:
        return ["a separate source bucket from GradeLLM storage"]
    if credentials["access_key_id"] in {
        storage.get("access_key"),
        getattr(settings, "AWS_ACCESS_KEY_ID", None),
        getattr(settings, "AWS_S3_ACCESS_KEY_ID", None),
        os.environ.get("AWS_ACCESS_KEY_ID"),
        os.environ.get("AWS_S3_ACCESS_KEY_ID"),
    }:
        return ["a separate read-only source account"]
    if any(
        not value.isascii() or not value.isprintable() or " " in value
        for value in (credentials["access_key_id"], credentials["secret_access_key"])
    ):
        return ["source credentials without whitespace or control characters"]
    region = config.get("region", "us-east-1")
    if not isinstance(region, str) or not re.fullmatch("[a-z0-9][a-z0-9-]{0,62}", region):
        return ["a valid S3 region"]
    if not isinstance(config.get("prefix", ""), str):
        return ["a text prefix"]
    endpoint = config.get("endpoint_url", "")
    if not isinstance(endpoint, str):
        return ["an S3 endpoint URL"]
    if endpoint:
        try:
            _origin(endpoint)
        except ValueError:
            return ["an S3 API origin without credentials, path, query or fragment"]
    return []


class _ResponseBody(BytesIO):
    def stream(self):
        yield self.read()


@contextmanager
def source_client(config, credentials):
    region = config.get("region", "us-east-1")
    endpoint = config.get("endpoint_url")
    domain = "amazonaws.com.cn" if region.startswith("cn-") else "amazonaws.com"
    origin = _origin(endpoint) if endpoint else f"https://s3.{region}.{domain}"
    transport, pinned = egress.client(
        origin,
        s3_source=bool(endpoint),
        trust_env=False,
        follow_redirects=False,
        timeout=httpx.Timeout(45.0, connect=10.0),
    )
    remaining = MAX_FETCH_BYTES
    pages = 0

    def send(request, **kwargs):
        nonlocal remaining, pages
        if request.method != "GET" or not request.url.startswith(origin + "/"):
            raise egress.EgressRefused("S3 source request changed destination.")
        listing = urlsplit(request.url).path.rstrip("/") == f"/{config['bucket']}"
        if listing:
            pages += 1
            if pages > MAX_LIST_PAGES:
                raise limit_error("listing page count")
        response_limit = MAX_LIST_BYTES if listing else settings.GRADELLM["MAX_ASSET_BYTES"]
        url = pinned + request.url[len(origin) :]
        headers = httpx.Headers(request.headers)
        headers.pop("host", None)
        with transport.stream("GET", url, headers=headers) as response:
            if response.is_redirect:
                raise egress.EgressRefused(
                    "S3 redirects are disabled. Check the source region."
                )
            if response.status_code != 200:
                raise ValueError(f"S3 source returned HTTP {response.status_code}.")
            body = _ResponseBody()
            for chunk in response.iter_raw(chunk_size=65536):
                remaining -= len(chunk)
                if remaining < 0:
                    raise limit_error("total download size")
                if body.tell() + len(chunk) > response_limit:
                    raise limit_error("listing size" if listing else "file size")
                body.write(chunk)
            body.seek(0)
            return AWSResponse(request.url, response.status_code, response.headers, body)

    with transport:
        client = boto3.client(
            "s3",
            endpoint_url=origin,
            region_name=region,
            aws_access_key_id=credentials["access_key_id"],
            aws_secret_access_key=credentials["secret_access_key"],
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
                ignore_configured_endpoint_urls=True,
                proxies={},
                retries={"total_max_attempts": 1},
            ),
        )
        with closing(client):
            client.meta.events.register_first("before-send.s3", send)
            yield client
