"""存储层读写与索引。后端1 负责（核心 SQLite）；路线相关读写与站点/轨迹编辑由后端2 扩充。"""
from __future__ import annotations

import json
import re
from uuid import uuid4

from fastapi import HTTPException

from . import db, migrations
from .times import TIME_MISSING, TIME_OK


def insert_document(conn, doc):
    conn.execute(
        "INSERT INTO documents (id, title) VALUES (?, ?)",
        (doc["id"], doc["title"]),
    )
    conn.executemany(
        "INSERT INTO chunks (id, doc_id, number, excerpt) VALUES (?, ?, ?, ?)",
        (
            (f"{doc['id']}:{number}", doc["id"], number, excerpt)
            for number, excerpt in enumerate(doc["chunks"], 1)
        ),
    )


def read_photos(conn):
    photos = []
    for row in conn.execute(
        "SELECT id, name, width, height, gps_lat, gps_lon, gps_status "
        "FROM photos ORDER BY rowid"
    ):
        lat, lon = row["gps_lat"], row["gps_lon"]
        photos.append({
            "id": row["id"],
            "name": row["name"],
            "width": row["width"],
            "height": row["height"],
            "gps": {"lat": lat, "lon": lon} if lat is not None and lon is not None else None,
            "gps_status": row["gps_status"],
        })
    return photos


def insert_route(conn, route):
    route = {
        "coord_sys": "wgs84",
        "original_path": None,
        "original_sha256": None,
        "uploaded_at": None,
        "invalid_time_count": 0,
        **route,
    }
    conn.execute(
        "INSERT INTO routes (id, name, kml_name, track_point_count, invalid_coordinate_count, "
        "coord_sys, original_path, original_sha256, uploaded_at, invalid_time_count) "
        "VALUES (:id, :name, :kml_name, :track_point_count, :invalid_coordinate_count, "
        ":coord_sys, :original_path, :original_sha256, :uploaded_at, :invalid_time_count)",
        route,
    )
    conn.executemany(
        "INSERT INTO tracks (id, route_id, name, note, point_count, points_json, "
        "start_time, end_time, time_status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            (track.get("id") or uuid4().hex, route["id"], track["name"], track["note"],
             track["point_count"], json.dumps(track["points"], ensure_ascii=False),
             track.get("start_time"), track.get("end_time"),
             track.get("time_status", TIME_MISSING))
            for track in route["tracks"]
        ),
    )
    conn.executemany(
        "INSERT INTO stations (id, route_id, name, note, lat, lon, alt, time, time_status, sort_order) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            (station.get("id") or uuid4().hex, route["id"], station["name"], station["note"],
             station["lat"], station["lon"], station.get("alt"), station.get("time"),
             station.get("time_status", TIME_MISSING),
             station.get("sort_order", index))
            for index, station in enumerate(route["stations"], 1)
        ),
    )


def _track_from_row(row, include_points):
    track = {
        "id": row["id"],
        "name": row["name"],
        "note": row["note"],
        "point_count": row["point_count"],
        "start_time": row["start_time"],
        "end_time": row["end_time"],
        "time_status": row["time_status"],
    }
    if include_points:
        track["points"] = json.loads(row["points_json"])
    return track


def read_tracks(conn, route_id, include_points=True):
    columns = "id, name, note, point_count, start_time, end_time, time_status"
    if include_points:
        columns += ", points_json"
    rows = conn.execute(
        f"SELECT {columns} FROM tracks WHERE route_id = ? ORDER BY rowid",
        (route_id,),
    )
    return [_track_from_row(row, include_points) for row in rows]


def read_stations(conn, route_id):
    return [
        dict(station)
        for station in conn.execute(
            "SELECT id, name, note, lon, lat, alt, time, time_status, sort_order "
            "FROM stations WHERE route_id = ? "
            "ORDER BY COALESCE(sort_order, rowid), rowid",
            (route_id,),
        )
    ]


def _route_from_row(conn, row, include_points):
    return {
        "id": row["id"],
        "name": row["name"],
        "kml_name": row["kml_name"],
        "track_point_count": row["track_point_count"],
        "tracks": read_tracks(conn, row["id"], include_points),
        "stations": read_stations(conn, row["id"]),
        "invalid_coordinate_count": row["invalid_coordinate_count"],
        "invalid_time_count": row["invalid_time_count"],
        "coord_sys": row["coord_sys"],
        "uploaded_at": row["uploaded_at"],
    }


