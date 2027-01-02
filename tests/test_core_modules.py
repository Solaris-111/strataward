"""后端1 / RAG 核心模块回归测试（照片、危险标记、野簿、资料问答、静态页与上限文案）。"""
from __future__ import annotations

import io

import pytest
from fastapi import HTTPException
from PIL import Image

from demo import db, exif
from tests.helpers import upload_route


def _png_bytes(size=(16, 12), color="#336699"):
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


def _sample_jpg(client):
    response = client.get("/samples/sample.jpg")
    assert response.status_code == 200
    return response.content


# ---- 照片与 EXIF -----------------------------------------------------------

def test_upload_sample_photo_extracts_gps_and_appears_on_map(client):
    response = client.post(
        "/api/photos", files={"file": ("sample.jpg", _sample_jpg(client), "image/jpeg")}
    )
    assert response.status_code == 200
    photo = response.json()["photo"]
    assert photo["width"] == 640 and photo["height"] == 360
    assert photo["gps"]["lat"] == pytest.approx(34.25)
    assert photo["gps"]["lon"] == pytest.approx(110.12)
    assert photo["gps_status"] == "已提取 GPS"
    state = client.get("/api/state").json()
    assert [p["id"] for p in state["photos"]] == [photo["id"]]
    features = client.get("/api/map-data").json()["features"]
    photo_features = [f for f in features if f["properties"]["type"] == "photo"]
    assert [f["id"] for f in photo_features] == [f"photo-{photo['id']}"]
    assert photo_features[0]["geometry"]["coordinates"] == [pytest.approx(110.12), pytest.approx(34.25)]


def test_upload_photo_without_gps_is_marked_and_not_on_map(client):
    response = client.post(
        "/api/photos", files={"file": ("plain.png", _png_bytes(), "image/png")}
    )
    assert response.status_code == 200
    photo = response.json()["photo"]
    assert photo["gps"] is None
    assert photo["gps_status"] == "无可用 GPS，待补录"
    assert (photo["width"], photo["height"]) == (16, 12)
    features = client.get("/api/map-data").json()["features"]
    assert not [f for f in features if f["properties"]["type"] == "photo"]


def test_upload_photo_rejects_non_image_and_empty_file(client):
    bad = client.post("/api/photos", files={"file": ("a.txt", b"not an image", "text/plain")})
    assert bad.status_code == 400
    empty = client.post("/api/photos", files={"file": ("e.jpg", b"", "image/jpeg")})
    assert empty.status_code == 400


def test_upload_photo_limit_message_does_not_say_restart(client):
    with db.database(write=True) as conn:
        conn.executemany(
            "INSERT INTO photos (id, name, width, height, gps_lat, gps_lon, gps_status) "
            "VALUES (?, ?, 1, 1, NULL, NULL, '无可用 GPS，待补录')",
            [(f"p{i}", f"p{i}.png") for i in range(100)],
        )
    response = client.post(
        "/api/photos", files={"file": ("over.jpg", _sample_jpg(client), "image/jpeg")}
    )
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert "上限" in detail and "重启" not in detail and "strataward.db" in detail


def test_exif_coordinate_hemispheres_and_validation():
    assert exif.exif_coordinate((34, 15, 0), "N", ("N", "S"), 90) == 34.25
    assert exif.exif_coordinate((34, 15, 0), "s", ("N", "S"), 90) == -34.25
    assert exif.exif_coordinate((110, 7, 12), b"W\x00", ("E", "W"), 180) == pytest.approx(-110.12)
    for args in (
        ((34, 15, 0), "X", ("N", "S"), 90),
        ((34, 60, 0), "N", ("N", "S"), 90),
        ((95, 0, 0), "N", ("N", "S"), 90),
        ((34, 0), "N", ("N", "S"), 90),
    ):
        with pytest.raises((ValueError, TypeError)):
            exif.exif_coordinate(*args)


def test_exif_photo_metadata_rejects_unsupported_and_corrupt_bytes():
    tiny = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(tiny, format="GIF")
    with pytest.raises(HTTPException) as unsupported:
        exif.photo_metadata(tiny.getvalue())
    assert unsupported.value.status_code == 400
    with pytest.raises(OSError):
        exif.photo_metadata(b"not-an-image")


def test_upload_truncated_png_returns_400(client):
    truncated = _png_bytes(size=(64, 64))[:20]
    response = client.post("/api/photos", files={"file": ("broken.png", truncated, "image/png")})
    assert response.status_code == 400


# ---- 危险标记 ---------------------------------------------------------------

