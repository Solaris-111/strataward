"""路线：奥维 KML/KMZ 导入。后端2 负责。"""
from __future__ import annotations

from uuid import uuid4

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import Response

from .. import db, storage, utils
from ..kml import SAMPLE_KML, parse_route, unpack_kml
from ..map_utils import route_summary

router = APIRouter()


@router.post("/api/routes")
async def upload_route(file: UploadFile = File(...)):
    name = utils.clean_name(file.filename, "route")
    data = await utils.read_upload(file, 8 * utils.MB)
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
    with db.lock, db.database(write=True) as conn:
        if conn.execute("SELECT COUNT(*) FROM routes").fetchone()[0] >= 10:
            raise HTTPException(409, "最多导入 10 个路线文件，请重启服务清空")
        storage.insert_route(conn, route)
    return utils.result(route=route_summary(route))


@router.get("/api/routes/{route_id}")
def get_route(route_id: str):
    with db.lock, db.database() as conn:
        route = conn.execute("SELECT id FROM routes WHERE id = ?", (route_id,)).fetchone()
        tracks = storage.read_tracks(conn, route_id) if route is not None else None
    if route is None:
        raise HTTPException(404, "路线不存在")
    return utils.result(tracks=tracks)


@router.get("/samples/sample.kml", include_in_schema=False)
def sample_kml():
    return Response(SAMPLE_KML, media_type="application/vnd.google-earth.kml+xml")
