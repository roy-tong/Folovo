from __future__ import annotations

import gzip
import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

DEFAULT_UA = "topicovo/0.2 (personal research)"


@dataclass
class Response:
    status: int
    headers: Dict[str, str] = field(default_factory=dict)
    body: bytes = b""
    url: str = ""
    stale: bool = False
    error: Optional[str] = None

    def text(self) -> str:
        charset = "utf-8"
        content_type = self.headers.get("content-type", "")
        if "charset=" in content_type:
            charset = content_type.split("charset=", 1)[1].split(";", 1)[0].strip()
        try:
            return self.body.decode(charset, errors="replace")
        except LookupError:
            return self.body.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self.text())


def _header_dict(headers: Any) -> Dict[str, str]:
    return {str(k).lower(): str(v) for k, v in (headers.items() if headers else [])}


def _decode(resp: Response) -> Response:
    encoding = resp.headers.get("content-encoding", "").lower()
    if "gzip" in encoding and resp.body:
        try:
            resp.body = gzip.decompress(resp.body)
        except OSError:
            pass
        resp.headers.pop("content-encoding", None)
    return resp


def fetch(
    url: str,
    headers: Optional[Dict[str, str]] = None,
    timeout: int = 20,
    retries: int = 2,
) -> Response:
    request_headers = {
        "User-Agent": DEFAULT_UA,
        "Accept": "*/*",
        "Accept-Encoding": "gzip",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.7",
    }
    if headers:
        request_headers.update(headers)

    last_error: Optional[str] = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers=request_headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as raw:
                resp = Response(
                    status=getattr(raw, "status", 200),
                    headers=_header_dict(raw.headers),
                    body=raw.read(),
                    url=raw.geturl(),
                )
                return _decode(resp)
        except urllib.error.HTTPError as exc:
            body = b""
            try:
                body = exc.read()
            except Exception:
                pass
            resp = Response(
                status=exc.code,
                headers=_header_dict(exc.headers),
                body=body,
                url=url,
                error=f"HTTP {exc.code}",
            )
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries:
                retry_after = resp.headers.get("retry-after", "")
                try:
                    delay = min(10.0, float(retry_after))
                except ValueError:
                    delay = 1.5 * (attempt + 1)
                time.sleep(delay)
                last_error = resp.error
                continue
            return _decode(resp)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_error = str(exc)
            if attempt < retries:
                time.sleep(1.0 * (attempt + 1))
                continue
    return Response(status=0, url=url, error=last_error or "network error")
