"""路线预习清单与公开查询预习（离线默认 / 可配置在线 / 缓存降级）测试。"""
from __future__ import annotations

import json

import pytest

from demo import db, route_query
from tests.helpers import gx_track, kml, point, upload_route, upload_sample


def _checklist(client, route_id):
    response = client.get(f"/api/routes/{route_id}/preview")
    assert response.status_code == 200
    return response.json()


# ---- 预习清单（本地） ------------------------------------------------------

def test_preview_checklist_flags_missing_times_and_structure(client):
    route = upload_sample(client)
    body = _checklist(client, route["id"])
    assert body["route_id"] == route["id"]
    assert body["generated_at"].endswith("+00:00")
    checklist = body["checklist"]
    assert all(set(entry) == {"item", "source"} for entry in checklist)
    items = [entry["item"] for entry in checklist]
    assert any("路线文件：sample.kml" in item for item in items)
    assert any("上传声明 wgs84" in item for item in items)
    assert any("轨迹 1 条，共 3 个轨迹点" in item for item in items)
    assert any("站点 2 个" in item for item in items)
    assert any("无时间字段的站点 2 个" in item for item in items)
    assert any("无时间字段的轨迹 1 条" in item for item in items)
    assert any("不构成安全结论" in item for item in items)


def test_preview_no_missing_time_items_when_all_have_times(client):
    inner = (
        point(110.12, 34.25, name="S1",
              extra="<TimeStamp><when>2026-12-28T08:00:00+08:00</when></TimeStamp>")
        + gx_track(["2026-12-28T08:00:00+08:00", "2026-12-28T08:01:00+08:00"],
                   ["110.12 34.25", "110.13 34.26"], name="T1")
    )
    route = upload_route(client, kml(inner), "timed.kml").json()["route"]
    items = [entry["item"] for entry in _checklist(client, route["id"])["checklist"]]
    assert not any("无时间字段" in item for item in items)
    assert not any("时间字段无法解析" in item for item in items)


def test_preview_flags_invalid_coordinates_and_short_tracks(client):
    inner = (
        "".join(point(110.1 + i * 0.001, 34.2, name=f"S{i}") for i in range(4))
        + '<Placemark><name>L1</name><LineString><coordinates>110.1,34.2 200,34.3</coordinates></LineString></Placemark>'
    )
    route = upload_route(client, kml(inner), "mixed.kml").json()["route"]
    items = [entry["item"] for entry in _checklist(client, route["id"])["checklist"]]
    assert any("1 个坐标无效" in item for item in items)
    assert any("不足 2 个点" in item for item in items)


def test_preview_without_stations_flags_missing_station(client):
    xml = kml("<Placemark><name>L</name><LineString><coordinates>110.1,34.2 110.11,34.21</coordinates></LineString></Placemark>")
    route = upload_route(client, xml, "track-only.kml").json()["route"]
    items = [entry["item"] for entry in _checklist(client, route["id"])["checklist"]]
    assert any("没有站点" in item for item in items)


def test_preview_unknown_route_returns_404(client):
    assert client.get("/api/routes/missing/preview").status_code == 404


# ---- /api/routes/query 离线默认 -------------------------------------------

