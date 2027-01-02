"""路线导入/读取/归档/坐标转换与地图数据 API 测试。"""
from __future__ import annotations

import hashlib
import io
import zipfile

import pytest

from demo import db, storage
from demo.coords import gcj02_to_bd09, wgs84_to_gcj02
from tests.helpers import gx_track, kml, line, point, upload_route, upload_sample

MB = 1024 * 1024


def _zip(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


# ---- 上传与读取 -----------------------------------------------------------

def test_upload_sample_returns_full_summary(client):
    response = upload_route(client, client.get("/samples/sample.kml").content, "sample.kml")
    assert response.status_code == 200
    body = response.json()
    assert body["label"] == "示例数据非真实实测"
    route = body["route"]
    assert route["name"] == "sample.kml" and route["kml_name"] == "sample.kml"
    assert route["track_point_count"] == 3
    assert route["invalid_coordinate_count"] == 0
    assert route["invalid_time_count"] == 0
    assert route["coord_sys"] == "wgs84"
    assert route["uploaded_at"].endswith("+00:00")
    assert len(route["tracks"]) == 1 and len(route["stations"]) == 2
    track = route["tracks"][0]
    assert set(track) == {
        "id", "name", "note", "point_count", "start_time", "end_time", "time_status",
    }
    assert "points" not in track  # 摘要不内联轨迹点
    station = route["stations"][0]
    assert set(station) == {
        "id", "name", "note", "lon", "lat", "alt", "time", "time_status", "sort_order",
    }
    assert [s["sort_order"] for s in route["stations"]] == [1, 2]


def test_get_route_detail_contains_points_and_stations(client):
    route = upload_sample(client)
    response = client.get(f"/api/routes/{route['id']}")
    assert response.status_code == 200
    body = response.json()
    assert body["route"]["id"] == route["id"]
    assert len(body["tracks"]) == 1
    track = body["tracks"][0]
    assert track["id"] == route["tracks"][0]["id"]
    assert track["points"][0] == {"lon": 110.12, "lat": 34.25, "alt": 100.0, "time": None}
    assert [p["lon"] for p in track["points"]] == [110.12, 110.1205, 110.121]
    assert len(body["stations"]) == 2
    assert body["stations"][0]["id"] == route["stations"][0]["id"]


def test_get_route_unknown_returns_404(client):
    response = client.get("/api/routes/not-exist")
    assert response.status_code == 404
    assert response.json()["detail"] == "路线不存在"


def test_state_includes_route_summary(client):
    route = upload_sample(client)
    response = client.get("/api/state")
    assert response.status_code == 200
    routes = response.json()["routes"]
    assert len(routes) == 1
    assert routes[0]["id"] == route["id"]
    assert routes[0]["invalid_time_count"] == 0
    assert routes[0]["coord_sys"] == "wgs84"
    assert "points" not in routes[0]["tracks"][0]
    assert len(routes[0]["stations"]) == 2


def test_map_data_route_and_station_feature_properties(client):
    route = upload_sample(client)
    response = client.get("/api/map-data")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    features = response.json()["features"]
    route_features = [f for f in features if f["properties"]["type"] == "route"]
    station_features = [f for f in features if f["properties"]["type"] == "station"]
    assert len(route_features) == 1 and len(station_features) == 2

    route_feature = route_features[0]
    assert route_feature["geometry"]["type"] == "LineString"
    assert route_feature["geometry"]["coordinates"][0] == [110.12, 34.25]  # [经度, 纬度]
    props = route_feature["properties"]
    assert props["track_id"] == route["tracks"][0]["id"]
    assert props["start_time"] is None and props["end_time"] is None
    assert props["point_count"] == 3

    station_props = station_features[0]["properties"]
    assert station_props["station_id"] == route["stations"][0]["id"]
    assert station_props["time"] is None
    assert station_props["altitude"] == 100.0
    assert station_features[0]["geometry"]["coordinates"] == [110.12, 34.25]


def test_map_data_skips_single_point_linestring(client):
    inner = (
        line("110.1,34.2", name="单点线")
        + point(110.1, 34.2, name="站点")
    )
    response = upload_route(client, kml(inner), "one.kml")
    assert response.status_code == 200
    features = client.get("/api/map-data").json()["features"]
    assert [f["properties"]["type"] for f in features] == ["station"]


# ---- 数量与大小上限 -------------------------------------------------------

def test_route_count_limit_10(client):
    for index in range(10):
        route = upload_sample(client, f"route-{index}.kml")
        assert route["name"] == f"route-{index}.kml"
    eleventh = client.post(
        "/api/routes",
        files={"file": ("route-10.kml", client.get("/samples/sample.kml").content, "application/octet-stream")},
    )
    assert eleventh.status_code == 409
    detail = eleventh.json()["detail"]
    assert "10" in detail and "重启" not in detail  # 不再误导「重启服务清空」


def test_upload_oversized_file_returns_413(client):
    big = b"a" * (8 * MB + 1)
    response = upload_route(client, big, "big.kml")
    assert response.status_code == 413


def test_upload_empty_file_returns_400(client):
    response = upload_route(client, b"", "empty.kml")
    assert response.status_code == 400


def test_upload_wrong_extension_returns_400(client):
    response = upload_route(client, "<kml/>", "notes.txt")
    assert response.status_code == 400


def test_rejected_upload_leaves_no_archive_or_route(client, data_dir):
    response = upload_route(client, "<kml><Document/></kml>", "bad.kml")
    assert response.status_code == 400
    assert not (data_dir / "routes").exists()
    assert client.get("/api/state").json()["routes"] == []


# ---- 原件归档 -------------------------------------------------------------

def test_archive_is_removed_when_database_insert_fails(client, monkeypatch):
    from demo import storage as storage_module

    def boom(conn, route):
        raise RuntimeError("simulated db failure")

    monkeypatch.setattr(storage_module, "insert_route", boom)
    with pytest.raises(RuntimeError):
        upload_route(client, client.get("/samples/sample.kml").content, "sample.kml")
    routes_dir = db.DB_PATH.parent / "routes"
    leftovers = list(routes_dir.rglob("original.*")) if routes_dir.exists() else []
    assert leftovers == []
    assert client.get("/api/state").json()["routes"] == []


def test_partial_archive_is_cleaned_when_atomic_replace_fails(client, monkeypatch):
    import demo.routers.routes as routes_module

    def boom(src, dst):
        raise OSError("simulated disk failure")

    monkeypatch.setattr(routes_module.os, "replace", boom)
    with pytest.raises(OSError):
        upload_route(client, client.get("/samples/sample.kml").content, "sample.kml")
    routes_dir = db.DB_PATH.parent / "routes"
    leftovers = [p for p in routes_dir.rglob("*") if p.is_file()] if routes_dir.exists() else []
    assert leftovers == []
    route_dirs = [p for p in routes_dir.iterdir() if p.is_dir()] if routes_dir.exists() else []
    assert route_dirs == []
    assert client.get("/api/state").json()["routes"] == []


def test_kml_original_is_archived_with_sha256(client):
    content = client.get("/samples/sample.kml").content
    route = upload_sample(client, "sample.kml")
    with db.database() as conn:
        row = conn.execute(
            "SELECT original_path, original_sha256, uploaded_at FROM routes WHERE id = ?",
            (route["id"],),
        ).fetchone()
    assert row["original_path"] == f"routes/{route['id']}/original.kml"
    archived = db.DB_PATH.parent / row["original_path"]
    assert archived.read_bytes() == content
    assert row["original_sha256"] == hashlib.sha256(content).hexdigest()
    assert sorted(p.name for p in archived.parent.iterdir()) == ["original.kml"]


def test_kmz_archive_keeps_original_kmz_without_extracting_doc_kml(client):
    inner = point(110.12, 34.25, 100, name="S1")
    payload = _zip({"doc.kml": kml(inner).encode("utf-8"), "files/icon.png": b"\x89PNG"})
    response = upload_route(client, payload, "field.kmz")
    assert response.status_code == 200
    route = response.json()["route"]
    assert route["kml_name"] == "doc.kml"
    assert len(route["stations"]) == 1
    with db.database() as conn:
        row = conn.execute(
            "SELECT original_path, original_sha256 FROM routes WHERE id = ?", (route["id"],)
        ).fetchone()
    assert row["original_path"] == f"routes/{route['id']}/original.kmz"
    folder = db.DB_PATH.parent / "routes" / route["id"]
    assert sorted(p.name for p in folder.iterdir()) == ["original.kmz"]
    assert (folder / "original.kmz").read_bytes() == payload
    assert row["original_sha256"] == hashlib.sha256(payload).hexdigest()


# ---- 坐标系声明 -----------------------------------------------------------

def test_upload_declared_gcj02_is_converted_to_wgs84(client):
    w_lon, w_lat = 116.3912, 39.9067
    g_lon, g_lat = wgs84_to_gcj02(w_lon, w_lat)
    xml = kml(point(f"{g_lon:.7f}", f"{g_lat:.7f}", 50, name="S1"))
    response = upload_route(client, xml, "gcj.kml", coord_sys="gcj02")
    assert response.status_code == 200
    route = response.json()["route"]
    assert route["coord_sys"] == "gcj02"
    station = route["stations"][0]
    assert abs(station["lon"] - w_lon) < 1e-6
    assert abs(station["lat"] - w_lat) < 1e-6
    assert station["alt"] == 50.0


def test_upload_declared_bd09_is_converted_to_wgs84(client):
    w_lon, w_lat = 116.3912, 39.9067
    g_lon, g_lat = wgs84_to_gcj02(w_lon, w_lat)
    b_lon, b_lat = gcj02_to_bd09(g_lon, g_lat)
    xml = kml(line(f"{b_lon:.7f},{b_lat:.7f},{10} {b_lon + 0.001:.7f},{b_lat + 0.001:.7f},{11}", name="L"))
    response = upload_route(client, xml, "bd.kml", coord_sys="bd09")
    assert response.status_code == 200
    route = response.json()["route"]
    points = client.get(f"/api/routes/{route['id']}").json()["tracks"][0]["points"]
    assert abs(points[0]["lon"] - w_lon) < 1e-5
    assert abs(points[0]["lat"] - w_lat) < 1e-5


def test_upload_invalid_coord_sys_returns_400(client):
    xml = kml(point(110.1, 34.2, name="S"))
    response = upload_route(client, xml, "x.kml", coord_sys="mars")
    assert response.status_code == 400
    assert "不支持" in response.json()["detail"]


def test_upload_unknown_epsg_returns_400(client):
    pytest.importorskip("pyproj")
    xml = kml(point(500000, 3000000, name="S"))
    response = upload_route(client, xml, "x.kml", coord_sys="EPSG:999999")
    assert response.status_code == 400
    assert "无法识别" in response.json()["detail"]


def test_upload_epsg_projected_coordinates(client):
    pytest.importorskip("pyproj")
    from pyproj import Transformer

    forward = Transformer.from_crs("EPSG:4326", "EPSG:32650", always_xy=True)
    x, y = forward.transform(116.3912, 39.9067)
    xml = kml(point(f"{x:.3f}", f"{y:.3f}", name="S"))
    response = upload_route(client, xml, "utm.kml", coord_sys="EPSG:32650")
    assert response.status_code == 200
    route = response.json()["route"]
    assert route["coord_sys"] == "epsg:32650"
    station = route["stations"][0]
    assert abs(station["lon"] - 116.3912) < 1e-4
    assert abs(station["lat"] - 39.9067) < 1e-4


def test_upload_reports_invalid_time_count(client):
    xml = kml(gx_track(["bad-time"], ["110.12 34.25"], name="T1"))
    response = upload_route(client, xml, "t.kml")
    assert response.status_code == 200
    route = response.json()["route"]
    assert route["invalid_time_count"] == 1
    assert route["tracks"][0]["time_status"] == "时间字段无法解析，待补录"
    preview = client.get(f"/api/routes/{route['id']}/preview").json()["checklist"]
    assert any("1 个时间字段无法解析" in entry["item"] for entry in preview)


# ---- 持久化 ---------------------------------------------------------------

def test_route_survives_storage_reinitialization(client):
    route = upload_sample(client)
    # 模拟服务重启：重新建表、跑迁移、读索引，不清库
    storage.initialize_storage()
    state = client.get("/api/state").json()
    assert [r["id"] for r in state["routes"]] == [route["id"]]
    detail = client.get(f"/api/routes/{route['id']}").json()
    assert detail["tracks"][0]["point_count"] == 3
    assert (db.DB_PATH.parent / "routes" / route["id"] / "original.kml").exists()


# ---- 归档下载 / 路线删除 --------------------------------------------------

def test_download_archive_kml_returns_original_bytes_and_sha256(client):
    content = client.get("/samples/sample.kml").content
    route = upload_sample(client, "sample.kml")
    response = client.get(f"/api/routes/{route['id']}/archive")
    assert response.status_code == 200
    assert response.content == content
    assert response.headers["content-type"].startswith("application/vnd.google-earth.kml+xml")
    assert "original.kml" in response.headers["content-disposition"]
    assert response.headers["x-content-sha256"] == hashlib.sha256(content).hexdigest()


def test_download_archive_kmz_returns_original_container(client):
    payload = _zip({
        "doc.kml": kml(point(110.12, 34.25, name="S1")).encode("utf-8"),
        "files/icon.png": b"\x89PNG",
    })
    route = upload_route(client, payload, "field.kmz").json()["route"]
    response = client.get(f"/api/routes/{route['id']}/archive")
    assert response.status_code == 200
    assert response.content == payload
    assert response.headers["content-type"].startswith("application/vnd.google-earth.kmz")
    assert "original.kmz" in response.headers["content-disposition"]
    assert response.headers["x-content-sha256"] == hashlib.sha256(payload).hexdigest()


def test_download_archive_missing_file_returns_404(client):
    route = upload_sample(client)
    (db.DB_PATH.parent / "routes" / route["id"] / "original.kml").unlink()
    assert client.get(f"/api/routes/{route['id']}/archive").status_code == 404


def test_download_archive_legacy_route_without_archive_returns_404(client):
    route = upload_sample(client)
    with db.database(write=True) as conn:
        conn.execute(
            "UPDATE routes SET original_path = NULL, original_sha256 = NULL WHERE id = ?",
            (route["id"],),
        )
    response = client.get(f"/api/routes/{route['id']}/archive")
    assert response.status_code == 404 and "没有归档原件" in response.json()["detail"]


def test_download_archive_rejects_path_outside_routes_dir(client):
    route = upload_sample(client)
    outside = db.DB_PATH.parent / "secret.kml"
    outside.write_bytes(b"<kml/>")
    with db.database(write=True) as conn:
        conn.execute(
            "UPDATE routes SET original_path = 'secret.kml' WHERE id = ?", (route["id"],)
        )
    response = client.get(f"/api/routes/{route['id']}/archive")
    assert response.status_code == 404
    assert b"<kml/>" not in response.content


def test_delete_route_cascades_db_archive_and_map(client, data_dir):
    route = upload_sample(client)
    route_id = route["id"]
    with db.database(write=True) as conn:
        conn.execute(
            "INSERT INTO route_queries (id, route_id, query, sources_json, fetched_at) "
            "VALUES ('q1', ?, '落石', '[]', '2026-12-31T00:00:00+00:00')",
            (route_id,),
        )
    assert client.get(f"/api/routes/{route_id}/preview").status_code == 200

    response = client.delete(f"/api/routes/{route_id}")
    assert response.status_code == 200
    assert response.json()["deleted_route_id"] == route_id
    assert client.get(f"/api/routes/{route_id}").status_code == 404
    assert client.get(f"/api/routes/{route_id}/preview").status_code == 404
    assert client.get(f"/api/routes/{route_id}/archive").status_code == 404
    assert client.get("/api/state").json()["routes"] == []
    map_types = [f["properties"]["type"] for f in client.get("/api/map-data").json()["features"]]
    assert "route" not in map_types and "station" not in map_types
    assert not (data_dir / "routes" / route_id).exists()
    with db.database() as conn:
        for table, column in (
            ("tracks", "route_id"), ("stations", "route_id"),
            ("route_queries", "route_id"), ("routes", "id"),
        ):
            assert conn.execute(
                f"SELECT COUNT(*) FROM {table} WHERE {column} = ?", (route_id,)
            ).fetchone()[0] == 0


def test_delete_route_does_not_touch_other_routes(client):
    first = upload_sample(client, "first.kml")
    second = upload_sample(client, "second.kml")
    assert client.delete(f"/api/routes/{first['id']}").status_code == 200
    remaining = client.get("/api/state").json()["routes"]
    assert [r["id"] for r in remaining] == [second["id"]]
    assert client.get(f"/api/routes/{second['id']}").status_code == 200
    assert (db.DB_PATH.parent / "routes" / second["id"] / "original.kml").exists()


def test_delete_route_frees_slot_at_route_limit(client):
    for index in range(10):
        assert upload_route(client, client.get("/samples/sample.kml").content,
                            f"r{index}.kml").status_code == 200
    assert upload_route(client, client.get("/samples/sample.kml").content,
                        "overflow.kml").status_code == 409
    route_id = client.get("/api/state").json()["routes"][0]["id"]
    assert client.delete(f"/api/routes/{route_id}").status_code == 200
    assert upload_route(client, client.get("/samples/sample.kml").content,
                        "new.kml").status_code == 200


def test_delete_unknown_route_returns_404(client):
    assert client.delete("/api/routes/missing").status_code == 404
