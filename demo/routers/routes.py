"""路线：奥维 KML/KMZ 导入、归档、编辑与预习。后端2 负责。"""
from __future__ import annotations

import hashlib
import json
import os
from uuid import uuid4

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from .. import coords, db, preview, route_query, storage, utils
from ..kml import SAMPLE_KML, parse_route, unpack_kml
from ..map_utils import route_summary
from ..times import station_time

router = APIRouter()

MAX_ROUTES = 10
MAX_STATIONS_PER_ROUTE = 500


def _route_or_404(conn, route_id):
    route = storage.read_route(conn, route_id, include_points=False)
    if route is None:
        raise HTTPException(404, "路线不存在")
    return route


def _discard_file(path):
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def _remove_archive(relative):
    """删除归档文件，并在目录为空时清掉 routes/<id>/，不覆盖原始异常。"""
    target = db.DB_PATH.parent / relative
    _discard_file(target)
    try:
        target.parent.rmdir()
    except OSError:
        pass


def _archive_original(route_id, data, name):
    """归档上传原件（KML/KMZ 原样保存，KMZ 不解压落盘）。返回 (data 目录相对路径, sha256)。"""
    extension = ".kmz" if name.lower().endswith(".kmz") else ".kml"
    relative = f"routes/{route_id}/original{extension}"
    target = db.DB_PATH.parent / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
    try:
        temp.write_bytes(data)
        os.replace(temp, target)
    except Exception:
        # 写盘失败时清理临时文件与半成品，避免留下无 DB 记录的孤儿原件。
        _discard_file(temp)
        _discard_file(target)
        try:
            target.parent.rmdir()
        except OSError:
            pass
        raise
    return relative, hashlib.sha256(data).hexdigest()


# ---- 导入 / 读取 ----------------------------------------------------------

@router.post("/api/routes")
async def upload_route(file: UploadFile = File(...), coord_sys: str = Form("wgs84")):
    name = utils.clean_name(file.filename, "route")
    try:
        source_crs = coords.normalize_source(coord_sys)
        coords.validate_source(source_crs)
    except coords.CoordError as exc:
        raise HTTPException(400, str(exc)) from exc
    data = await utils.read_upload(file, 8 * utils.MB)
    xml, entry_name = unpack_kml(data, name)
    tracks, stations, invalid, invalid_time = parse_route(xml, source_crs)

    route_id = uuid4().hex
    route = {
        "id": route_id,
        "name": name,
        "kml_name": entry_name,
        "track_point_count": sum(track["point_count"] for track in tracks),
        "tracks": tracks,
        "stations": stations,
        "invalid_coordinate_count": invalid,
        "invalid_time_count": invalid_time,
        "coord_sys": source_crs,
        "uploaded_at": utils.now(),
        "original_path": None,
        "original_sha256": None,
    }
    with db.lock, db.database(write=True) as conn:
        if conn.execute("SELECT COUNT(*) FROM routes").fetchone()[0] >= MAX_ROUTES:
            raise HTTPException(
                409,
                f"最多导入 {MAX_ROUTES} 个路线文件，已达上限；如需重置请备份后清理运行数据库 demo/data/strataward.db",
            )
        route["original_path"], route["original_sha256"] = _archive_original(route_id, data, name)
        try:
            storage.insert_route(conn, route)
        except Exception:
            _remove_archive(route["original_path"])
            raise
        summary = storage.read_route(conn, route_id, include_points=False)
    return utils.result(route=route_summary(summary))


@router.get("/api/routes/{route_id}")
def get_route(route_id: str):
    with db.lock, db.database() as conn:
        route = storage.read_route(conn, route_id, include_points=True)
    if route is None:
        raise HTTPException(404, "路线不存在")
    return utils.result(
        route=route_summary(route),
        tracks=route["tracks"],
        stations=route["stations"],
    )


@router.get("/samples/sample.kml", include_in_schema=False)
def sample_kml():
    return Response(SAMPLE_KML, media_type="application/vnd.google-earth.kml+xml")


