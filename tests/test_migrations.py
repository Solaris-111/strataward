"""数据库版本化迁移测试：旧库升级、新库收敛、幂等、旧数据不丢。"""
from __future__ import annotations

import sqlite3

from demo import db, migrations, storage

# 迁移前（v0）的表结构：与 12-28 基线一致（无路线扩展列、无 route_queries）
V0_SCHEMA = (
    "CREATE TABLE photos (id TEXT PRIMARY KEY, name TEXT, width INTEGER, height INTEGER, "
    "gps_lat REAL, gps_lon REAL, gps_status TEXT)",
    "CREATE TABLE routes (id TEXT PRIMARY KEY, name TEXT, kml_name TEXT, "
    "track_point_count INTEGER, invalid_coordinate_count INTEGER)",
    "CREATE TABLE tracks (id TEXT PRIMARY KEY, route_id TEXT, name TEXT, note TEXT, "
    "point_count INTEGER, points_json TEXT)",
    "CREATE TABLE stations (id TEXT PRIMARY KEY, route_id TEXT, name TEXT, note TEXT, "
    "lat REAL, lon REAL, alt REAL)",
    "CREATE TABLE hazards (id TEXT PRIMARY KEY, title TEXT, note TEXT, lat REAL, lon REAL, created_at TEXT)",
    "CREATE TABLE documents (id TEXT PRIMARY KEY, title TEXT)",
    "CREATE TABLE chunks (id TEXT PRIMARY KEY, doc_id TEXT, number INTEGER, excerpt TEXT)",
    "CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)",
    "CREATE INDEX tracks_route_id ON tracks (route_id)",
    "CREATE INDEX stations_route_id ON stations (route_id)",
    "CREATE INDEX chunks_doc_number ON chunks (doc_id, number)",
)


def _make_v0_database(path):
    connection = sqlite3.connect(path)
    try:
        for statement in V0_SCHEMA:
            connection.execute(statement)
        connection.execute(
            "INSERT INTO routes (id, name, kml_name, track_point_count, invalid_coordinate_count) "
            "VALUES ('r-old', 'old.kml', 'doc.kml', 2, 0)"
        )
        connection.execute(
            "INSERT INTO tracks (id, route_id, name, note, point_count, points_json) VALUES "
            "('t-old', 'r-old', '旧轨迹', '', 2, "
            "'[{\"lon\": 110.12, \"lat\": 34.25, \"alt\": 100.0}, "
            "{\"lon\": 110.13, \"lat\": 34.26, \"alt\": null}]')"
        )
        connection.execute(
            "INSERT INTO stations (id, route_id, name, note, lat, lon, alt) VALUES "
            "('s-old-1', 'r-old', '旧站点 1', '', 34.25, 110.12, 100.0)"
        )
        connection.execute(
            "INSERT INTO stations (id, route_id, name, note, lat, lon, alt) VALUES "
            "('s-old-2', 'r-old', '旧站点 2', '', 34.26, 110.13, NULL)"
        )
        connection.commit()
    finally:
        connection.close()


def test_v0_database_is_upgraded_without_data_loss(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    _make_v0_database(path)
    monkeypatch.setattr(db, "DB_PATH", path)

    storage.initialize_storage()  # 建表 + 迁移 + 种资料

    with db.database() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == migrations.LATEST_VERSION

        route_cols = {row[1] for row in conn.execute("PRAGMA table_info(routes)")}
        assert {"coord_sys", "original_path", "original_sha256", "uploaded_at", "invalid_time_count"} <= route_cols
        track_cols = {row[1] for row in conn.execute("PRAGMA table_info(tracks)")}
        assert {"start_time", "end_time", "time_status"} <= track_cols
        station_cols = {row[1] for row in conn.execute("PRAGMA table_info(stations)")}
        assert {"time", "time_status", "sort_order"} <= station_cols

        route_row = conn.execute(
            "SELECT coord_sys, original_path, invalid_time_count FROM routes WHERE id = 'r-old'"
        ).fetchone()
        assert route_row["coord_sys"] == "wgs84"
        assert route_row["original_path"] is None
        assert route_row["invalid_time_count"] == 0

        track_row = conn.execute(
            "SELECT start_time, end_time, time_status FROM tracks WHERE id = 't-old'"
        ).fetchone()
        assert track_row["start_time"] is None and track_row["end_time"] is None
        assert track_row["time_status"] == "无时间字段，待补录"

        station_rows = conn.execute(
            "SELECT id, sort_order, time, time_status FROM stations ORDER BY sort_order"
        ).fetchall()
        assert [row["id"] for row in station_rows] == ["s-old-1", "s-old-2"]
        assert [row["sort_order"] for row in station_rows] == [1, 2]
        assert all(row["time"] is None and row["time_status"] == "无时间字段，待补录" for row in station_rows)

        # route_queries 已建
        conn.execute(
            "INSERT INTO route_queries (id, route_id, query, sources_json, fetched_at) "
            "VALUES ('q1', 'r-old', '落石', '[]', '2026-12-31T00:00:00+00:00')"
        )

        route = storage.read_route(conn, "r-old")
    assert route["coord_sys"] == "wgs84"
    assert route["tracks"][0]["id"] == "t-old"
    assert route["tracks"][0]["points"][0]["lon"] == 110.12
    assert route["tracks"][0]["time_status"] == "无时间字段，待补录"
    assert [s["name"] for s in route["stations"]] == ["旧站点 1", "旧站点 2"]
    assert route["invalid_time_count"] == 0


def test_migration_is_idempotent_and_routes_queries_index_created(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    _make_v0_database(path)
    monkeypatch.setattr(db, "DB_PATH", path)
    storage.initialize_storage()
    storage.initialize_storage()  # 二次启动不应报错、不应重复加列

    with db.database() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == migrations.LATEST_VERSION
        assert migrations.apply(conn) == migrations.LATEST_VERSION
        indexes = {row[1] for row in conn.execute("PRAGMA index_list(stations)")}
        assert "stations_route_sort" in indexes
        assert conn.execute("SELECT COUNT(*) FROM routes").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM stations").fetchone()[0] == 2
        # 种子资料写入但不覆盖旧数据
        assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == len(db.SEED_DOCUMENTS)


def test_fresh_database_is_at_latest_version(client):
    with db.database() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == migrations.LATEST_VERSION
        station_cols = {row[1] for row in conn.execute("PRAGMA table_info(stations)")}
        assert "sort_order" in station_cols
        assert conn.execute("SELECT COUNT(*) FROM route_queries").fetchone()[0] == 0


def test_partial_old_database_only_missing_columns_are_added(tmp_path, monkeypatch):
    """已有部分新列的库（例如手改过表）也只补缺失列，不报错。"""
    path = tmp_path / "partial.db"
    connection = sqlite3.connect(path)
    try:
        for statement in V0_SCHEMA:
            connection.execute(statement)
        connection.execute("ALTER TABLE routes ADD COLUMN coord_sys TEXT NOT NULL DEFAULT 'wgs84'")
        connection.commit()
    finally:
        connection.close()
    monkeypatch.setattr(db, "DB_PATH", path)
    storage.initialize_storage()
    with db.database() as conn:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(routes)")}
        assert "uploaded_at" in cols and "invalid_time_count" in cols
        assert conn.execute("PRAGMA user_version").fetchone()[0] == migrations.LATEST_VERSION