_ROUTE_COLUMNS = (
    "id, name, kml_name, track_point_count, invalid_coordinate_count, "
    "invalid_time_count, coord_sys, uploaded_at"
)


def read_routes(conn, include_points=True):
    routes = []
    for row in conn.execute(f"SELECT {_ROUTE_COLUMNS} FROM routes ORDER BY rowid"):
        routes.append(_route_from_row(conn, row, include_points))
    return routes


def read_route(conn, route_id, include_points=True):
    row = conn.execute(
        f"SELECT {_ROUTE_COLUMNS} FROM routes WHERE id = ?", (route_id,)
    ).fetchone()
    return None if row is None else _route_from_row(conn, row, include_points)


def insert_notebook(conn, record):
    ref = record["reference_coordinate"] or {}
    conn.execute(
        """
        INSERT INTO notebooks (
            id, date, date_source, route_id, station_id, observation, reference_lat,
            reference_lon, reference_photo_ids_json, missing_fields_json, markdown,
            created_at, updated_at
        ) VALUES (
            :id, :date, :date_source, :route_id, :station_id, :observation, :lat,
            :lon, :sources, :missing, :markdown, :created_at, :updated_at
        )
        """,
        {
            **record, "lat": ref.get("lat"), "lon": ref.get("lon"),
            "sources": json.dumps(ref.get("source_photo_ids", [])),
            "missing": json.dumps(record["missing_fields"]),
        },
    )
    conn.executemany(
        "INSERT INTO notebook_photos (notebook_id, photo_id) VALUES (?, ?)",
        ((record["id"], photo_id) for photo_id in record["photo_ids"]),
    )


def read_notebooks(conn, record_id=None):
    records = {}
    params = (record_id,) if record_id is not None else ()
    rows = conn.execute(
        "SELECT * FROM notebooks " + ("WHERE id = ? " if params else "")
        + "ORDER BY updated_at DESC, rowid DESC", params,
    )
    for row in rows:
        record = dict(row)
        lat, lon = record.pop("reference_lat"), record.pop("reference_lon")
        sources = json.loads(record.pop("reference_photo_ids_json"))
        record["reference_coordinate"] = (
            {"lat": lat, "lon": lon, "source_photo_ids": sources}
            if lat is not None and lon is not None else None
        )
        record["missing_fields"] = json.loads(record.pop("missing_fields_json"))
        record["photo_ids"] = []
        records[record["id"]] = record
    for notebook_id, photo_id in conn.execute(
        "SELECT notebook_id, photo_id FROM notebook_photos "
        + ("WHERE notebook_id = ? " if params else "") + "ORDER BY rowid", params,
    ):
        records[notebook_id]["photo_ids"].append(photo_id)
    return list(records.values())


def read_hazards(conn):
    return [
        dict(row)
        for row in conn.execute(
            "SELECT id, title, note, lat, lon, created_at FROM hazards ORDER BY rowid"
        )
    ]


def append_limited(key, value, limit):
    with db.lock, db.database(write=True) as conn:
        count_sql = {
            "photos": "SELECT COUNT(*) FROM photos",
            "hazards": "SELECT COUNT(*) FROM hazards",
        }[key]
        if conn.execute(count_sql).fetchone()[0] >= limit:
            raise HTTPException(
                409, f"本次演示的 {key} 已达上限，如需重置请备份后清理运行数据库 demo/data/strataward.db"
            )
        if key == "photos":
            gps = value["gps"]
            conn.execute(
                "INSERT INTO photos (id, name, width, height, gps_lat, gps_lon, gps_status) "
                "VALUES (:id, :name, :width, :height, :gps_lat, :gps_lon, :gps_status)",
                {
                    **value,
                    "gps_lat": gps["lat"] if gps is not None else None,
                    "gps_lon": gps["lon"] if gps is not None else None,
                },
            )
        else:
            conn.execute(
                "INSERT INTO hazards (id, title, note, lat, lon, created_at) "
                "VALUES (:id, :title, :note, :lat, :lon, :created_at)",
                value,
            )


