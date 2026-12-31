"""路线预习清单：只基于已入库的本地数据生成，不联网、不下安全结论。后端2 负责。"""
from __future__ import annotations


def build_checklist(route: dict) -> list[dict]:
    """route 为 storage.read_route 的结果（含 tracks/stations）。"""
    items: list[dict] = []
    tracks = route["tracks"]
    stations = route["stations"]
    items.append({
        "item": f"路线文件：{route['name']}（KML 条目 {route['kml_name']}）",
        "source": "导入归档",
    })
    items.append({
        "item": f"坐标系：上传声明 {route['coord_sys']}，入库统一 WGS84",
        "source": "坐标校验",
    })
    items.append({
        "item": f"轨迹 {len(tracks)} 条，共 {route['track_point_count']} 个轨迹点",
        "source": "KML 解析",
    })
    items.append({"item": f"站点 {len(stations)} 个", "source": "KML 解析"})
    if not stations:
        items.append({
            "item": "没有站点：地图上只有轨迹，需要补录站点或核对 KML",
            "source": "缺项",
        })
    if route["invalid_coordinate_count"]:
        items.append({
            "item": f"有 {route['invalid_coordinate_count']} 个坐标无效已丢弃，不参与上图",
            "source": "坐标校验",
        })
    if route["invalid_time_count"]:
        items.append({
            "item": f"有 {route['invalid_time_count']} 个时间字段无法解析，已按缺项处理",
            "source": "时间校验",
        })
    missing_stations = [s for s in stations if not s["time"]]
    if missing_stations:
        names = "、".join(s["name"] for s in missing_stations[:5])
        if len(missing_stations) > 5:
            names += "…"
        items.append({
            "item": f"无时间字段的站点 {len(missing_stations)} 个（{names}），待补录",
            "source": "时间校验",
        })
    missing_tracks = [t for t in tracks if not t["start_time"] and not t["end_time"]]
    if missing_tracks:
        items.append({
            "item": f"无时间字段的轨迹 {len(missing_tracks)} 条，待补录",
            "source": "时间校验",
        })
    short_tracks = [t for t in tracks if t["point_count"] < 2]
    if short_tracks:
        items.append({
            "item": f"有 {len(short_tracks)} 条轨迹不足 2 个点，不会绘制到地图",
            "source": "缺项",
        })
    items.append({
        "item": "预习清单由本地数据生成，未联网查询通行状态，不构成安全结论",
        "source": "本地",
    })
    return items
