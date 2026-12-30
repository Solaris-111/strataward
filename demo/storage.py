"""存储层读写与索引。后端1 负责（核心 SQLite）。"""
from __future__ import annotations

import json
import re
from uuid import uuid4

from fastapi import HTTPException

from . import db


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
    conn.execute(
        "INSERT INTO routes (id, name, kml_name, track_point_count, invalid_coordinate_count) "
        "VALUES (:id, :name, :kml_name, :track_point_count, :invalid_coordinate_count)",
        route,
    )
    conn.executemany(
        "INSERT INTO tracks (id, route_id, name, note, point_count, points_json) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            (uuid4().hex, route["id"], track["name"], track["note"],
             track["point_count"], json.dumps(track["points"]))
            for track in route["tracks"]
        ),
    )
    conn.executemany(
        "INSERT INTO stations (id, route_id, name, note, lat, lon, alt) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            (uuid4().hex, route["id"], station["name"], station["note"],
             station["lat"], station["lon"], station["alt"])
            for station in route["stations"]
        ),
    )


def read_tracks(conn, route_id, include_points=True):
    if include_points:
        rows = conn.execute(
            "SELECT name, note, point_count, points_json FROM tracks "
            "WHERE route_id = ? ORDER BY rowid",
            (route_id,),
        )
    else:
        rows = conn.execute(
            "SELECT name, note, point_count FROM tracks WHERE route_id = ? ORDER BY rowid",
            (route_id,),
        )
    tracks = []
    for row in rows:
        track = dict(row)
        if include_points:
            track["points"] = json.loads(track.pop("points_json"))
        tracks.append(track)
    return tracks


def read_routes(conn, include_points=True):
    routes = []
    for row in conn.execute(
        "SELECT id, name, kml_name, track_point_count, invalid_coordinate_count "
        "FROM routes ORDER BY rowid"
    ):
        routes.append({
            "id": row["id"],
            "name": row["name"],
            "kml_name": row["kml_name"],
            "track_point_count": row["track_point_count"],
            "tracks": read_tracks(conn, row["id"], include_points),
            "stations": [
                dict(station)
                for station in conn.execute(
                    "SELECT id, name, note, lon, lat, alt FROM stations "
                    "WHERE route_id = ? ORDER BY rowid",
                    (row["id"],),
                )
            ],
            "invalid_coordinate_count": row["invalid_coordinate_count"],
        })
    return routes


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
            if key == "photos":
                raise HTTPException(409, f"照片数量已达上限（{limit} 张）")
            raise HTTPException(409, f"本次演示的 {key} 已达上限，请重启服务清空")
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
            for doc_id, title, chunks in db.SEED_DOCUMENTS:
                if conn.execute(
                    "SELECT 1 FROM documents WHERE id = ?", (doc_id,)
                ).fetchone() is None:
                    insert_document(conn, {"id": doc_id, "title": title, "chunks": chunks})
        with db.database() as conn:
            db.INDEX.clear()
            read_indexed_documents(conn)
