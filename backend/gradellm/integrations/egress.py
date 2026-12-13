from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urlparse, urlunparse

import httpx
import structlog
from django.conf import settings

logger = structlog.get_logger(__name__)

DEFAULT_PORTS = frozenset({80, 443, 8000, 8080, 8443})


class EgressRefused(ValueError):
    pass


@dataclass(frozen=True)
class Approved:
    url: str
    host: str
    address: str
    port: int


def _policy() -> dict:
    configured = getattr(settings, "GRADELLM", {}) or {}
    egress = configured.get("EGRESS") or {}
    return {
        "allow_http": bool(egress.get("ALLOW_HTTP", False)),
        "allow_private": bool(egress.get("ALLOW_PRIVATE", False)),
        "allow_hosts": {str(h).lower().strip() for h in egress.get("ALLOW_HOSTS", []) if h},
        "ports": frozenset(egress.get("PORTS") or DEFAULT_PORTS),
    }


def _addresses(host: str, port: int) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise EgressRefused(f"{host} does not resolve: {exc}") from exc
    return [info[4][0] for info in infos]


def _is_public(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False

    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped

    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or (
            isinstance(ip, ipaddress.IPv4Address)
            and ip in ipaddress.ip_network("100.64.0.0/10")
        )
    )


def check(url: str, *, purpose: str = "request", s3_source: bool = False) -> Approved:
    try:
        return _check_impl(url, purpose=purpose, s3_source=s3_source)
    except EgressRefused:
        from gradellm.observability import metrics

        metrics.egress_denied.labels(purpose=purpose).inc()
        raise


def _check_impl(url: str, *, purpose: str = "request", s3_source: bool = False) -> Approved:
    policy = _policy()
    try:
        parsed = urlparse((url or "").strip())
        explicit_port = parsed.port
    except ValueError as exc:
        raise EgressRefused("Invalid URL host or port") from exc

    if parsed.scheme not in {"http", "https"}:
        raise EgressRefused(
            f"{parsed.scheme or 'that'} is not a scheme this platform will {purpose} over; "
            "use https"
        )
    if parsed.scheme == "http" and not policy["allow_http"]:
        raise EgressRefused(
            "plain http is refused: a credential and a learner's grade would cross "
            "the network in the clear. Use https, or set EGRESS.ALLOW_HTTP for a "
            "deployment where that is genuinely fine."
        )
    if parsed.username or parsed.password:
        raise EgressRefused(
            "credentials in the URL are refused - they end up in logs. Put the "
            "secret in the connection's credentials instead."
        )

    host = (parsed.hostname or "").lower()
    if not host:
        raise EgressRefused("that URL has no host")

    port = (
        explicit_port
        if explicit_port is not None
        else (443 if parsed.scheme == "https" else 80)
    )
    if s3_source and host not in policy["allow_hosts"]:
        raise EgressRefused(
            "An operator must approve this S3 source host in EGRESS.ALLOW_HOSTS."
        )
    if port not in policy["ports"] and not (s3_source and port == 9000):
        raise EgressRefused(
            f"port {port} is not one this platform will {purpose} on "
            f"({', '.join(str(p) for p in sorted(policy['ports']))})"
        )

    if host in policy["allow_hosts"]:
        addresses = _addresses(host, port)
        return Approved(url=url, host=host, address=addresses[0], port=port)

    addresses = _addresses(host, port)
    private = [address for address in addresses if not _is_public(address)]
    if private and not policy["allow_private"]:
        raise EgressRefused(
            f"{host} resolves to {private[0]}, which is not a public address. "
            "This platform does not make requests into its own network. If that "
            "host is genuinely yours, add it to EGRESS.ALLOW_HOSTS."
        )

    return Approved(url=url, host=host, address=addresses[0], port=port)


def client(url: str, *, s3_source: bool = False, **kwargs) -> tuple[httpx.Client, str]:
    approved = check(url, s3_source=s3_source)
    parsed = urlparse(approved.url)

    literal = f"[{approved.address}]" if ":" in approved.address else approved.address
    pinned = urlunparse(
        (
            parsed.scheme,
            f"{literal}:{approved.port}",
            parsed.path,
            parsed.params,
            parsed.query,
            parsed.fragment,
        )
    )

    headers = dict(kwargs.pop("headers", {}) or {})
    host = approved.host.encode("idna").decode("ascii")
    authority = f"[{host}]" if ":" in host else host
    if approved.port != (443 if parsed.scheme == "https" else 80):
        authority += f":{approved.port}"
    headers.setdefault("Host", authority)
    kwargs.setdefault("follow_redirects", False)

    if parsed.scheme == "https":

        def tls_identity(request: httpx.Request) -> None:
            request.extensions["sni_hostname"] = host

        hooks = dict(kwargs.get("event_hooks") or {})
        hooks["request"] = [*hooks.get("request", ()), tls_identity]
        kwargs["event_hooks"] = hooks

    return (
        httpx.Client(
            headers=headers,
            verify=kwargs.pop("verify", True),
            **kwargs,
        ),
        pinned,
    )


def guard_config(
    config: dict,
    keys: tuple[str, ...] = ("url", "base_url", "lineitem_url", "token_url", "endpoint_url"),
    *,
    credentials: dict | None = None,
    credential_keys: tuple[str, ...] = ("webhook_url",),
    connector: str = "",
) -> None:
    for key in keys:
        value = (config or {}).get(key)
        if value is not None and (not isinstance(value, str) or (value and not value.strip())):
            raise EgressRefused(f"Invalid URL for {key}")
        if value:
            check(
                value,
                purpose=f"reach for {key}",
                s3_source=connector == "s3" and key == "endpoint_url",
            )
    if credentials:
        for key in credential_keys:
            value = credentials.get(key)
            if isinstance(value, str) and value.strip():
                check(value, purpose=f"reach for credentials.{key}")


__all__ = ["Approved", "EgressRefused", "check", "client", "guard_config"]