@router.get("/api/routes/{route_id}/archive")
def download_route_archive(route_id: str):
    """下载导入时归档的原件（KML/KMZ），响应头带 SHA-256 供完整性核对。"""
    with db.lock, db.database() as conn:
        row = conn.execute(
            "SELECT original_path, original_sha256 FROM routes WHERE id = ?", (route_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(404, "路线不存在")
    if not row["original_path"]:
        raise HTTPException(404, "该路线没有归档原件")
    archive_root = (db.DB_PATH.parent / "routes").resolve()
    target = (db.DB_PATH.parent / row["original_path"]).resolve()
    # 归档路径来自数据库，仍做根目录约束，防止被改写的记录读取 data/routes 之外的文件。
    if not target.is_relative_to(archive_root) or not target.is_file():
        raise HTTPException(404, "路线归档原件不存在")
    suffix = ".kmz" if target.suffix.lower() == ".kmz" else ".kml"
    media_type = (
        "application/vnd.google-earth.kmz"
        if suffix == ".kmz"
        else "application/vnd.google-earth.kml+xml"
    )
    headers = {"X-Content-SHA256": row["original_sha256"]} if row["original_sha256"] else {}
    return FileResponse(target, media_type=media_type, filename=f"original{suffix}", headers=headers)


@router.delete("/api/routes/{route_id}")
def delete_route(route_id: str):
    """删除路线及其轨迹/站点/查询缓存，并在提交后清理归档原件目录。"""
    with db.lock, db.database(write=True) as conn:
        row = conn.execute(
            "SELECT original_path FROM routes WHERE id = ?", (route_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(404, "路线不存在")
        storage.delete_route(conn, route_id)
    if row["original_path"]:
        _remove_archive(row["original_path"])
    return utils.result(deleted_route_id=route_id)


# ---- 站点与轨迹编辑（补录 / 改备注 / 调顺序） ------------------------------

class StationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    note: str = Field(default="", max_length=500)
    lon: float = Field(ge=-180, le=180, allow_inf_nan=False)
    lat: float = Field(ge=-90, le=90, allow_inf_nan=False)
    alt: float | None = Field(default=None, allow_inf_nan=False)
    time: str | None = Field(default=None, max_length=64)


class StationPatch(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    note: str | None = Field(default=None, max_length=500)
    lon: float | None = Field(default=None, ge=-180, le=180, allow_inf_nan=False)
    lat: float | None = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    alt: float | None = Field(default=None, allow_inf_nan=False)
    time: str | None = Field(default=None, max_length=64)


class StationOrder(BaseModel):
    station_ids: list[str]


class TrackPatch(BaseModel):
    name: str | None = Field(default=None, max_length=160)
    note: str | None = Field(default=None, max_length=500)


def _parse_time_or_400(value):
    try:
        return station_time(value)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/api/routes/{route_id}/stations", status_code=201)
def add_station(route_id: str, body: StationCreate):
    name = body.name.strip()
    if not name:
        raise HTTPException(400, "请填写站点名称")
    time_value, time_status = _parse_time_or_400(body.time)
    with db.lock, db.database(write=True) as conn:
        _route_or_404(conn, route_id)
        count = conn.execute(
            "SELECT COUNT(*) FROM stations WHERE route_id = ?", (route_id,)
        ).fetchone()[0]
        if count >= MAX_STATIONS_PER_ROUTE:
            raise HTTPException(409, f"该路线最多 {MAX_STATIONS_PER_ROUTE} 个站点，已达上限")
        next_order = conn.execute(
            "SELECT COALESCE(MAX(sort_order), 0) + 1 FROM stations WHERE route_id = ?",
            (route_id,),
        ).fetchone()[0]
        station = {
            "id": uuid4().hex,
            "name": name,
            "note": body.note.strip(),
            "lon": body.lon,
            "lat": body.lat,
            "alt": body.alt,
            "time": time_value,
            "time_status": time_status,
            "sort_order": next_order,
        }
        storage.insert_station(conn, route_id, station)
        saved = storage.read_station(conn, route_id, station["id"])
    return utils.result(station=saved)


@router.patch("/api/routes/{route_id}/stations/{station_id}")
def patch_station(route_id: str, station_id: str, body: StationPatch):
    provided = body.model_fields_set
    if not provided:
        raise HTTPException(400, "没有可更新的字段")
    updates = {}
    if "name" in provided:
        if body.name is None or not body.name.strip():
            raise HTTPException(400, "站点名称不能为空")
        updates["name"] = body.name.strip()
    if "note" in provided:
        updates["note"] = (body.note or "").strip()
    for field in ("lon", "lat"):
        if field in provided:
            if getattr(body, field) is None:
                raise HTTPException(400, "经纬度不能为空")
            updates[field] = getattr(body, field)
    if "alt" in provided:
        updates["alt"] = body.alt
    if "time" in provided:
        updates["time"], updates["time_status"] = _parse_time_or_400(body.time)

    with db.lock, db.database(write=True) as conn:
        _route_or_404(conn, route_id)
        if storage.read_station(conn, route_id, station_id) is None:
            raise HTTPException(404, "站点不存在")
        storage.update_station(conn, station_id, updates)
        saved = storage.read_station(conn, route_id, station_id)
    return utils.result(station=saved)


@router.delete("/api/routes/{route_id}/stations/{station_id}")
def delete_station(route_id: str, station_id: str):
    with db.lock, db.database(write=True) as conn:
        _route_or_404(conn, route_id)
        if storage.read_station(conn, route_id, station_id) is None:
            raise HTTPException(404, "站点不存在")
        storage.delete_station(conn, station_id)
    return utils.result(deleted_station_id=station_id)


@router.put("/api/routes/{route_id}/stations/order")
def reorder_stations(route_id: str, body: StationOrder):
    with db.lock, db.database(write=True) as conn:
        route = _route_or_404(conn, route_id)
        existing = [station["id"] for station in route["stations"]]
        if len(body.station_ids) != len(existing) or set(body.station_ids) != set(existing):
            raise HTTPException(400, "station_ids 必须是该路线全部站点 id 的一个排列")
        storage.reorder_stations(conn, route_id, body.station_ids)
        stations = storage.read_stations(conn, route_id)
    return utils.result(stations=stations)


@router.patch("/api/routes/{route_id}/tracks/{track_id}")
def patch_track(route_id: str, track_id: str, body: TrackPatch):
    provided = body.model_fields_set
    if not provided:
        raise HTTPException(400, "没有可更新的字段")
    updates = {}
    if "name" in provided:
        if body.name is None or not body.name.strip():
            raise HTTPException(400, "轨迹名称不能为空")
        updates["name"] = body.name.strip()
    if "note" in provided:
        updates["note"] = (body.note or "").strip()
    with db.lock, db.database(write=True) as conn:
        _route_or_404(conn, route_id)
        exists = conn.execute(
            "SELECT 1 FROM tracks WHERE id = ? AND route_id = ?", (track_id, route_id)
        ).fetchone()
        if exists is None:
            raise HTTPException(404, "轨迹不存在")
        storage.update_track(conn, track_id, updates)
        track = next(
            item for item in storage.read_tracks(conn, route_id, include_points=False)
            if item["id"] == track_id
        )
    return utils.result(track=track)


# ---- 路线预习（本地清单 + 可选公开查询） -----------------------------------

@router.get("/api/routes/{route_id}/preview")
def preview_route(route_id: str):
    with db.lock, db.database() as conn:
        # 预习清单只用轨迹摘要（点数/时间/状态），不反序列化 5 万个轨迹点。
        route = storage.read_route(conn, route_id, include_points=False)
    if route is None:
        raise HTTPException(404, "路线不存在")
    return utils.result(
        route_id=route_id,
        generated_at=utils.now(),
        checklist=preview.build_checklist(route),
    )


class RouteQuery(BaseModel):
    query: str = Field(min_length=1, max_length=120)
    route_id: str = Field(min_length=1, max_length=64)


@router.post("/api/routes/query")
def query_route(body: RouteQuery):
    query = body.query.strip()
    if not query:
        raise HTTPException(400, "查询词不能为空")
    with db.lock, db.database() as conn:
        _route_or_404(conn, body.route_id)
        cached = conn.execute(
            "SELECT sources_json, fetched_at FROM route_queries "
            "WHERE route_id = ? AND query = ? ORDER BY rowid DESC LIMIT 1",
            (body.route_id, query),
        ).fetchone()
    cached_sources = json.loads(cached["sources_json"]) if cached is not None else None

    endpoint = os.environ.get("STRATAWARD_QUERY_ENDPOINT", "").strip()
    endpoint_configured = route_query.is_http_url(endpoint)
    if endpoint_configured:
        try:
            sources = route_query.fetch_public_sources(query, endpoint)
        except Exception:
            sources = None
        if sources is not None:
            fetched_at = utils.now()
            with db.lock, db.database(write=True) as conn:
                conn.execute(
                    "DELETE FROM route_queries WHERE route_id = ? AND query = ?",
                    (body.route_id, query),
                )
                conn.execute(
                    "INSERT INTO route_queries (id, route_id, query, sources_json, fetched_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (uuid4().hex, body.route_id, query,
                     json.dumps(sources, ensure_ascii=False), fetched_at),
                )
            return utils.result(status="online", sources=sources, cached_at=fetched_at)

    if cached is not None:
        return utils.result(
            status="offline",
            sources=cached_sources,
            cached_at=cached["fetched_at"],
            message=f"公开查询源不可达，以下为 {cached['fetched_at']} 的缓存结果，不代表当前通行状态。",
        )
    if endpoint_configured:
        message = "公开查询源不可达，且没有该查询的缓存结果。"
    else:
        message = "未配置公开查询源（STRATAWARD_QUERY_ENDPOINT），当前为离线模式，没有可用的查询缓存。"
    return utils.result(status="offline", sources=[], cached_at=None, message=message)
