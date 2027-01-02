"""路线编辑：补录站点、修改、删除、排序、轨迹备注与地图联动。"""
from __future__ import annotations

from tests.helpers import kml, point, upload_route, upload_sample


def _station_payload(**overrides):
    payload = {"name": "补录 S-03", "note": "人工补录", "lon": 110.13, "lat": 34.26}
    payload.update(overrides)
    return payload


# ---- 补录站点 -------------------------------------------------------------

def test_add_station_appends_and_returns_saved_object(client):
    route = upload_sample(client)
    response = client.post(f"/api/routes/{route['id']}/stations", json=_station_payload(alt=120.5))
    assert response.status_code == 201
    station = response.json()["station"]
    assert station["id"] and station["name"] == "补录 S-03"
    assert station["alt"] == 120.5
    assert station["time"] is None
    assert station["time_status"] == "无时间字段，待补录"
    assert station["sort_order"] == 3

    detail = client.get(f"/api/routes/{route['id']}").json()
    assert [s["name"] for s in detail["stations"]][-1] == "补录 S-03"

    features = client.get("/api/map-data").json()["features"]
    added = [f for f in features if f["properties"].get("station_id") == station["id"]]
    assert len(added) == 1
    assert added[0]["geometry"]["coordinates"] == [110.13, 34.26]
    assert added[0]["properties"]["name"] == "补录 S-03"


def test_add_station_with_iso_time_and_status(client):
    route = upload_sample(client)
    response = client.post(
        f"/api/routes/{route['id']}/stations",
        json=_station_payload(time="2026-12-28T08:00:00+08:00"),
    )
    assert response.status_code == 201
    station = response.json()["station"]
    assert station["time"] == "2026-12-28T08:00:00+08:00"
    assert station["time_status"] == "已提取时间"


def test_add_station_z_time_normalized(client):
    route = upload_sample(client)
    response = client.post(
        f"/api/routes/{route['id']}/stations",
        json=_station_payload(time="2026-12-28T00:00:00Z"),
    )
    assert response.json()["station"]["time"] == "2026-12-28T00:00:00+00:00"


def test_add_station_blank_time_treated_as_missing(client):
    route = upload_sample(client)
    response = client.post(f"/api/routes/{route['id']}/stations", json=_station_payload(time="   "))
    assert response.status_code == 201
    station = response.json()["station"]
    assert station["time"] is None and station["time_status"] == "无时间字段，待补录"


def test_add_station_invalid_time_returns_400(client):
    route = upload_sample(client)
    url = f"/api/routes/{route['id']}/stations"
    for bad in ("2026/12/28 09:00", "2026-12-28", "2026-W52-1", "2026-12-28T08"):
        response = client.post(url, json=_station_payload(time=bad))
        assert response.status_code == 400, bad
        assert "ISO 8601" in response.json()["detail"]


def test_add_station_too_long_time_returns_422(client):
    route = upload_sample(client)
    response = client.post(
        f"/api/routes/{route['id']}/stations", json=_station_payload(time="x" * 65)
    )
    assert response.status_code == 422


def test_add_station_validation_errors(client):
    route = upload_sample(client)
    url = f"/api/routes/{route['id']}/stations"
    assert client.post(url, json=_station_payload(name="   ")).status_code == 400
    assert client.post(url, json=_station_payload(name="")).status_code == 422
    assert client.post(url, json=_station_payload(name="x" * 81)).status_code == 422
    assert client.post(url, json=_station_payload(note="x" * 501)).status_code == 422
    assert client.post(url, json=_station_payload(lat=90.1)).status_code == 422
    assert client.post(url, json=_station_payload(lon=-180.1)).status_code == 422
    missing = client.post(url, json={"name": "缺经纬度"})
    assert missing.status_code == 422


def test_add_station_unknown_route_returns_404(client):
    response = client.post("/api/routes/missing/stations", json=_station_payload())
    assert response.status_code == 404


def test_add_station_over_500_limit_returns_409(client):
    inner = "".join(point(110.1 + i * 0.0001, 34.2, name=f"S{i}") for i in range(500))
    route = upload_route(client, kml(inner), "many.kml").json()["route"]
    assert len(route["stations"]) == 500
    response = client.post(f"/api/routes/{route['id']}/stations", json=_station_payload())
    assert response.status_code == 409
    assert "500" in response.json()["detail"]


# ---- 修改站点 -------------------------------------------------------------

