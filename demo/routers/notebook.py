"""野簿生成。后端1 负责。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from .. import db, storage, utils

router = APIRouter()


@router.post("/api/notebook")
def generate_notebook():
    with db.lock, db.database(write=True) as conn:
        photos = storage.read_photos(conn)
        routes = storage.read_routes(conn, include_points=False)
        if not photos or not routes:
            raise HTTPException(400, "请先上传至少一张照片并导入一个路线文件")

        lines = [
            f"# 野外地质野簿｜{utils.LABEL}",
            f"生成时间（UTC）：{utils.now()}",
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

    return utils.result(notebook=notebook)
