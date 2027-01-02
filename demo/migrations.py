"""数据库版本化迁移。后端2 负责路线数据契约所需的迁移片段，后端1 合并总装。

用法：``initialize_storage`` 在建表后调用 ``apply(conn)``。
- ``PRAGMA user_version`` 记录已应用的版本；
- 每次升级只追加新版本函数，不修改已发布版本；
- 新库（CREATE TABLE 已含新列）也会走过同一函数：缺列才 ALTER，保证新旧库收敛到同一结构。
"""
from __future__ import annotations

LATEST_VERSION = 1

_ROUTE_COLUMNS = {
    "routes": (
        ("coord_sys", "TEXT NOT NULL DEFAULT 'wgs84'"),
        ("original_path", "TEXT"),
        ("original_sha256", "TEXT"),
        ("uploaded_at", "TEXT"),
        ("invalid_time_count", "INTEGER NOT NULL DEFAULT 0"),
    ),
    "tracks": (
        ("start_time", "TEXT"),
        ("end_time", "TEXT"),
        ("time_status", "TEXT NOT NULL DEFAULT '无时间字段，待补录'"),
    ),
    "stations": (
        ("time", "TEXT"),
        ("time_status", "TEXT NOT NULL DEFAULT '无时间字段，待补录'"),
        ("sort_order", "INTEGER"),
    ),
}

ROUTE_QUERIES_DDL = """
    CREATE TABLE IF NOT EXISTS route_queries (
        id TEXT PRIMARY KEY, route_id TEXT, query TEXT,
        sources_json TEXT, fetched_at TEXT
    )
"""


def _columns(conn, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _migrate_to_1(conn) -> None:
    """v1：路线归档/坐标声明/时间字段/站点排序 + 公开查询缓存表。"""
    for table, columns in _ROUTE_COLUMNS.items():
        existing = _columns(conn, table)
        for name, ddl in columns:
            if name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")
    # 旧库站点没有排序值：按导入顺序（rowid）回填，避免前端顺序漂移。
    conn.execute("UPDATE stations SET sort_order = rowid WHERE sort_order IS NULL")
    conn.execute(ROUTE_QUERIES_DDL)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS stations_route_sort ON stations (route_id, sort_order)"
    )


def apply(conn) -> int:
    """把连接上的数据库升级到最新版本，返回最终版本号。幂等。"""
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version < 1:
        _migrate_to_1(conn)
    if version < LATEST_VERSION:
        conn.execute(f"PRAGMA user_version = {LATEST_VERSION}")
        version = LATEST_VERSION
    return version