def test_patch_station_partial_update_keeps_other_fields(client):
    route = upload_sample(client)
    station_id = route["stations"][0]["id"]
    response = client.patch(
        f"/api/routes/{route['id']}/stations/{station_id}",
        json={"note": "北坡有碎石滚落", "alt": 101.5},
    )
    assert response.status_code == 200
    station = response.json()["station"]
    assert station["name"] == "示例站点 S-01"
    assert station["note"] == "北坡有碎石滚落"
    assert station["alt"] == 101.5
    assert station["lon"] == 110.12 and station["lat"] == 34.25
    assert station["time_status"] == "无时间字段，待补录"


def test_patch_station_full_fields_and_map_reflects(client):
    route = upload_sample(client)
    station_id = route["stations"][0]["id"]
    response = client.patch(
        f"/api/routes/{route['id']}/stations/{station_id}",
        json={
            "name": " 改名 S-01 ", "note": "备注", "lon": 110.2, "lat": 34.3,
            "alt": None, "time": "2026-12-28T08:00:00+08:00",
        },
    )
    assert response.status_code == 200
    station = response.json()["station"]
    assert station["name"] == "改名 S-01"
    assert station["lon"] == 110.2 and station["lat"] == 34.3
    assert station["alt"] is None
    assert station["time_status"] == "已提取时间"

    features = client.get("/api/map-data").json()["features"]
    feature = next(f for f in features if f["properties"].get("station_id") == station_id)
    assert feature["geometry"]["coordinates"] == [110.2, 34.3]
    assert feature["properties"]["name"] == "改名 S-01"
    assert feature["properties"]["time"] == "2026-12-28T08:00:00+08:00"


def test_patch_station_clear_time_sets_missing_status(client):
    route = upload_sample(client)
    station_id = route["stations"][0]["id"]
    url = f"/api/routes/{route['id']}/stations/{station_id}"
    client.patch(url, json={"time": "2026-12-28T08:00:00+08:00"})
    response = client.patch(url, json={"time": None})
    assert response.status_code == 200
    station = response.json()["station"]
    assert station["time"] is None and station["time_status"] == "无时间字段，待补录"


def test_patch_station_clear_note_with_null(client):
    route = upload_sample(client)
    station_id = route["stations"][0]["id"]
    url = f"/api/routes/{route['id']}/stations/{station_id}"
    client.patch(url, json={"note": "临时笔记"})
    response = client.patch(url, json={"note": None})
    assert response.status_code == 200
    assert response.json()["station"]["note"] == ""


def test_patch_station_empty_body_returns_400(client):
    route = upload_sample(client)
    station_id = route["stations"][0]["id"]
    response = client.patch(f"/api/routes/{route['id']}/stations/{station_id}", json={})
    assert response.status_code == 400
    assert "没有可更新" in response.json()["detail"]


def test_patch_station_invalid_values(client):
    route = upload_sample(client)
    station_id = route["stations"][0]["id"]
    url = f"/api/routes/{route['id']}/stations/{station_id}"
    assert client.patch(url, json={"name": None}).status_code == 400
    assert client.patch(url, json={"name": "   "}).status_code == 400
    assert client.patch(url, json={"lon": None}).status_code == 400
    assert client.patch(url, json={"lat": None}).status_code == 400
    assert client.patch(url, json={"lon": 181}).status_code == 422
    assert client.patch(url, json={"lat": -91}).status_code == 422
    assert client.patch(url, json={"time": "bad"}).status_code == 400
    assert client.patch(url, json={"note": "x" * 501}).status_code == 422


def test_patch_station_unknown_returns_404(client):
    route = upload_sample(client)
    assert client.patch(
        f"/api/routes/{route['id']}/stations/missing", json={"note": "x"}
    ).status_code == 404
    assert client.patch(
        "/api/routes/missing/stations/missing", json={"note": "x"}
    ).status_code == 404


def test_station_and_track_from_other_route_are_isolated(client):
    route_a = upload_sample(client, "a.kml")
    route_b = upload_sample(client, "b.kml")
    station_a = route_a["stations"][0]["id"]
    track_a = route_a["tracks"][0]["id"]
    assert client.patch(
        f"/api/routes/{route_b['id']}/stations/{station_a}", json={"note": "x"}
    ).status_code == 404
    assert client.delete(f"/api/routes/{route_b['id']}/stations/{station_a}").status_code == 404
    assert client.patch(
        f"/api/routes/{route_b['id']}/tracks/{track_a}", json={"note": "x"}
    ).status_code == 404
    # 原路线数据未被误改
    station = next(
        s for s in client.get(f"/api/routes/{route_a['id']}").json()["stations"]
        if s["id"] == station_a
    )
    assert station["note"] == ""


# ---- 删除站点 -------------------------------------------------------------

