"""数据库连接、表结构与锁。后端1 负责（迁移合并的总装点）。"""
from __future__ import annotations

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from threading import Lock

BASE = Path(__file__).resolve().parent
DB_PATH = BASE / "data" / "strataward.db"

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
        track_point_count INTEGER, invalid_coordinate_count INTEGER,
        coord_sys TEXT NOT NULL DEFAULT 'wgs84',
        original_path TEXT, original_sha256 TEXT, uploaded_at TEXT,
        invalid_time_count INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS tracks (
        id TEXT PRIMARY KEY, route_id TEXT, name TEXT, note TEXT,
        point_count INTEGER, points_json TEXT,
        start_time TEXT, end_time TEXT,
        time_status TEXT NOT NULL DEFAULT '无时间字段，待补录'
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS stations (
        id TEXT PRIMARY KEY, route_id TEXT, name TEXT, note TEXT,
        lat REAL, lon REAL, alt REAL,
        time TEXT, time_status TEXT NOT NULL DEFAULT '无时间字段，待补录',
        sort_order INTEGER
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
    """
    CREATE TABLE IF NOT EXISTS notebooks (
        id TEXT PRIMARY KEY, date TEXT, date_source TEXT NOT NULL,
        route_id TEXT, station_id TEXT, observation TEXT NOT NULL,
        reference_lat REAL, reference_lon REAL, reference_photo_ids_json TEXT NOT NULL,
        missing_fields_json TEXT NOT NULL, markdown TEXT NOT NULL,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS notebook_photos (
        notebook_id TEXT NOT NULL, photo_id TEXT NOT NULL,
        PRIMARY KEY (notebook_id, photo_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS tracks_route_id ON tracks (route_id)",
    "CREATE INDEX IF NOT EXISTS stations_route_id ON stations (route_id)",
    "CREATE INDEX IF NOT EXISTS chunks_doc_number ON chunks (doc_id, number)",
    "CREATE INDEX IF NOT EXISTS notebook_photos_photo_id ON notebook_photos (photo_id)",
    """
    CREATE TABLE IF NOT EXISTS route_queries (
        id TEXT PRIMARY KEY, route_id TEXT, query TEXT,
        sources_json TEXT, fetched_at TEXT
    )
    """,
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