def test_hazard_create_list_order_and_validation(client):
    first = client.post("/api/hazards", json={"title": "落石 A", "note": " 备注 ", "lat": 34.25, "lon": 110.12})
    assert first.status_code == 201
    h1 = first.json()["hazard"]
    assert h1["note"] == "备注" and h1["created_at"].endswith("+00:00")
    second = client.post("/api/hazards", json={"title": "湿滑 B", "note": "", "lat": -1.5, "lon": -70.1})
    assert second.status_code == 201
    hazards = client.get("/api/hazards").json()["hazards"]
    assert [h["title"] for h in hazards] == ["湿滑 B", "落石 A"]

    assert client.post("/api/hazards", json={"title": "   ", "lat": 0, "lon": 0}).status_code == 400
    assert client.post("/api/hazards", json={"title": "x", "lat": 91, "lon": 0}).status_code == 422
    assert client.post("/api/hazards", json={"title": "x", "lat": 0, "lon": 181}).status_code == 422


def test_hazard_limit_message_does_not_say_restart(client):
    with db.database(write=True) as conn:
        conn.executemany(
            "INSERT INTO hazards (id, title, note, lat, lon, created_at) VALUES (?, ?, '', 0, 0, '2026-12-31T00:00:00+00:00')",
            [(f"h{i}", f"h{i}") for i in range(200)],
        )
    response = client.post("/api/hazards", json={"title": "over", "lat": 0, "lon": 0})
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert "上限" in detail and "重启" not in detail and "strataward.db" in detail


# ---- 野簿 -------------------------------------------------------------------

def test_notebook_requires_photo_and_route(client):
    response = client.post("/api/notebook")
    assert response.status_code == 400


def test_notebook_generation_persists_and_contains_current_records(client):
    client.post("/api/photos", files={"file": ("station01.jpg", _sample_jpg(client), "image/jpeg")})
    upload_route(client, client.get("/samples/sample.kml").content, "field-route.kml")
    response = client.post("/api/notebook")
    assert response.status_code == 200
    notebook = response.json()["notebook"]
    assert "# 野外地质野簿" in notebook
    assert "生成时间（UTC）：" in notebook
    assert "station01.jpg" in notebook and "field-route.kml" in notebook
    assert "示例站点 S-01" in notebook and "KML 高程值 100" in notebook
    assert "待补录" in notebook
    assert client.get("/api/state").json()["notebook"] == notebook


# ---- 资料入库与问答 ---------------------------------------------------------

def test_documents_seed_list_and_upload_validation(client):
    seeds = client.get("/api/documents").json()["documents"]
    assert len(seeds) == 3
    assert all(doc["chunk_count"] == 2 for doc in seeds)

    bad_ext = client.post("/api/documents", files={"file": ("a.pdf", b"x", "application/pdf")})
    assert bad_ext.status_code == 400
    bad_utf8 = client.post("/api/documents", files={"file": ("a.md", b"\xff\xfe", "text/markdown")})
    assert bad_utf8.status_code == 400
    empty = client.post("/api/documents", files={"file": ("a.md", b"", "text/markdown")})
    assert empty.status_code == 400
    nul = client.post("/api/documents", files={"file": ("a.md", b"abc\x00def", "text/markdown")})
    assert nul.status_code == 400


def test_document_upload_chunks_and_ask_citations(client):
    content = "玄武岩柱状节理在冷却收缩时形成。\n\n辉绿岩脉穿插于花岗岩体中。".encode("utf-8")
    uploaded = client.post("/api/documents", files={"file": ("field-note.md", content, "text/markdown")})
    assert uploaded.status_code == 200
    assert uploaded.json()["document"]["chunk_count"] == 2
    assert len(client.get("/api/documents").json()["documents"]) == 4

    ask = client.post("/api/ask", json={"question": "玄武岩柱状节理"})
    assert ask.status_code == 200
    body = ask.json()
    assert body["citations"]
    assert body["citations"][0]["title"] == "field-note.md"
    assert "玄武岩柱状节理" in body["citations"][0]["excerpt"]
    assert body["citations"][0]["ref"] == 1
    assert "[1]" in body["answer"]


def test_ask_without_match_returns_no_citations(client):
    body = client.post("/api/ask", json={"question": "量子计算机如何超导"}).json()
    assert body["citations"] == []
    assert "没有找到相关片段" in body["answer"]
    assert client.post("/api/ask", json={"question": ""}).status_code == 422


def test_document_limit_message_does_not_say_restart(client):
    for index in range(20):
        response = client.post(
            "/api/documents",
            files={"file": (f"doc{index}.md", f"自定义资料 {index} 内容".encode("utf-8"), "text/markdown")},
        )
        assert response.status_code == 200
    over = client.post(
        "/api/documents",
        files={"file": ("over.md", "超过上限".encode("utf-8"), "text/markdown")},
    )
    assert over.status_code == 409
    detail = over.json()["detail"]
    assert "20 份自定义" in detail and "重启" not in detail and "strataward.db" in detail


# ---- 静态页 -----------------------------------------------------------------

def test_root_serves_transition_page(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "StrataWard 野外地质工作台" in response.text
    assert "/api/routes" in response.text
    assert 'id="routeCoordSys"' in response.text
    assert "下载归档原件" in response.text and "删除路线" in response.text
    assert "invalid_time_count" in response.text
    assert "/archive" in response.text