# ---- 路线编辑（后端2） ----------------------------------------------------

def insert_station(conn, route_id, station):
    conn.execute(
        "INSERT INTO stations (id, route_id, name, note, lat, lon, alt, time, time_status, sort_order) "
        "VALUES (:id, :route_id, :name, :note, :lat, :lon, :alt, :time, :time_status, :sort_order)",
        {**station, "route_id": route_id},
    )


def read_station(conn, route_id, station_id):
    row = conn.execute(
        "SELECT id, name, note, lon, lat, alt, time, time_status, sort_order "
        "FROM stations WHERE id = ? AND route_id = ?",
        (station_id, route_id),
    ).fetchone()
    return None if row is None else dict(row)


_STATION_EDITABLE = ("name", "note", "lon", "lat", "alt", "time", "time_status")


def update_station(conn, station_id, updates):
    fields = [(name, updates[name]) for name in _STATION_EDITABLE if name in updates]
    if not fields:
        return
    assignments = ", ".join(f"{name} = ?" for name, _ in fields)
    conn.execute(
        f"UPDATE stations SET {assignments} WHERE id = ?",
        [value for _, value in fields] + [station_id],
    )


def delete_station(conn, station_id):
    conn.execute("DELETE FROM stations WHERE id = ?", (station_id,))


def delete_route(conn, route_id):
    """删除路线及其轨迹、站点与公开查询缓存；调用方负责归档文件与事务。"""
    conn.execute("DELETE FROM tracks WHERE route_id = ?", (route_id,))
    conn.execute("DELETE FROM stations WHERE route_id = ?", (route_id,))
    conn.execute("DELETE FROM route_queries WHERE route_id = ?", (route_id,))
    conn.execute("DELETE FROM routes WHERE id = ?", (route_id,))


def reorder_stations(conn, route_id, station_ids):
    for order, station_id in enumerate(station_ids, 1):
        conn.execute(
            "UPDATE stations SET sort_order = ? WHERE id = ? AND route_id = ?",
            (order, station_id, route_id),
        )


def update_track(conn, track_id, updates):
    fields = [(name, updates[name]) for name in ("name", "note") if name in updates]
    if not fields:
        return
    assignments = ", ".join(f"{name} = ?" for name, _ in fields)
    conn.execute(
        f"UPDATE tracks SET {assignments} WHERE id = ?",
        [value for _, value in fields] + [track_id],
    )


def terms(text):
    tokens = []
    for part in re.findall(r"[a-z0-9]+|[㐀-鿿]+", text.lower()):
        if "㐀" <= part[0] <= "鿿":
            tokens.extend(part[i:i + 2] for i in range(len(part) - 1))
        else:
            tokens.append(part)
    return tokens


def index_document(doc):
    db.INDEX[doc["id"]] = [
        (i, chunk, set(terms(chunk)) | set(terms(doc["title"])))
        for i, chunk in enumerate(doc["chunks"], 1)
    ]


def read_indexed_documents(conn):
    indexed = []
    for doc in conn.execute("SELECT id, title FROM documents ORDER BY rowid"):
        doc_id, title = doc["id"], doc["title"]
        if doc_id not in db.INDEX:
            chunks = [
                row["excerpt"]
                for row in conn.execute(
                    "SELECT excerpt FROM chunks WHERE doc_id = ? ORDER BY number",
                    (doc_id,),
                )
            ]
            index_document({"id": doc_id, "title": title, "chunks": chunks})
        indexed.append((doc_id, title, db.INDEX[doc_id]))
    return indexed


def initialize_storage():
    with db.lock:
        db.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        with db.database(write=True) as conn:
            for statement in db.SCHEMA:
                conn.execute(statement)
            migrations.apply(conn)
            for doc_id, title, chunks in db.SEED_DOCUMENTS:
                if conn.execute(
                    "SELECT 1 FROM documents WHERE id = ?", (doc_id,)
                ).fetchone() is None:
                    insert_document(conn, {"id": doc_id, "title": title, "chunks": chunks})
        with db.database() as conn:
            db.INDEX.clear()
            read_indexed_documents(conn)
