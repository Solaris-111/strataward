"""StrataWard 主入口：总装 routers 与聚合接口。后端1 负责。"""
from __future__ import annotations

import uvicorn
from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse

from . import db, storage, utils
from .map_utils import lnglat, map_feature, route_summary
from .routers import hazards, notebook, photos, rag, routes

app = FastAPI(title="StrataWard 野外地质工作台")

app.include_router(photos.router)
app.include_router(routes.router)
app.include_router(notebook.router)
app.include_router(rag.router)
app.include_router(hazards.router)


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(db.BASE / "static" / "index.html")


@app.get("/api/state")
def get_state():
    with db.lock, db.database() as conn:
        notebook = conn.execute("SELECT value FROM meta WHERE key = 'notebook'").fetchone()
        return utils.result(
            photos=storage.read_photos(conn),
            routes=[route_summary(route) for route in storage.read_routes(conn, include_points=False)],
            notebook=notebook["value"] if notebook is not None else None,
            notebook_records=storage.read_notebooks(conn),
        )


@app.get("/api/map-data", response_class=JSONResponse)
def get_map_data():
    # 在锁内取一致快照，锁外再组装大轨迹；站点/轨迹编辑后下次刷新即反映新状态。
    with db.lock, db.database() as conn:
        routes = storage.read_routes(conn)
        photos = storage.read_photos(conn)
        hazards = storage.read_hazards(conn)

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
                track_id=track["id"],
                start_time=track["start_time"], end_time=track["end_time"],
            ))
        for i, station in enumerate(route["stations"]):
            features.append(map_feature(
                f"station-{route['id']}-{i}", "Point", lnglat(station),
                "station", station["name"], station["note"],
                source=route["name"], altitude=station["alt"],
                station_id=station["id"], time=station["time"],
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


storage.initialize_storage()


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
