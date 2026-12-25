"""Minimal HTTPS client for the public competition workflow. No browser profile access."""

from __future__ import annotations

import http.client
import json
import os
import re
import uuid
from urllib.parse import urlencode, urlsplit


HOST = "openlet.openatom.tech"
BASE = "/api/v1"
EVENT = "openlet"
MAX_REPLY = 32 * 1024 * 1024


class RemoteError(RuntimeError):
    def __init__(self, message, code=None):
        self.code = code
        super().__init__(message)

    @property
    def temporary(self):
        return self.code in (0, 408, 429, 500, 502, 503, 504)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def object_fields(pairs):
    data = {}
    for k, v in pairs:
        require(k not in data, "Duplicate JSON field")
        data[k] = v
    return data


def decode(raw):
    return json.loads(raw, object_pairs_hook=object_fields)


def identifier(value, prefix=""):
    require(isinstance(value, str) and value.startswith(prefix) and len(value) > len(prefix)
            and re.fullmatch(r"[A-Za-z0-9_-]{1,200}", value), "Invalid identifier")
    return value


def safe_header(value):
    return isinstance(value, str) and value.isascii() and value.isprintable()


def exchange(host, target, method, headers, body=None):
    """Never follow a redirect, print server bodies, signed URLs or request headers."""
    conn = http.client.HTTPSConnection(host, timeout=300 if method != "GET" else 45)
    try:
        conn.request(method, target, body=body, headers=headers)
        response = conn.getresponse()
        code = response.status
        if not 200 <= code < 300:
            detail = {401: "check local login", 403: "access denied", 404: "not found",
                      409: "conflict, check current submissions", 429: "rate limited"}.get(code)
            raise RemoteError(f"HTTP {code}: {detail or 'request not confirmed'}", code)
        raw = response.read(MAX_REPLY + 1)
        if len(raw) > MAX_REPLY:
            raise RemoteError("Reply exceeded the size limit")
        return raw
    except (OSError, http.client.HTTPException, UnicodeError, ValueError):
        raise RemoteError("Transport error. Check connectivity and the saved state.", 0) from None
    finally:
        conn.close()


def multipart(fields):
    boundary = uuid.uuid4().hex
    chunks = []
    for name, value in fields.items():
        require(re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", name), "Bad form field")
        chunks.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'
                      f'{value}\r\n')
    chunks.append(f"--{boundary}--\r\n")
    return f"multipart/form-data; boundary={boundary}", "".join(chunks).encode("utf-8")


class Client:
    def __init__(self, env=None):
        self.env = os.environ if env is None else env
        self.visitor = str(uuid.uuid4())

    def request(self, path, *, method="GET", body=None, content_type=None,
                authenticated=True, raw=False):
        require(path.startswith("/") and not path.startswith("//"), "Invalid API path")
        headers = {"User-Agent": "embodied-policy-training/1", "Accept": "application/json",
                   "X-OpenLET-Visitor-ID": self.visitor, "Origin": f"https://{HOST}",
                   "Referer": f"https://{HOST}/evaluation?event={EVENT}"}
        if authenticated:
            bearer, cookie = self.env.get("OPENLET_TOKEN"), self.env.get("OPENLET_COOKIE")
            require(bool(bearer) != bool(cookie),
                    "Set exactly one local session variable: OPENLET_TOKEN or OPENLET_COOKIE")
            require(safe_header(bearer or cookie), "Invalid session header")
            if bearer:
                headers["Authorization"] = "Bearer " + bearer
            else:
                headers["Cookie"] = cookie
        if content_type:
            headers["Content-Type"] = content_type
        result = exchange(HOST, BASE + path, method, headers, body)
        if raw:
            return result
        try:
            return decode(result)
        except (ValueError, TypeError):
            raise RemoteError("Expected a JSON response. Check login or platform changes.") from None

    def post(self, path, data):
        return self.request(path, method="POST", body=json.dumps(data).encode(),
                            content_type="application/json")

    def tasks(self):
        return self.request(f"/evaluation/tasks?event={EVENT}", authenticated=False)

    def teams(self):
        return self.request(f"/account/evaluation-registrations?event={EVENT}")

    def overview(self):
        return self.request("/account/overview")

    def status(self, sid):
        identifier(sid, "EVAL-")
        result = self.request("/evaluation/submissions/status?" + urlencode({"id": sid}))
        require(isinstance(result, dict) and result.get("id") == sid,
                "Status response does not match the requested evaluation")
        return result

    def report(self, sid, run_id):
        path = f"/evaluation/submissions/{identifier(sid, 'EVAL-')}/round-report?"
        return self.request(path + urlencode({"runId": run_id, "download": "1"}), raw=True)

    def log(self, sid, log_id):
        path = f"/evaluation/submissions/{identifier(sid, 'EVAL-')}/logs?"
        return self.request(path + urlencode({"logId": log_id}))

    def register(self, fields):
        content_type, body = multipart(fields)
        return self.request("/evaluation/submissions", method="POST", body=body, content_type=content_type)

    def part(self, upload_id, index, chunk, transport):
        path = f"/evaluation/uploads/{identifier(upload_id)}"
        if transport == "local":
            self.request(f"{path}/parts/{index}", method="PUT", body=chunk,
                         content_type="application/octet-stream", raw=True)
            return
        require(transport == "oss", "Unsupported upload transport")
        signed = self.post(f"{path}/sign/{index}", {})
        url = urlsplit(signed["url"])
        host = url.hostname or ""
        require(url.scheme == "https" and url.port in (None, 443) and not url.username
                and not url.password and not url.fragment and url.path.startswith("/")
                and re.fullmatch(r"[a-z0-9.-]+", host)
                and host.endswith((".aliyuncs.com", ".aliyuncs.com.cn", ".openatom.tech")),
                "Unrecognized signed storage destination. Verify it with the platform.")
        # Use a fresh connection and only the headers from the storage signature.
        headers = {}
        for name, value in (signed.get("headers") or {}).items():
            key = name.lower()
            if key == "content-length":
                continue
            require(key in {"content-type", "content-md5", "content-disposition", "cache-control"}
                    or key.startswith("x-oss-"), "Unexpected storage header")
            require(re.fullmatch(r"[a-z0-9-]+", key) and safe_header(value), "Bad storage header")
            headers[name] = value
        target = url.path + ("?" + url.query if url.query else "")
        exchange(host, target, "PUT", headers, chunk)
