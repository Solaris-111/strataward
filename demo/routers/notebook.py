"""野簿记录与可编辑 Markdown。后端1 负责。"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Annotated, Any
from uuid import uuid4

from fastapi import APIRouter, Body, Depends, HTTPException, Request

from .. import db, storage, utils

router = APIRouter()
FIELDS = {
    "date": "日期", "route_id": "路线", "station_id": "站点",
    "photo_ids": "照片编号", "observation": "观察",
}


async def _payload(request: Request, body: Annotated[Any, Body()] = None):
    # 只有真正无请求体才走旧入口；JSON null 不是合法的记录。
    if body is None and not await request.body():
        return None
    if not isinstance(body, dict):
        raise HTTPException(400, "野簿请求体必须是 JSON 对象")
    return body


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _validate(data):
    unknown = data.keys() - FIELDS.keys() - {"date_source"}
    if unknown:
        raise HTTPException(400, f"不支持的野簿字段：{', '.join(sorted(unknown))}")
    entry_date = data.get("date")
    if entry_date is not None:
        try:
            if date.fromisoformat(entry_date).isoformat() != entry_date:
                raise ValueError
        except (TypeError, ValueError) as exc:
            raise HTTPException(400, "date 必须是有效的 YYYY-MM-DD 日期") from exc
    source = "manual" if entry_date else "unknown"
    if data.get("date_source", source) != source:
        raise HTTPException(400, "有日期时 date_source 应为 manual，无日期时应为 unknown")
    route_id, station_id = data.get("route_id"), data.get("station_id")
    for value in (route_id, station_id):
        if value is not None and not (isinstance(value, str) and value.strip()):
            raise HTTPException(400, "路线、站点编号必须是非空字符串或 null")
    if station_id and not route_id:
        raise HTTPException(400, "指定站点时必须同时指定路线")
    ids = data.get("photo_ids", [])
    if not isinstance(ids, list) or not all(isinstance(i, str) and i.strip() for i in ids):
        raise HTTPException(400, "photo_ids 必须是非空字符串组成的数组")
    observation = data.get("observation", "")
    if not isinstance(observation, str):
        raise HTTPException(400, "observation 必须是字符串")
    return {
        "date": entry_date, "date_source": source, "route_id": route_id,
        "station_id": station_id, "photo_ids": list(dict.fromkeys(ids)),
        "observation": observation if observation.strip() else "",
    }


def _gps(photo):
    # 兼容旧库中可能缺失或越界的坐标，只保留有效的 GPS。
    gps = photo["gps"]
    if not gps:
        return None
    lat, lon = gps["lat"], gps["lon"]
    if not isinstance(lat, (float, int)) or not isinstance(lon, (float, int)):
        return None
    return gps if -90 <= lat <= 90 and -180 <= lon <= 180 else None


def _reference(photos):
    located = [p for p in photos if _gps(p) is not None]
    if len(located) < 2:
        return None, "有效 GPS 照片不足两张"
    if any(p["gps"] != located[0]["gps"] for p in located[1:]):
        return None, "关联照片的 GPS 坐标不一致"
    return {**located[0]["gps"], "source_photo_ids": [p["id"] for p in located]}, None


def _markdown(record, photos, route, station, summary, reason):
    def identity(item):
        return f"{item['name']}（编号：{item['id']}）" if item else "待补录"

    lines = [
        f"# 野外地质野簿｜{utils.LABEL}", "",
        f"- 记录编号：{record['id']}",
        f"- 日期：{record['date'] or '待补录'}（来源：{'人工填写' if record['date'] else '未知'}）",
        f"- 路线：{identity(route)}", f"- 站点：{identity(station)}",
        "", "## 观察", record["observation"] or "待补录", "", "## 照片记录",
    ]
    for photo in photos:
        gps = _gps(photo)
        position = f"纬度 {gps['lat']}，经度 {gps['lon']}" if gps else "无可用 GPS，待补录"
        lines.append(f"- {identity(photo)}：{position}")
    if not photos:
        lines.append("- 待补录")
    lines.extend(["", "## 参考坐标（照片 GPS，非站点实测坐标）"])
    ref = record["reference_coordinate"]
    if ref:
        lines.append(
            f"纬度 {ref['lat']}，经度 {ref['lon']}；"
            f"来源照片编号：{', '.join(ref['source_photo_ids'])}"
        )
    else:
        lines.append(f"待补录：{reason}。")
    if summary:
        lines.extend(["", "## 路线与站点（导入摘要，未自动关联）"])
        for item in summary:
            lines.append(
                f"- {identity(item)}：{len(item['tracks'])} 条轨迹，"
                f"{item['track_point_count']} 个轨迹点，{len(item['stations'])} 个站点"
            )
            for point in item["stations"]:
                alt = f"，KML 高程值 {point['alt']:g}" if point["alt"] is not None else ""
                lines.append(f"  - {identity(point)}：KML 纬度 {point['lat']}，经度 {point['lon']}{alt}")
    lines.extend(["", "## 待补录"])
    if record["missing_fields"]:
        lines.append("、".join(FIELDS[field] for field in record["missing_fields"]))
    lines.append("岩性、产状、露头描述及照片方向如未提供，请按现场记录人工补录。")
    return "\n".join(lines)


def _create(conn, payload):
    photos = {p["id"]: p for p in storage.read_photos(conn)}
    summary = []
    if payload is None:
        summary = storage.read_routes(conn, include_points=False)
        if not photos or not summary:
            raise HTTPException(400, "请先上传至少一张照片并导入一个路线文件")
        payload = {"photo_ids": list(photos)}
    record = _validate(payload)
    try:
        selected = [photos[photo_id] for photo_id in record["photo_ids"]]
    except KeyError as exc:
        raise HTTPException(404, "照片不存在") from exc
    route = station = None
    if record["route_id"]:
        route = conn.execute(
            "SELECT id, name FROM routes WHERE id = ?", (record["route_id"],)
        ).fetchone()
        if route is None:
            raise HTTPException(404, "路线不存在")
    if record["station_id"]:
        station = conn.execute(
            "SELECT id, route_id, name FROM stations WHERE id = ?", (record["station_id"],)
        ).fetchone()
        if station is None:
            raise HTTPException(404, "站点不存在")
        if station["route_id"] != record["route_id"]:
            raise HTTPException(400, "站点不属于指定路线")
    now = _now()
    reference, reason = _reference(selected)
    record.update(
        id=uuid4().hex, created_at=now, updated_at=now,
        reference_coordinate=reference,
        missing_fields=[key for key in FIELDS if not record[key]],
    )
    record["markdown"] = _markdown(record, selected, route, station, summary, reason)
    storage.insert_notebook(conn, record)
    return record


def _edit(conn, payload):
    if payload.keys() != {"record_id", "markdown"} or not all(
        isinstance(value, str) and value.strip() for value in payload.values()
    ):
        raise HTTPException(400, "编辑仅接受 record_id 和 markdown 两个非空字符串")
    record_id = payload["record_id"]
    updated = conn.execute(
        "UPDATE notebooks SET markdown = ?, updated_at = ? WHERE id = ?",
        (payload["markdown"], _now(), record_id),
    )
    if not updated.rowcount:
        raise HTTPException(404, "野簿记录不存在")
    return storage.read_notebooks(conn, record_id)[0]


@router.post("/api/notebook")
def generate_notebook(payload: Annotated[dict | None, Depends(_payload)] = None):
    with db.lock, db.database(write=True) as conn:
        if payload is not None and ("record_id" in payload or "markdown" in payload):
            record = _edit(conn, payload)
        else:
            record = _create(conn, payload)
        conn.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES ('notebook', ?)",
            (record["markdown"],),
        )
    return utils.result(notebook=record["markdown"], record=record)
