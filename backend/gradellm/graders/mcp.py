from __future__ import annotations

import base64
import json
import re
import time
from urllib.parse import urlsplit

import httpx
from cryptography.fernet import Fernet, InvalidToken
from django.utils.crypto import salted_hmac

from gradellm.integrations import egress

VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")
MAX_RESPONSE = 256 * 1024
TOOL_NAME = re.compile(r"[a-zA-Z0-9_.-]{1,128}")


class MCPError(ValueError):
    pass


def _cipher(ext):
    key = salted_hmac("gradellm.mcp.v1", f"{ext.tenant_id}:{ext.pk}", algorithm="sha256")
    return Fernet(base64.urlsafe_b64encode(key.digest()))


def seal(ext, token):
    return _cipher(ext).encrypt(token.encode()).decode() if token else ""


def credential(ext):
    if not ext.encrypted_token:
        return ""
    try:
        return _cipher(ext).decrypt(ext.encrypted_token.encode()).decode()
    except InvalidToken as exc:
        raise MCPError("Re-enter the MCP token in the extension editor.") from exc


def check_endpoint(endpoint):
    try:
        url = urlsplit(endpoint)
        if (
            url.scheme != "https"
            or url.query
            or url.fragment
            or url.username is not None
            or not url.hostname
        ):
            raise ValueError
        egress.check(endpoint, purpose="mcp")
    except ValueError as exc:
        raise MCPError(
            "Use an approved HTTPS endpoint without credentials, query or fragment."
        ) from exc
    return endpoint


def _read(response, request_id, deadline):
    is_stream = (
        response.headers.get("content-type", "").split(";")[0].strip() == "text/event-stream"
    )
    buf = bytearray()
    total = 0
    for chunk in response.iter_bytes():
        total += len(chunk)
        if total > MAX_RESPONSE or time.monotonic() > deadline:
            raise MCPError("MCP response exceeded its size or time limit.")
        buf.extend(chunk)
        if is_stream:
            while separator := re.search(rb"\r?\n\r?\n", buf):
                frame = bytes(buf[: separator.start()])
                del buf[: separator.end()]
                data = b"\n".join(
                    line[5:].lstrip()
                    for line in frame.splitlines()
                    if line.startswith(b"data:")
                )
                if data:
                    packet = json.loads(data)
                    if isinstance(packet, dict) and packet.get("id") == request_id:
                        return packet
    if not is_stream and buf:
        return json.loads(buf)
    raise MCPError("Missing MCP response.")


def _exchange(endpoint, token, selected, arguments):
    check_endpoint(endpoint)
    headers = {"Accept": "application/json, text/event-stream", "Accept-Encoding": "identity"}
    if token:
        headers["Authorization"] = "Bearer " + token
    deadline = time.monotonic() + 15
    transport, pinned = egress.client(endpoint, headers=headers, timeout=5.0)
    with transport as client:

        def rpc(method, params, request_id=None):
            message = {"jsonrpc": "2.0", "method": method, "params": params}
            if request_id is not None:
                message["id"] = request_id
            if time.monotonic() > deadline:
                raise MCPError("MCP time limit reached.")
            with client.stream("POST", pinned, json=message) as response:
                if not 200 <= response.status_code < 300:
                    raise MCPError(f"MCP returned HTTP {response.status_code}.")
                if request_id is None:
                    return {}
                if method == "initialize" and (
                    session := response.headers.get("mcp-session-id")
                ):
                    if not re.fullmatch(r"[!-~]{1,256}", session):
                        raise MCPError("Invalid MCP session identifier.")
                    client.headers["Mcp-Session-Id"] = session
                packet = _read(response, request_id, deadline)
            if (
                not isinstance(packet, dict)
                or packet.get("jsonrpc") != "2.0"
                or packet.get("id") != request_id
                or "error" in packet
                or not isinstance(packet.get("result"), dict)
            ):
                raise MCPError(f"MCP rejected {method} or returned an invalid response.")
            return packet["result"]

        hello = rpc(
            "initialize",
            {
                "protocolVersion": VERSIONS[0],
                "clientInfo": {"name": "GradeLLM", "version": "1.0"},
                "capabilities": {},
            },
            1,
        )
        version = hello.get("protocolVersion")
        if version not in VERSIONS:
            raise MCPError("Unsupported MCP protocol version.")
        client.headers["MCP-Protocol-Version"] = version
        rpc("notifications/initialized", {})
        options = {}
        params = {}
        for i in range(4):
            page = rpc("tools/list", params, 2 + i)
            tools = page.get("tools")
            if not isinstance(tools, list):
                raise MCPError("Invalid MCP tool list.")
            for item in tools:
                if not isinstance(item, dict):
                    continue
                name = item.get("name")
                annotations = item.get("annotations")
                schema = item.get("inputSchema")
                if (
                    not isinstance(name, str)
                    or not TOOL_NAME.fullmatch(name)
                    or not isinstance(annotations, dict)
                    or annotations.get("readOnlyHint") is not True
                    or not isinstance(schema, dict)
                ):
                    continue
                fields = schema.get("properties")
                options[name] = {
                    "name": name,
                    "inputs": list(fields)[:32] if isinstance(fields, dict) else [],
                }
                if len(options) >= 100:
                    break
            cursor = page.get("nextCursor")
            if (
                not isinstance(cursor, str)
                or not cursor
                or len(options) >= 100
                or selected in options
            ):
                break
            params = {"cursor": cursor}
        if not selected:
            return list(options.values())
        if selected not in options:
            raise MCPError("The selected tool is missing or no longer declared read-only.")
        result = rpc("tools/call", {"name": selected, "arguments": arguments}, 6)
        if result.get("isError"):
            raise MCPError("The MCP tool failed. Check its configured arguments.")
        blocks = result.get("content")
        if not isinstance(blocks, list):
            raise MCPError("This MCP tool did not return text.")
        text = "\n".join(
            b["text"]
            for b in blocks
            if isinstance(b, dict)
            and b.get("type") == "text"
            and isinstance(b.get("text"), str)
        )
        if not text.strip():
            raise MCPError("This MCP tool did not return text.")
        if token:
            text = text.replace(token, "[redacted]")
        return text[:4096].encode("utf-8", "replace").decode()


def exchange(endpoint, token="", selected="", arguments=None):
    try:
        return _exchange(endpoint, token, selected, arguments or {})
    except MCPError:
        raise
    except (httpx.HTTPError, ValueError, RecursionError, OverflowError) as exc:
        raise MCPError(
            "Could not read the MCP response. Verify the URL and server configuration."
        ) from exc


def invoke(ext):
    return exchange(ext.endpoint, credential(ext), ext.remote_tool, ext.arguments)
