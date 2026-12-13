from __future__ import annotations

import ipaddress
import secrets

from django.conf import settings


def _networks() -> list[ipaddress._BaseNetwork]:
    raw = settings.GRADELLM.get("TRUSTED_PROXIES") or []
    networks = []
    for entry in raw:
        try:
            networks.append(ipaddress.ip_network(str(entry).strip(), strict=False))
        except ValueError:
            continue
    return networks


def _trusted(address: str, networks: list) -> bool:
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        return False
    return any(parsed in network for network in networks)


def client_ip(request) -> str:
    remote = (request.META.get("REMOTE_ADDR") or "").strip()

    networks = _networks()
    if not networks or not _trusted(remote, networks):
        return remote

    chain = [
        part.strip()
        for part in (request.META.get("HTTP_X_FORWARDED_FOR") or "").split(",")
        if part.strip()
    ]
    for candidate in reversed(chain):
        if not _trusted(candidate, networks):
            return candidate
    return chain[0] if chain else remote


def _within(address: str, raw: list) -> bool:
    networks = []
    for entry in raw:
        try:
            networks.append(ipaddress.ip_network(str(entry).strip(), strict=False))
        except ValueError:
            continue
    return _trusted(address, networks)


def metrics_allowed(request) -> bool:
    token = str(settings.GRADELLM.get("METRICS_TOKEN") or "")
    if token:
        header = request.META.get("HTTP_AUTHORIZATION", "")
        offered = header[7:].strip() if header.startswith("Bearer ") else ""
        if offered and secrets.compare_digest(offered, token):
            return True

    return _within(client_ip(request), settings.GRADELLM.get("METRICS_NETWORKS") or [])


__all__ = ["client_ip", "metrics_allowed"]
