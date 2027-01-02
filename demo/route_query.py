"""公开查询预习的外部调用边界。后端2 负责。

安全边界：
- 只发送用户明确确认的公开查询词 ``query``，不发送坐标、轨迹、照片、文件内容；
- 只在显式配置 ``STRATAWARD_QUERY_ENDPOINT`` 后才会出网，默认离线；
- 响应只接受 http/https 来源，限量 64 KiB、最多 20 条；超时/异常由调用方降级到缓存。
"""
from __future__ import annotations

import json
import urllib.request
from urllib.parse import urlparse

MAX_SOURCES = 20
MAX_RESPONSE_BYTES = 64 * 1024
MAX_URL_LENGTH = 2048
DEFAULT_TIMEOUT = 5.0


def is_http_url(url) -> bool:
    """只接受带主机名的 http/https URL；拒绝 javascript:、https:foo 之类。"""
    if not isinstance(url, str) or not url or len(url) > MAX_URL_LENGTH:
        return False
    if any(ch.isspace() or ord(ch) < 0x20 for ch in url):
        return False
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    return parsed.scheme.lower() in ("http", "https") and bool(parsed.netloc)


def normalize_sources(payload) -> list[dict]:
    """校验并裁剪查询源响应；只保留 {title, url, fetched_at, scope}。"""
    if not isinstance(payload, dict):
        raise ValueError("查询源响应格式不正确")
    raw = payload.get("sources")
    if not isinstance(raw, list):
        raise ValueError("查询源响应缺少 sources 列表")
    cleaned = []
    for item in raw[:MAX_SOURCES]:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()[:200]
        url = str(item.get("url") or "").strip()
        scope = str(item.get("scope") or "").strip()[:200]
        fetched_at = str(item.get("fetched_at") or "").strip()[:64]
        if not title or not is_http_url(url):
            continue
        cleaned.append({"title": title, "url": url, "fetched_at": fetched_at, "scope": scope})
    return cleaned


def fetch_public_sources(query: str, endpoint: str, timeout: float = DEFAULT_TIMEOUT) -> list[dict]:
    """向已配置的公开查询端点 POST {"query": ...}。失败抛异常，由调用方降级。"""
    body = json.dumps({"query": query}, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        endpoint,
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ValueError("查询源响应过大")
    return normalize_sources(json.loads(raw.decode("utf-8")))
