"""地图数据组装工具。共享。"""
from __future__ import annotations

from .utils import LABEL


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


def route_summary(route):
    return {
        **route,
        "tracks": [
            {key: value for key, value in track.items() if key != "points"}
            for track in route["tracks"]
        ],
    }
