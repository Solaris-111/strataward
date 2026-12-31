#!/usr/bin/env python3
"""StrataWard 部署后冒烟脚本（只用标准库，不依赖 requests/pytest）。

用法：
    python scripts/smoke.py http://127.0.0.1:8000            # 走主线四步
    # 重启服务后：
    python scripts/smoke.py http://127.0.0.1:8000 --verify   # 验证重启后数据仍可回读

主线四步（对应 README / 部署手册）：
    1. 导入示例 KML → 地图有轨迹与站点；
    2. 上传带 GPS 示例照片 → 照片上图；
    3. 生成野簿 → /api/state 可回读；
    4. 上传资料并问答 → 返回引用。
--verify 复查：路线/照片/野簿/资料在重启后仍存在，地图有图层，问答仍带引用。

注意：示例数据非真实实测；脚本会在目标实例写入演示数据。
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
import uuid

TIMEOUT = 15


class SmokeFailure(Exception):
    pass


def http_request(method, url, body=None, headers=None, timeout=TIMEOUT):
    request = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def request_json(method, url, payload=None, expect=(200,)):
    body = None
    headers = {}
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    status, raw = http_request(method, url, body, headers)
    if status not in expect:
        raise SmokeFailure(f"{method} {url} → HTTP {status}: {raw[:300]!r}")
    return json.loads(raw.decode("utf-8"))


def upload(base, path, filename, content, content_type="application/octet-stream", expect=(200, 201)):
    boundary = "----strataward" + uuid.uuid4().hex
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n"
    ).encode("utf-8") + content + f"\r\n--{boundary}--\r\n".encode("utf-8")
    status, raw = http_request(
        "POST", base + path, body,
        {"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    if status not in expect:
        raise SmokeFailure(f"POST {path} → HTTP {status}: {raw[:300]!r}")
    return json.loads(raw.decode("utf-8"))


def check_map_layers(base, route_id, photo_id=None):
    status, raw = http_request("GET", base + "/api/map-data")
    if status != 200:
        raise SmokeFailure(f"GET /api/map-data → HTTP {status}: {raw[:300]!r}")
    collection = json.loads(raw.decode("utf-8"))
    if collection.get("type") != "FeatureCollection":
        raise SmokeFailure("map-data 不是 FeatureCollection")
    features = collection["features"]
    # 只认本次路线 id 生成的 feature（id 形如 route-<route_id>-<i> / station-<route_id>-<i>），
    # 防止旧数据已存在时地图检查误通过。
    route_feature_prefix = f"route-{route_id}-"
    station_feature_prefix = f"station-{route_id}-"
    route_features = [
        f for f in features
        if f.get("id", "").startswith(route_feature_prefix)
        and f["properties"].get("type") == "route"
        and f["properties"].get("track_id")
    ]
    station_features = [
        f for f in features
        if f.get("id", "").startswith(station_feature_prefix)
        and f["properties"].get("type") == "station"
        and f["properties"].get("station_id")
    ]
    if not route_features or not station_features:
        raise SmokeFailure(f"map-data 缺少路线 {route_id[:8]}… 的轨迹或站点图层")
    if photo_id is not None:
        photo_features = [f for f in features if f.get("id") == f"photo-{photo_id}"]
        if not photo_features:
            raise SmokeFailure(f"map-data 缺少照片 {photo_id} 的图层")
    return len(features)


def check_documents_and_ask(base):
    documents = request_json("GET", base + "/api/documents")["documents"]
    answer = request_json("POST", base + "/api/ask", {"question": "落石记录要注意什么？"})
    citations = answer.get("citations") or []
    if not answer.get("answer"):
        raise SmokeFailure("问答 answer 为空")
    if not citations:
        raise SmokeFailure("问答没有返回引用")
    for citation in citations:
        if not {"ref", "doc_id", "title", "chunk", "excerpt"} <= set(citation):
            raise SmokeFailure(f"引用字段不完整：{citation}")
    return len(documents), len(citations)


def run_main(base):
    results = []

    # 1. 导入 KML → 地图有轨迹与站点
    status, kml_bytes = http_request("GET", base + "/samples/sample.kml")
    if status != 200:
        raise SmokeFailure(f"GET /samples/sample.kml → HTTP {status}")
    route = upload(base, "/api/routes", "smoke-sample.kml", kml_bytes)["route"]
    feature_count = check_map_layers(base, route["id"])
    results.append(f"1. 导入路线 {route['id'][:8]}…（轨迹点 {route['track_point_count']}，地图要素 {feature_count}）")

    # 2. 上传带 GPS 示例照片 → 照片上图
    status, jpg_bytes = http_request("GET", base + "/samples/sample.jpg")
    if status != 200:
        raise SmokeFailure(f"GET /samples/sample.jpg → HTTP {status}")
    photo = upload(base, "/api/photos", "smoke-sample.jpg", jpg_bytes, "image/jpeg")["photo"]
    if photo.get("gps") is None:
        raise SmokeFailure("示例照片没有解析出 GPS")
    check_map_layers(base, route["id"], photo["id"])
    results.append(f"2. 上传照片 {photo['id'][:8]}…（GPS {photo['gps']['lat']:.4f}, {photo['gps']['lon']:.4f} 已上图）")

    # 3. 生成野簿 → /api/state 可回读
    notebook = request_json("POST", base + "/api/notebook")["notebook"]
    state = request_json("GET", base + "/api/state")
    if state.get("notebook") != notebook:
        raise SmokeFailure("/api/state 未返回刚生成的野簿")
    if not state.get("routes") or not state.get("photos"):
        raise SmokeFailure("/api/state 缺少路线或照片")
    results.append(f"3. 野簿已生成并写入 meta（{len(notebook)} 字符）")

    # 4. 上传资料并问答 → 返回引用
    doc_text = ("冒烟资料（示例数据非真实实测）\n\n"
                "落石路段记录应写明位置、范围与观察时间，并标注需要人工复核。\n")
    upload(base, "/api/documents", "smoke-note.md", doc_text.encode("utf-8"), "text/markdown")
    doc_count, citation_count = check_documents_and_ask(base)
    results.append(f"4. 资料入库（当前 {doc_count} 份）并问答成功（{citation_count} 条引用）")

    for line in results:
        print("PASS", line)


def run_verify(base):
    state = request_json("GET", base + "/api/state")
    if not state.get("routes"):
        raise SmokeFailure("重启后 /api/state 没有路线")
    if not state.get("photos"):
        raise SmokeFailure("重启后 /api/state 没有照片")
    if not state.get("notebook"):
        raise SmokeFailure("重启后 /api/state 没有野簿")
    route_id = state["routes"][0]["id"]
    detail = request_json("GET", f"{base}/api/routes/{route_id}")
    if not detail["tracks"] or not detail["tracks"][0].get("points"):
        raise SmokeFailure("重启后路线轨迹点不可读")
    photo_id = state["photos"][0]["id"]
    feature_count = check_map_layers(base, route_id, photo_id)
    doc_count, citation_count = check_documents_and_ask(base)
    print(f"PASS 重启后回读：路线 {len(state['routes'])} 条、照片 {len(state['photos'])} 张、"
          f"野簿 {len(state['notebook'])} 字符、资料 {doc_count} 份、地图要素 {feature_count} 个、"
          f"问答引用 {citation_count} 条")


def main(argv=None):
    parser = argparse.ArgumentParser(description="StrataWard 部署后冒烟脚本")
    parser.add_argument("base_url", nargs="?", default="http://127.0.0.1:8000")
    parser.add_argument("--verify", action="store_true", help="只验证重启后数据回读")
    args = parser.parse_args(argv)
    base = args.base_url.rstrip("/")
    try:
        if args.verify:
            run_verify(base)
        else:
            run_main(base)
    except SmokeFailure as exc:
        print(f"FAIL {exc}", file=sys.stderr)
        return 1
    except (urllib.error.URLError, OSError, json.JSONDecodeError) as exc:
        print(f"FAIL 无法访问 {base} 或响应不是 JSON：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
