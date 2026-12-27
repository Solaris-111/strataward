from __future__ import annotations

import io
import json
import math
import re
import sqlite3
import warnings
import zipfile
from collections import Counter
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from uuid import uuid4
from xml.etree import ElementTree as ET

import uvicorn
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from PIL import Image, TiffImagePlugin, UnidentifiedImageError
from pydantic import BaseModel, Field

BASE = Path(__file__).resolve().parent
DB_PATH = BASE / "data" / "strataward.db"
LABEL = "示例数据非真实实测"
MB = 1024 * 1024
KML_LIMIT = 2 * MB
GPS_IFD = 0x8825
Image.MAX_IMAGE_PIXELS = 24_000_000

app = FastAPI(title="StrataWard 野外地质工作台")
lock = Lock()

SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS photos (
        id TEXT PRIMARY KEY, name TEXT, width INTEGER, height INTEGER,
        gps_lat REAL, gps_lon REAL, gps_status TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS routes (
        id TEXT PRIMARY KEY, name TEXT, kml_name TEXT,
        track_point_count INTEGER, invalid_coordinate_count INTEGER
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS tracks (
        id TEXT PRIMARY KEY, route_id TEXT, name TEXT, note TEXT,
        point_count INTEGER, points_json TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS stations (
        id TEXT PRIMARY KEY, route_id TEXT, name TEXT, note TEXT,
        lat REAL, lon REAL, alt REAL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS hazards (
        id TEXT PRIMARY KEY, title TEXT, note TEXT, lat REAL, lon REAL,
        created_at TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS documents (
        id TEXT PRIMARY KEY, title TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS chunks (
        id TEXT PRIMARY KEY, doc_id TEXT, number INTEGER, excerpt TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS meta (
        key TEXT PRIMARY KEY, value TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS tracks_route_id ON tracks (route_id)",
    "CREATE INDEX IF NOT EXISTS stations_route_id ON stations (route_id)",
    "CREATE INDEX IF NOT EXISTS chunks_doc_number ON chunks (doc_id, number)",
)

SEED_DOCUMENTS = (
    (
        "demo-observe",
        "野外记录卡（示例）",
        (
            "描述露头时，先记站点编号、坐标和观察时间，再写岩性、颜色、粒度、层理和风化程度。把直接观察与解释分开记录。",
            "照片应记录拍摄方向、比例尺和对应站点。照片缺少 EXIF GPS 时标记为待补录，不应把邻近站点的坐标当作照片实测坐标。",
        ),
    ),
    (
        "demo-route",
        "路线数据检查（示例）",
        (
            "KML 中的 Point 可作为站点，LineString 或 gx:Track 可用于记录轨迹。KML 坐标顺序是经度、纬度、可选高程。",
            "导入后检查轨迹是否中断、站点是否重复、坐标是否偏移。奥维数据如果经过坐标偏移或转换，应核对导出设置后再使用。",
        ),
    ),
    (
        "demo-hazard",
        "危险标记字段说明（示例）",
        (
            "记录落石等危险时，填写位置、现场现象、记录时间与建议措施。共享标记仅用于信息提示，不能替代现场风险评估。",
            "发现地面湿滑时，可记录湿滑范围、能见度和可通行性，并注明是否需要复核。",
        ),
    ),
)
INDEX = {}


@contextmanager
def database(write=False):
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        with conn:
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield conn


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
                    "SELECT name, note, lon, lat, alt FROM stations "
                    "WHERE route_id = ? ORDER BY rowid",
                    (row["id"],),
                )
            ],
            "invalid_coordinate_count": row["invalid_coordinate_count"],
        })
    return routes


def read_hazards(conn):
    return [
        dict(row)
        for row in conn.execute(
            "SELECT id, title, note, lat, lon, created_at FROM hazards ORDER BY rowid"
        )
    ]


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def result(**data):
    return {"label": LABEL, **data}


def clean_name(name: str | None, fallback: str):
    return (name or fallback).replace("\\", "/").rsplit("/", 1)[-1][:160] or fallback


def append_limited(key, value, limit):
    with lock, database(write=True) as conn:
        count_sql = {
            "photos": "SELECT COUNT(*) FROM photos",
            "hazards": "SELECT COUNT(*) FROM hazards",
        }[key]
        if conn.execute(count_sql).fetchone()[0] >= limit:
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


async def read_upload(file: UploadFile, limit: int):
    try:
        data = await file.read(limit + 1)
    finally:
        await file.close()
    if not data:
        raise HTTPException(400, "文件为空")
    if len(data) > limit:
        raise HTTPException(413, f"文件过大，最多允许 {limit // 1024} KiB")
    return data


def exif_coordinate(values, ref, refs, maximum):
    if isinstance(ref, bytes):
        ref = ref.decode("ascii", errors="ignore")
    ref = str(ref).strip("\x00 ").upper()
    if ref not in refs:
        raise ValueError("Invalid hemisphere")
    degree, minute, second = map(float, values)
    if not (0 <= degree <= maximum and 0 <= minute < 60 and 0 <= second < 60):
        raise ValueError("Invalid DMS")
    value = degree + minute / 60 + second / 3600
    if not math.isfinite(value) or value > maximum:
        raise ValueError("Invalid coordinate")
    return round(-value if ref in ("S", "W") else value, 7)


def photo_metadata(data):
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(io.BytesIO(data)) as image:
            if image.format not in {"JPEG", "PNG", "WEBP", "TIFF"}:
                raise HTTPException(400, "照片仅支持 JPEG、PNG、WebP、TIFF")
            width, height = image.size
            gps = None
            try:
                tags = image.getexif().get_ifd(GPS_IFD)
                gps = {
                    "lat": exif_coordinate(tags[2], tags[1], ("N", "S"), 90),
                    "lon": exif_coordinate(tags[4], tags[3], ("E", "W"), 180),
                }
            except (KeyError, ValueError, TypeError, ZeroDivisionError, OSError, OverflowError):
                pass
            image.verify()
            return width, height, gps


def route_summary(route):
    return {
        **route,
        "tracks": [
            {key: value for key, value in track.items() if key != "points"}
            for track in route["tracks"]
        ],
    }


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(BASE / "static" / "index.html")


@app.get("/api/state")
def get_state():
    with lock, database() as conn:
        notebook = conn.execute("SELECT value FROM meta WHERE key = 'notebook'").fetchone()
        return result(
            photos=read_photos(conn),
            routes=[route_summary(route) for route in read_routes(conn, include_points=False)],
            notebook=notebook["value"] if notebook is not None else None,
        )


def map_feature(feature_id, geometry_type, coordinates, kind, name, note="", **properties):
    return {
        "type": "Feature",
        "id": feature_id,
        "geometry": {"type": geometry_type, "coordinates": coordinates},
        "properties": {
            "feature_id": feature_id,
            "type": kind,
            "name": name,
            "note": note,
            "label": LABEL,
            **properties,
        },
    }


def lnglat(point):
    # GeoJSON 坐标顺序是经度、纬度；KML 高程保留在站点属性中。
    return [point["lon"], point["lat"]]


@app.get("/api/map-data", response_class=JSONResponse)
def get_map_data():
    # 上传完成后记录不再修改，取快照后在锁外组装大轨迹。
    with lock, database() as conn:
        routes = read_routes(conn)
        photos = read_photos(conn)
        hazards = read_hazards(conn)

    features = []
    for route in routes:
        for i, track in enumerate(route["tracks"]):
            points = track["points"]
            # GeoJSON LineString 至少需要两个坐标。
            if len(points) < 2:
                continue
            features.append(map_feature(
                f"route-{route['id']}-{i}", "LineString",
                [lnglat(point) for point in points],
                "route", track["name"], track["note"],
                source=route["name"], point_count=len(points),
            ))
        for i, station in enumerate(route["stations"]):
            features.append(map_feature(
                f"station-{route['id']}-{i}", "Point", lnglat(station),
                "station", station["name"], station["note"],
                source=route["name"], altitude=station["alt"],
            ))

    for photo in photos:
        if photo["gps"] is None:
            continue
        features.append(map_feature(
            f"photo-{photo['id']}", "Point", lnglat(photo["gps"]),
            "photo", photo["name"], photo["gps_status"],
            width=photo["width"], height=photo["height"],
        ))

    for hazard in hazards:
        features.append(map_feature(
            f"hazard-{hazard['id']}", "Point", lnglat(hazard),
            "hazard", hazard["title"], hazard["note"],
            created_at=hazard["created_at"],
        ))

    return JSONResponse(
        {"type": "FeatureCollection", "features": features},
        media_type="application/geo+json",
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/photos")
async def upload_photo(file: UploadFile = File(...)):
    name = clean_name(file.filename, "photo")
    data = await read_upload(file, 12 * MB)
    try:
        width, height, gps = photo_metadata(data)
    except (
        UnidentifiedImageError, OSError, SyntaxError, ValueError, TypeError,
        Image.DecompressionBombError, Image.DecompressionBombWarning,
    ) as exc:
        raise HTTPException(400, "无法读取照片，文件可能损坏或像素过大") from exc

    photo = {
        "id": uuid4().hex,
        "name": name,
        "width": width,
        "height": height,
        "gps": gps,
        "gps_status": "已提取 GPS" if gps else "无可用 GPS，待补录",
    }
    append_limited("photos", photo, 100)
    return result(photo=photo)


SAMPLE_KML = """<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
  <Document>
    <name>示例数据非真实实测</name>
    <Placemark>
      <name>示例路线 T-01</name>
      <LineString>
        <coordinates>110.1200,34.2500,100 110.1205,34.2503,103 110.1210,34.2507,105</coordinates>
      </LineString>
    </Placemark>
    <Placemark>
      <name>示例站点 S-01</name>
      <Point><coordinates>110.1200,34.2500,100</coordinates></Point>
    </Placemark>
    <Placemark>
      <name>示例站点 S-02</name>
      <Point><coordinates>110.1210,34.2507,105</coordinates></Point>
    </Placemark>
  </Document>
</kml>
"""


@app.get("/samples/sample.kml", include_in_schema=False)
def sample_kml():
    return Response(SAMPLE_KML, media_type="application/vnd.google-earth.kml+xml")


@app.get("/samples/sample.jpg", include_in_schema=False)
def sample_photo():
    from PIL import ImageDraw

    image = Image.new("RGB", (640, 360), "#34495e")
    draw = ImageDraw.Draw(image)
    draw.rectangle((28, 28, 612, 332), outline="white", width=3)
    draw.text((48, 72), "StrataWard / SYNTHETIC DEMO IMAGE", fill="white")
    draw.text((48, 104), "NOT FIELD DATA / S-01", fill="white")
    rational = TiffImagePlugin.IFDRational
    exif = Image.Exif()
    exif[270] = "Synthetic demo image; not field data."
    exif[GPS_IFD] = {
        1: "N",
        2: (rational(34), rational(15), rational(0)),
        3: "E",
        4: (rational(110), rational(7), rational(12)),
    }
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", exif=exif)
    return Response(buffer.getvalue(), media_type="image/jpeg")


def unpack_kml(data, name):
    if name.lower().endswith(".kml"):
        if len(data) > KML_LIMIT:
            raise HTTPException(413, "KML 最大为 2 MiB")
        return data, name
    if not name.lower().endswith(".kmz"):
        raise HTTPException(400, "请选择 .kml 或 .kmz 文件")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            candidates = [
                item for item in archive.infolist()
                if not item.is_dir() and item.filename.lower().endswith(".kml")
            ]
            if not candidates:
                raise HTTPException(400, "KMZ 内没有 KML")
            entry = next(
                (item for item in candidates if item.filename.lower() == "doc.kml"),
                candidates[0],
            )
            if entry.file_size > KML_LIMIT:
                raise HTTPException(413, "KMZ 内的 KML 最大为 2 MiB")
            # 仅在内存中读取选定条目，不解压到文件系统。
            with archive.open(entry) as stream:
                xml = stream.read(KML_LIMIT + 1)
            if len(xml) > KML_LIMIT:
                raise HTTPException(413, "KMZ 内的 KML 最大为 2 MiB")
            return xml, clean_name(entry.filename, "doc.kml")
    except (
        zipfile.BadZipFile, RuntimeError, OSError, NotImplementedError,
        EOFError, ValueError,
    ) as exc:
        raise HTTPException(400, "无法读取 KMZ，文件可能损坏或使用了不支持的压缩方式") from exc


def local_name(element):
    return element.tag.rsplit("}", 1)[-1]


def child_text(element, tag):
    return next(((child.text or "") for child in element if local_name(child) == tag), "")


def coordinate(fields):
    if len(fields) not in (2, 3):
        return None
    try:
        lon, lat = map(float, fields[:2])
        alt = float(fields[2]) if len(fields) == 3 else None
    except ValueError:
        return None
    if not (
        -180 <= lon <= 180 and -90 <= lat <= 90
        and (alt is None or math.isfinite(alt))
    ):
        return None
    return {"lon": lon, "lat": lat, "alt": alt}


def parse_route(data):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(400, "请将 KML 导出为 UTF-8 编码") from exc
    if "\x00" in text or re.search(r"<!\s*(DOCTYPE|ENTITY)\b", text, re.I):
        raise HTTPException(400, "KML 不能包含 DTD 或实体声明")
    try:
        root = ET.fromstring(text)
    except (ET.ParseError, ValueError) as exc:
        raise HTTPException(400, "KML XML 格式不正确") from exc
    if local_name(root) != "kml":
        raise HTTPException(400, "XML 根元素不是 kml")

    tracks, stations = [], []
    invalid = 0
    total_track_points = 0
    for mark in root.iter():
        if local_name(mark) != "Placemark":
            continue
        title = child_text(mark, "name").strip()[:160]
        note = child_text(mark, "description").strip()[:500]
        for geom in mark.iter():
            kind = local_name(geom)
            if kind in ("Point", "LineString"):
                fields = (
                    token.split(",") for token in child_text(geom, "coordinates").split()
                )
            elif geom.tag == "{http://www.google.com/kml/ext/2.2}Track":
                fields = (
                    (child.text or "").split() for child in geom
                    if child.tag == "{http://www.google.com/kml/ext/2.2}coord"
                )
            else:
                continue

            points = []
            for parts in fields:
                point = coordinate(parts)
                if point is None:
                    invalid += 1
                    continue
                if kind == "Point":
                    if len(stations) >= 500:
                        raise HTTPException(413, "单次导入最多支持 500 个站点")
                    stations.append({
                        "name": title or f"站点 {len(stations) + 1}",
                        "note": note,
                        **point,
                    })
                    break
                points.append(point)
                total_track_points += 1
                if total_track_points > 50_000:
                    raise HTTPException(413, "单次导入最多支持 50,000 个轨迹点")
            if kind != "Point" and points:
                if len(tracks) >= 500:
                    raise HTTPException(413, "单次导入最多支持 500 条轨迹")
                tracks.append({
                    "name": title or f"轨迹 {len(tracks) + 1}",
                    "note": note,
                    "point_count": len(points),
                    "points": points,
                })

    if not tracks and not stations:
        raise HTTPException(400, "未找到带有效坐标的轨迹或站点")
    return tracks, stations, invalid


@app.post("/api/routes")
async def upload_route(file: UploadFile = File(...)):
    name = clean_name(file.filename, "route")
    data = await read_upload(file, 8 * MB)
    xml, entry_name = unpack_kml(data, name)
    tracks, stations, invalid = parse_route(xml)

    route = {
        "id": uuid4().hex,
        "name": name,
        "kml_name": entry_name,
        "track_point_count": sum(track["point_count"] for track in tracks),
        "tracks": tracks,
        "stations": stations,
        "invalid_coordinate_count": invalid,
    }
    with lock, database(write=True) as conn:
        if conn.execute("SELECT COUNT(*) FROM routes").fetchone()[0] >= 10:
            raise HTTPException(409, "最多导入 10 个路线文件，请重启服务清空")
        insert_route(conn, route)
    return result(route=route_summary(route))


@app.get("/api/routes/{route_id}")
def get_route(route_id: str):
    with lock, database() as conn:
        route = conn.execute("SELECT id FROM routes WHERE id = ?", (route_id,)).fetchone()
        tracks = read_tracks(conn, route_id) if route is not None else None
    if route is None:
        raise HTTPException(404, "路线不存在")
    return result(tracks=tracks)


@app.post("/api/notebook")
def generate_notebook():
    with lock, database(write=True) as conn:
        photos = read_photos(conn)
        routes = read_routes(conn, include_points=False)
        if not photos or not routes:
            raise HTTPException(400, "请先上传至少一张照片并导入一个路线文件")

        lines = [
            f"# 野外地质野簿｜{LABEL}",
            f"生成时间（UTC）：{now()}",
            "",
            "## 照片记录",
        ]
        for i, photo in enumerate(photos, 1):
            gps = photo["gps"]
            position = (
                f"纬度 {gps['lat']:.7f}，经度 {gps['lon']:.7f}"
                if gps else "无可用 GPS，待补录"
            )
            lines.append(f"{i}. {photo['name']} — {position}")

        lines.extend(["", "## 路线与站点"])
        for route in routes:
            lines.append(
                f"- {route['name']}：{len(route['tracks'])} 条轨迹，"
                f"{route['track_point_count']} 个轨迹点，{len(route['stations'])} 个站点"
            )
            for station in route["stations"]:
                altitude = (
                    f"，KML 高程值 {station['alt']:g}" if station["alt"] is not None else ""
                )
                lines.append(
                    f"  - {station['name']}：纬度 {station['lat']:.7f}，"
                    f"经度 {station['lon']:.7f}{altitude}"
                )
        lines.extend(["", "## 待补录", "岩性、产状、露头描述、照片方向及照片与站点的对应关系。"])
        notebook = "\n".join(lines)
        conn.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES ('notebook', ?)",
            (notebook,),
        )

    return result(notebook=notebook)


def terms(text):
    tokens = []
    for part in re.findall(r"[a-z0-9]+|[\u3400-\u9fff]+", text.lower()):
        if "\u3400" <= part[0] <= "\u9fff":
            tokens.extend(part[i:i + 2] for i in range(len(part) - 1))
        else:
            tokens.append(part)
    return tokens


def index_document(doc):
    INDEX[doc["id"]] = [
        (i, chunk, set(terms(chunk)) | set(terms(doc["title"])))
        for i, chunk in enumerate(doc["chunks"], 1)
    ]


def read_indexed_documents(conn):
    indexed = []
    for doc in conn.execute("SELECT id, title FROM documents ORDER BY rowid"):
        doc_id, title = doc["id"], doc["title"]
        if doc_id not in INDEX:
            chunks = [
                row["excerpt"]
                for row in conn.execute(
                    "SELECT excerpt FROM chunks WHERE doc_id = ? ORDER BY number",
                    (doc_id,),
                )
            ]
            index_document({"id": doc_id, "title": title, "chunks": chunks})
        indexed.append((doc_id, title, INDEX[doc_id]))
    return indexed


def initialize_storage():
    with lock:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        with database(write=True) as conn:
            for statement in SCHEMA:
                conn.execute(statement)
            for doc_id, title, chunks in SEED_DOCUMENTS:
                if conn.execute(
                    "SELECT 1 FROM documents WHERE id = ?", (doc_id,)
                ).fetchone() is None:
                    insert_document(conn, {"id": doc_id, "title": title, "chunks": chunks})
        with database() as conn:
            INDEX.clear()
            read_indexed_documents(conn)


@app.get("/api/documents")
def list_documents():
    with lock, database() as conn:
        documents = [
            dict(row)
            for row in conn.execute(
                """
                SELECT d.id, d.title,
                       (SELECT COUNT(*) FROM chunks WHERE doc_id = d.id) AS chunk_count
                FROM documents AS d
                ORDER BY d.rowid
                """
            )
        ]
    return result(documents=documents)


@app.post("/api/documents")
async def upload_document(file: UploadFile = File(...)):
    title = clean_name(file.filename, "资料.txt")
    if Path(title).suffix.lower() not in {".txt", ".md"}:
        raise HTTPException(400, "资料仅支持 UTF-8 编码的 .txt 或 .md")
    raw = await read_upload(file, 128 * 1024)
    try:
        text = raw.decode("utf-8-sig").strip()
    except UnicodeDecodeError as exc:
        raise HTTPException(400, "请将资料保存为 UTF-8 编码") from exc
    if not text or "\x00" in text:
        raise HTTPException(400, "资料为空或不是有效文本")

    # 短段保持完整；长段切成 400 字窗口，相邻窗口重叠 40 字。
    chunks = []
    for paragraph in re.split(r"\n\s*\n", text):
        paragraph = re.sub(r"\s+", " ", paragraph).strip()
        if paragraph:
            chunks.extend(
                paragraph[start:start + 400]
                for start in range(0, max(1, len(paragraph) - 40), 360)
            )
    if len(chunks) > 500:
        raise HTTPException(413, "单份资料最多支持 500 个片段，请合并短段或拆分文件")
    doc = {"id": uuid4().hex, "title": title, "chunks": chunks}
    with lock:
        with database(write=True) as conn:
            if conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] >= 23:
                raise HTTPException(409, "已达 20 份自定义资料上限，请重启服务清空")
            insert_document(conn, doc)
        index_document(doc)
    return result(document={"id": doc["id"], "title": title, "chunk_count": len(chunks)})


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=300)


@app.post("/api/ask")
def ask(body: Question):
    query = set(terms(body.question))
    with lock, database() as conn:
        indexed = read_indexed_documents(conn)

    frequencies = Counter()
    candidates = []
    for doc_id, title, rows in indexed:
        for number, excerpt, tokens in rows:
            hits = query & tokens
            if hits:
                frequencies.update(hits)
                candidates.append((doc_id, title, number, excerpt, hits))

    def score(candidate):
        return sum(1 / math.sqrt(frequencies[token]) for token in candidate[4])

    ranked = sorted(candidates, key=score, reverse=True)
    citations = []
    for doc_id, title, number, excerpt, _ in ranked[:3]:
        citations.append({
            "ref": len(citations) + 1,
            "doc_id": doc_id,
            "title": title,
            "chunk": number,
            "excerpt": excerpt,
        })
    if not citations:
        return result(
            answer="当前资料库没有找到相关片段。请换用更具体的术语，或先上传相关资料。",
            citations=[],
        )
    answer = "从资料库检索到以下摘录：\n" + "\n".join(
        f"- {item['excerpt']} [{item['ref']}]" for item in citations
    )
    return result(answer=answer, citations=citations)


class Hazard(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    note: str = Field(default="", max_length=500)
    lat: float = Field(ge=-90, le=90, allow_inf_nan=False)
    lon: float = Field(ge=-180, le=180, allow_inf_nan=False)


@app.post("/api/hazards", status_code=201)
def add_hazard(body: Hazard):
    title = body.title.strip()
    if not title:
        raise HTTPException(400, "请填写危险标记名称")
    hazard = {
        "id": uuid4().hex,
        "title": title,
        "note": body.note.strip(),
        "lat": body.lat,
        "lon": body.lon,
        "created_at": now(),
    }
    append_limited("hazards", hazard, 200)
    return result(hazard=hazard)


@app.get("/api/hazards")
def list_hazards():
    with lock, database() as conn:
        return result(hazards=list(reversed(read_hazards(conn))))


initialize_storage()


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