def test_delete_station_removes_from_detail_and_map(client):
    route = upload_sample(client)
    station_id = route["stations"][1]["id"]
    response = client.delete(f"/api/routes/{route['id']}/stations/{station_id}")
    assert response.status_code == 200
    assert response.json()["deleted_station_id"] == station_id

    detail = client.get(f"/api/routes/{route['id']}").json()
    assert [s["id"] for s in detail["stations"]] == [route["stations"][0]["id"]]
    features = client.get("/api/map-data").json()["features"]
    assert all(f["properties"].get("station_id") != station_id for f in features)

    again = client.delete(f"/api/routes/{route['id']}/stations/{station_id}")
    assert again.status_code == 404


# ---- 站点排序 -------------------------------------------------------------

def test_reorder_stations(client):
    route = upload_sample(client)
    s1, s2 = [s["id"] for s in route["stations"]]
    s3 = client.post(f"/api/routes/{route['id']}/stations", json=_station_payload()).json()["station"]["id"]
    response = client.put(
        f"/api/routes/{route['id']}/stations/order",
        json={"station_ids": [s3, s1, s2]},
    )
    assert response.status_code == 200
    stations = response.json()["stations"]
    assert [s["id"] for s in stations] == [s3, s1, s2]
    assert [s["sort_order"] for s in stations] == [1, 2, 3]
    assert [s["name"] for s in stations] == ["补录 S-03", "示例站点 S-01", "示例站点 S-02"]

    detail = client.get(f"/api/routes/{route['id']}").json()
    assert [s["id"] for s in detail["stations"]] == [s3, s1, s2]

    station_features = [
        f for f in client.get("/api/map-data").json()["features"]
        if f["properties"]["type"] == "station"
    ]
    assert [f["properties"]["station_id"] for f in station_features] == [s3, s1, s2]


def test_reorder_rejects_non_permutation(client):
    route = upload_sample(client)
    s1, s2 = [s["id"] for s in route["stations"]]
    url = f"/api/routes/{route['id']}/stations/order"
    assert client.put(url, json={"station_ids": [s1]}).status_code == 400
    assert client.put(url, json={"station_ids": [s1, s1]}).status_code == 400
    assert client.put(url, json={"station_ids": [s1, s2, "extra"]}).status_code == 400
    assert client.put(url, json={"station_ids": [s1, "other"]}).status_code == 400
    # 原顺序保持不变
    assert [s["id"] for s in client.get(f"/api/routes/{route['id']}").json()["stations"]] == [s1, s2]


def test_reorder_unknown_route_returns_404(client):
    response = client.put("/api/routes/missing/stations/order", json={"station_ids": []})
    assert response.status_code == 404


# ---- 轨迹编辑 -------------------------------------------------------------

def test_patch_track_name_and_note(client):
    route = upload_sample(client)
    track_id = route["tracks"][0]["id"]
    response = client.patch(
        f"/api/routes/{route['id']}/tracks/{track_id}",
        json={"name": "上山路线", "note": "路面湿滑，注意落石"},
    )
    assert response.status_code == 200
    track = response.json()["track"]
    assert track["id"] == track_id
    assert track["name"] == "上山路线"
    assert track["note"] == "路面湿滑，注意落石"
    assert "points" not in track

    detail = client.get(f"/api/routes/{route['id']}").json()
    assert detail["tracks"][0]["name"] == "上山路线"
    assert detail["tracks"][0]["note"] == "路面湿滑，注意落石"
    features = client.get("/api/map-data").json()["features"]
    route_feature = next(f for f in features if f["properties"]["type"] == "route")
    assert route_feature["properties"]["name"] == "上山路线"
    assert route_feature["properties"]["note"] == "路面湿滑，注意落石"


def test_patch_track_validation_and_not_found(client):
    route = upload_sample(client)
    track_id = route["tracks"][0]["id"]
    url = f"/api/routes/{route['id']}/tracks/{track_id}"
    assert client.patch(url, json={}).status_code == 400
    assert client.patch(url, json={"name": None}).status_code == 400
    assert client.patch(url, json={"name": "  "}).status_code == 400
    assert client.patch(url, json={"name": "x" * 161}).status_code == 422
    assert client.patch(url, json={"note": "x" * 501}).status_code == 422
    assert client.patch(f"/api/routes/{route['id']}/tracks/missing", json={"note": "x"}).status_code == 404


def test_patch_track_note_null_clears(client):
    route = upload_sample(client)
    track_id = route["tracks"][0]["id"]
    url = f"/api/routes/{route['id']}/tracks/{track_id}"
    client.patch(url, json={"note": "临时"})
    response = client.patch(url, json={"note": None})
    assert response.status_code == 200
    assert response.json()["track"]["note"] == ""