def test_query_offline_by_default(client, monkeypatch):
    monkeypatch.delenv("STRATAWARD_QUERY_ENDPOINT", raising=False)
    route = upload_sample(client)
    response = client.post("/api/routes/query", json={"route_id": route["id"], "query": "落石 通行"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "offline"
    assert body["sources"] == []
    assert body["cached_at"] is None
    assert "离线" in body["message"]


def test_query_validation_errors(client, monkeypatch):
    monkeypatch.delenv("STRATAWARD_QUERY_ENDPOINT", raising=False)
    route = upload_sample(client)
    assert client.post("/api/routes/query", json={"route_id": route["id"], "query": "   "}).status_code == 400
    assert client.post("/api/routes/query", json={"route_id": route["id"], "query": "x" * 121}).status_code == 422
    assert client.post("/api/routes/query", json={"route_id": route["id"]}).status_code == 422
    assert client.post("/api/routes/query", json={"route_id": "missing", "query": "落石"}).status_code == 404


def test_query_non_http_endpoint_is_treated_as_not_configured(client, monkeypatch):
    monkeypatch.setenv("STRATAWARD_QUERY_ENDPOINT", "ftp://example.invalid/q")
    route = upload_sample(client)
    body = client.post("/api/routes/query", json={"route_id": route["id"], "query": "落石"}).json()
    assert body["status"] == "offline" and "未配置" in body["message"]


def test_query_endpoint_requires_host_and_accepts_uppercase_scheme(client, monkeypatch):
    route = upload_sample(client)
    monkeypatch.setenv("STRATAWARD_QUERY_ENDPOINT", "https://")
    body = client.post("/api/routes/query", json={"route_id": route["id"], "query": "落石"}).json()
    assert body["status"] == "offline" and "未配置" in body["message"]

    monkeypatch.setenv("STRATAWARD_QUERY_ENDPOINT", "HTTPS://example.invalid/query")
    called = {}

    def fake_fetch(query, endpoint):
        called["endpoint"] = endpoint
        return [{"title": "在线结果", "url": "https://example.org/a", "fetched_at": "2026-12-31", "scope": "范围"}]

    monkeypatch.setattr("demo.routers.routes.route_query.fetch_public_sources", fake_fetch)
    body = client.post("/api/routes/query", json={"route_id": route["id"], "query": "落石"}).json()
    assert body["status"] == "online" and called["endpoint"].startswith("HTTPS://")


# ---- 在线（mock）与缓存降级 -------------------------------------------------

def test_query_online_success_caches_result(client, monkeypatch):
    monkeypatch.setenv("STRATAWARD_QUERY_ENDPOINT", "https://example.invalid/query")
    calls = []

    def fake_fetch(query, endpoint, timeout=route_query.DEFAULT_TIMEOUT):
        calls.append({"query": query, "endpoint": endpoint})
        return [{
            "title": "某公园公告", "url": "https://example.org/notice/1",
            "fetched_at": "2026-12-30T00:00:00+00:00", "scope": "示例范围",
        }]

    monkeypatch.setattr(route_query, "fetch_public_sources", fake_fetch)
    route = upload_sample(client)
    response = client.post("/api/routes/query", json={"route_id": route["id"], "query": " 落石 通行 "})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "online"
    assert body["sources"][0]["title"] == "某公园公告"
    assert body["cached_at"].endswith("+00:00")
    # 只发送查询词和端点，不携带坐标/路线内容
    assert calls == [{"query": "落石 通行", "endpoint": "https://example.invalid/query"}]

    with db.database() as conn:
        rows = conn.execute("SELECT route_id, query, sources_json, fetched_at FROM route_queries").fetchall()
    assert len(rows) == 1
    assert rows[0]["route_id"] == route["id"] and rows[0]["query"] == "落石 通行"
    assert json.loads(rows[0]["sources_json"])[0]["title"] == "某公园公告"
    assert rows[0]["fetched_at"] == body["cached_at"]


def test_query_online_refresh_replaces_cache_row(client, monkeypatch):
    monkeypatch.setenv("STRATAWARD_QUERY_ENDPOINT", "https://example.invalid/query")
    monkeypatch.setattr(
        route_query, "fetch_public_sources",
        lambda query, endpoint, timeout=route_query.DEFAULT_TIMEOUT: [
            {"title": "公告", "url": "https://example.org/a", "fetched_at": "", "scope": ""}
        ],
    )
    route = upload_sample(client)
    for _ in range(2):
        assert client.post("/api/routes/query", json={"route_id": route["id"], "query": "落石"}).json()["status"] == "online"
    with db.database() as conn:
        count = conn.execute("SELECT COUNT(*) FROM route_queries").fetchone()[0]
    assert count == 1


def test_query_failure_falls_back_to_cache(client, monkeypatch):
    monkeypatch.setenv("STRATAWARD_QUERY_ENDPOINT", "https://example.invalid/query")
    monkeypatch.setattr(
        route_query, "fetch_public_sources",
        lambda query, endpoint, timeout=route_query.DEFAULT_TIMEOUT: [
            {"title": "缓存公告", "url": "https://example.org/a",
             "fetched_at": "2026-12-30T00:00:00+00:00", "scope": "示例"}
        ],
    )
    route = upload_sample(client)
    first = client.post("/api/routes/query", json={"route_id": route["id"], "query": "落石"}).json()
    cached_at = first["cached_at"]

    def down(*args, **kwargs):
        raise TimeoutError("upstream down")

    monkeypatch.setattr(route_query, "fetch_public_sources", down)
    second = client.post("/api/routes/query", json={"route_id": route["id"], "query": "落石"}).json()
    assert second["status"] == "offline"
    assert second["sources"] == first["sources"]
    assert second["cached_at"] == cached_at
    assert "缓存" in second["message"] and "不代表当前通行状态" in second["message"]


def test_query_failure_without_cache_returns_empty_offline(client, monkeypatch):
    monkeypatch.setenv("STRATAWARD_QUERY_ENDPOINT", "https://example.invalid/query")

    def down(*args, **kwargs):
        raise TimeoutError("upstream down")

    monkeypatch.setattr(route_query, "fetch_public_sources", down)
    route = upload_sample(client)
    body = client.post("/api/routes/query", json={"route_id": route["id"], "query": "没缓存过"}).json()
    assert body["status"] == "offline"
    assert body["sources"] == [] and body["cached_at"] is None
    assert "不可达" in body["message"]


def test_query_cache_is_scoped_by_route_and_query(client, monkeypatch):
    monkeypatch.setenv("STRATAWARD_QUERY_ENDPOINT", "https://example.invalid/query")
    monkeypatch.setattr(
        route_query, "fetch_public_sources",
        lambda query, endpoint, timeout=route_query.DEFAULT_TIMEOUT: [
            {"title": f"结果:{query}", "url": "https://example.org/a", "fetched_at": "", "scope": ""}
        ],
    )
    route_a = upload_sample(client, "a.kml")
    route_b = upload_sample(client, "b.kml")
    client.post("/api/routes/query", json={"route_id": route_a["id"], "query": "A 词"})

    def down(*args, **kwargs):
        raise TimeoutError("down")

    monkeypatch.setattr(route_query, "fetch_public_sources", down)
    other_route = client.post("/api/routes/query", json={"route_id": route_b["id"], "query": "A 词"}).json()
    other_query = client.post("/api/routes/query", json={"route_id": route_a["id"], "query": "B 词"}).json()
    assert other_route["cached_at"] is None and other_route["sources"] == []
    assert other_query["cached_at"] is None and other_query["sources"] == []
    same = client.post("/api/routes/query", json={"route_id": route_a["id"], "query": "A 词"}).json()
    assert same["cached_at"] is not None and same["sources"][0]["title"] == "结果:A 词"


# ---- route_query 模块本身 --------------------------------------------------

def test_normalize_sources_filters_invalid_entries():
    payload = {"sources": [
        {"title": "好来源", "url": "https://example.org/a", "fetched_at": "2026-12-30", "scope": "演示"},
        {"title": "脚本链接", "url": "javascript:alert(1)"},
        {"title": "缺少主机", "url": "https:///path"},
        {"title": "无主机协议", "url": "https:foo"},
        {"title": "含空白", "url": "https://example.org/a b"},
        {"title": "过长", "url": "https://example.org/" + "x" * 3000},
        {"title": "", "url": "https://example.org/b"},
        {"url": "https://example.org/c"},
        "not-a-dict",
    ]}
    result = route_query.normalize_sources(payload)
    assert result == [{
        "title": "好来源", "url": "https://example.org/a",
        "fetched_at": "2026-12-30", "scope": "演示",
    }]


def test_normalize_sources_caps_count_and_lengths():
    many = [{"title": "T" * 300, "url": f"https://example.org/{i}", "scope": "S" * 300} for i in range(50)]
    result = route_query.normalize_sources({"sources": many})
    assert len(result) == route_query.MAX_SOURCES
    assert len(result[0]["title"]) == 200
    assert len(result[0]["scope"]) == 200


@pytest.mark.parametrize("payload", [None, [], {"sources": "x"}, {}])
def test_normalize_sources_rejects_bad_payload(payload):
    with pytest.raises(ValueError):
        route_query.normalize_sources(payload)


class _FakeResponse:
    def __init__(self, payload: bytes):
        self.payload = payload

    def read(self, _limit=-1):
        return self.payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_fetch_public_sources_sends_only_query(monkeypatch):
    captured = {}

    def fake_urlopen(request, timeout=None):
        captured["url"] = request.full_url
        captured["data"] = request.data
        captured["timeout"] = timeout
        captured["headers"] = dict(request.headers)
        return _FakeResponse(json.dumps({"sources": [
            {"title": "公告", "url": "https://example.org/a", "fetched_at": "t", "scope": "s"}
        ]}).encode("utf-8"))

    monkeypatch.setattr(route_query.urllib.request, "urlopen", fake_urlopen)
    sources = route_query.fetch_public_sources("落石 通行", "https://example.invalid/q", timeout=2.0)
    assert sources[0]["title"] == "公告"
    assert captured["url"] == "https://example.invalid/q"
    assert json.loads(captured["data"].decode("utf-8")) == {"query": "落石 通行"}
    assert captured["timeout"] == 2.0
    assert captured["headers"]["Content-type"] == "application/json"


def test_fetch_public_sources_rejects_oversized_response(monkeypatch):
    monkeypatch.setattr(
        route_query.urllib.request, "urlopen",
        lambda request, timeout=None: _FakeResponse(b"x" * (route_query.MAX_RESPONSE_BYTES + 1)),
    )
    with pytest.raises(ValueError):
        route_query.fetch_public_sources("落石", "https://example.invalid/q")


def test_fetch_public_sources_rejects_invalid_json(monkeypatch):
    monkeypatch.setattr(
        route_query.urllib.request, "urlopen",
        lambda request, timeout=None: _FakeResponse(b"not json"),
    )
    with pytest.raises(ValueError):
        route_query.fetch_public_sources("落石", "https://example.invalid/q")
