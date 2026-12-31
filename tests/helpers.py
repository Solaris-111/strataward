"""KML 构造与上传辅助。"""
from __future__ import annotations

KML_HEAD = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<kml xmlns="http://www.opengis.net/kml/2.2" '
    'xmlns:gx="http://www.google.com/kml/ext/2.2"><Document>'
)
KML_TAIL = "</Document></kml>"


def kml(inner: str) -> str:
    return KML_HEAD + inner + KML_TAIL


def placemark(name: str = "", geometry: str = "", extra: str = "", description: str | None = None) -> str:
    parts = ["<Placemark>"]
    if name:
        parts.append(f"<name>{name}</name>")
    if description is not None:
        parts.append(f"<description>{description}</description>")
    if extra:
        parts.append(extra)
    parts.append(geometry)
    parts.append("</Placemark>")
    return "".join(parts)


def point(lon, lat, alt=None, name: str = "", extra: str = "", description: str | None = None) -> str:
    coords = f"{lon},{lat}" if alt is None else f"{lon},{lat},{alt}"
    return placemark(name, f"<Point><coordinates>{coords}</coordinates></Point>", extra, description)


def line(coords: str, name: str = "", extra: str = "", description: str | None = None) -> str:
    return placemark(name, f"<LineString><coordinates>{coords}</coordinates></LineString>", extra, description)


def gx_track(whens: list[str], coords: list[str], name: str = "", extra: str = "") -> str:
    w = "".join(f"<when>{value}</when>" for value in whens)
    c = "".join(f"<gx:coord>{value}</gx:coord>" for value in coords)
    return placemark(name, f"<gx:Track>{w}{c}</gx:Track>", extra)


def upload_route(client, content, name: str = "route.kml", coord_sys: str | None = None):
    payload = content.encode("utf-8") if isinstance(content, str) else content
    form = {"coord_sys": coord_sys} if coord_sys is not None else None
    return client.post(
        "/api/routes",
        files={"file": (name, payload, "application/octet-stream")},
        data=form,
    )


def upload_sample(client, name: str = "sample.kml"):
    response = upload_route(client, client.get("/samples/sample.kml").content, name)
    assert response.status_code == 200, response.text
    return response.json()["route"]
