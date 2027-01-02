"""KML/KMZ 解析器单元测试（时间、几何、坐标转换、边界与错误码）。"""
from __future__ import annotations

import io
import zipfile

import pytest
from fastapi import HTTPException

from demo import coords
from demo import kml as kml_mod
from demo.kml import parse_route, unpack_kml
from demo.times import TIME_INVALID, TIME_OK

from tests.helpers import gx_track, kml, line, placemark, point

MB = 1024 * 1024


def parse(text, coord_sys="wgs84"):
    return parse_route(text.encode("utf-8"), coord_sys)


def test_sample_kml_baseline():
    tracks, stations, invalid, invalid_time = parse(kml_mod.SAMPLE_KML)
    assert len(tracks) == 1 and tracks[0]["point_count"] == 3
    assert tracks[0]["name"] == "示例路线 T-01"
    assert tracks[0]["start_time"] is None and tracks[0]["end_time"] is None
    assert tracks[0]["time_status"] == "无时间字段，待补录"
    assert tracks[0]["points"][0] == {"lon": 110.12, "lat": 34.25, "alt": 100.0, "time": None}
    assert [s["name"] for s in stations] == ["示例站点 S-01", "示例站点 S-02"]
    assert all(s["time"] is None and s["time_status"] == "无时间字段，待补录" for s in stations)
    assert invalid == 0 and invalid_time == 0


def test_station_timestamp_parsed_and_keeps_offset():
    xml = kml(point(110.12, 34.25, 100, name="S1",
                    extra="<TimeStamp><when>2026-12-28T09:00:00+08:00</when></TimeStamp>"))
    _, stations, invalid, invalid_time = parse(xml)
    assert invalid == 0 and invalid_time == 0
    assert stations[0]["time"] == "2026-12-28T09:00:00+08:00"
    assert stations[0]["time_status"] == TIME_OK


def test_station_timestamp_utc_z_is_normalized():
    xml = kml(point(110.12, 34.25, name="S1",
                    extra="<TimeStamp><when>2026-12-28T01:00:00Z</when></TimeStamp>"))
    _, stations, _, _ = parse(xml)
    assert stations[0]["time"] == "2026-12-28T01:00:00+00:00"


def test_station_timespan_begin_then_end_fallback():
    begin_xml = kml(point(110.12, 34.25, name="S1",
                          extra="<TimeSpan><begin>2026-12-28T08:00:00+08:00</begin>"
                                "<end>2026-12-28T10:00:00+08:00</end></TimeSpan>"))
    _, stations, _, _ = parse(begin_xml)
    assert stations[0]["time"] == "2026-12-28T08:00:00+08:00"
    assert stations[0]["time_status"] == TIME_OK

    end_only = kml(point(110.12, 34.25, name="S1",
                         extra="<TimeSpan><end>2026-12-28T10:00:00+08:00</end></TimeSpan>"))
    _, stations, _, _ = parse(end_only)
    assert stations[0]["time"] == "2026-12-28T10:00:00+08:00"
    assert stations[0]["time_status"] == TIME_OK


def test_station_timestamp_takes_precedence_over_timespan():
    extra = ("<TimeStamp><when>2026-12-28T11:00:00+08:00</when></TimeStamp>"
             "<TimeSpan><begin>2026-12-28T08:00:00+08:00</begin></TimeSpan>")
    _, stations, _, _ = parse(kml(point(110.12, 34.25, name="S1", extra=extra)))
    assert stations[0]["time"] == "2026-12-28T11:00:00+08:00"


def test_station_invalid_timestamp_is_marked_not_guessed():
    xml = kml(point(110.12, 34.25, name="S1",
                    extra="<TimeStamp><when>2026/12/28 09:00</when></TimeStamp>"))
    _, stations, _, invalid_time = parse(xml)
    assert stations[0]["time"] is None
    assert stations[0]["time_status"] == "时间字段无法解析，待补录"
    assert invalid_time == 0  # Placemark 级非法时间体现在 time_status 上


def test_gx_track_pairs_when_and_coord_by_index():
    xml = kml(gx_track(
        ["2026-12-28T08:00:00Z", "2026-12-28T08:00:10Z"],
        ["110.12 34.25 100", "110.13 34.26 101"],
        name="T1",
    ))
    tracks, stations, invalid, invalid_time = parse(xml)
    assert stations == [] and invalid == 0 and invalid_time == 0
    track = tracks[0]
    assert track["point_count"] == 2
    assert [p["time"] for p in track["points"]] == [
        "2026-12-28T08:00:00+00:00", "2026-12-28T08:00:10+00:00",
    ]
    assert track["points"][0]["alt"] == 100.0
    assert track["start_time"] == "2026-12-28T08:00:00+00:00"
    assert track["end_time"] == "2026-12-28T08:00:10+00:00"
    assert track["time_status"] == TIME_OK


def test_gx_track_missing_when_for_a_point_leaves_null():
    xml = kml(gx_track(["2026-12-28T08:00:00Z"], ["110.12 34.25", "110.13 34.26"], name="T1"))
    tracks, _, _, invalid_time = parse(xml)
    track = tracks[0]
    assert [p["time"] for p in track["points"]] == ["2026-12-28T08:00:00+00:00", None]
    assert track["points"][0]["alt"] is None
    assert track["start_time"] == "2026-12-28T08:00:00+00:00"
    assert track["end_time"] == "2026-12-28T08:00:00+00:00"
    assert invalid_time == 0


def test_gx_track_invalid_when_counted_and_status_invalid():
    xml = kml(gx_track(["not-a-date"], ["110.12 34.25"], name="T1"))
    tracks, _, _, invalid_time = parse(xml)
    assert invalid_time == 1
    assert tracks[0]["points"][0]["time"] is None
    assert tracks[0]["start_time"] is None and tracks[0]["end_time"] is None
    assert tracks[0]["time_status"] == "时间字段无法解析，待补录"


def test_gx_track_partial_invalid_when_still_extracts_valid_ones():
    xml = kml(gx_track(
        ["bad", "2026-12-28T08:00:10Z"],
        ["110.12 34.25", "110.13 34.26"],
        name="T1",
    ))
    tracks, _, _, invalid_time = parse(xml)
    assert invalid_time == 1
    assert [p["time"] for p in tracks[0]["points"]] == [None, "2026-12-28T08:00:10+00:00"]
    assert tracks[0]["time_status"] == TIME_OK


def test_gx_track_extra_when_without_coord_only_counts_invalid():
    xml = kml(gx_track(
        ["2026-12-28T08:00:00Z", "bad"],
        ["110.12 34.25"],
        name="T1",
    ))
    tracks, _, _, invalid_time = parse(xml)
    assert tracks[0]["point_count"] == 1
    assert invalid_time == 1


def test_gx_multitrack_yields_each_track():
    multi = (
        "<Placemark><name>MT</name><gx:MultiTrack>"
        "<gx:Track><when>2026-12-28T08:00:00Z</when><gx:coord>110.12 34.25</gx:coord>"
        "<gx:coord>110.13 34.26</gx:coord></gx:Track>"
        "<gx:Track><gx:coord>110.14 34.27</gx:coord></gx:Track>"
        "</gx:MultiTrack></Placemark>"
    )
    tracks, stations, invalid, _ = parse(kml(multi))
    assert stations == [] and invalid == 0
    assert [t["point_count"] for t in tracks] == [2, 1]
    assert [t["name"] for t in tracks] == ["MT", "MT"]
    assert tracks[0]["time_status"] == TIME_OK
    assert tracks[1]["time_status"] == "无时间字段，待补录"


def test_gx_track_without_coords_counts_invalid():
    xml = kml("<Placemark><name>T1</name><gx:Track><when>2026-12-28T08:00:00Z</when></gx:Track></Placemark>"
              + point(110.1, 34.2, name="S1"))
    tracks, stations, invalid, _ = parse(xml)
    assert tracks == [] and len(stations) == 1 and invalid == 1


def test_linestring_placemark_timestamp_sets_span_and_points_stay_null():
    xml = kml(line("110.12,34.25 110.13,34.26", name="L1",
                   extra="<TimeStamp><when>2026-12-28T08:00:00+08:00</when></TimeStamp>"))
    tracks, _, _, _ = parse(xml)
    track = tracks[0]
    assert track["start_time"] == "2026-12-28T08:00:00+08:00"
    assert track["end_time"] == "2026-12-28T08:00:00+08:00"
    assert track["time_status"] == TIME_OK
    assert [p["time"] for p in track["points"]] == [None, None]


def test_linestring_timespan_keeps_begin_as_start_and_end_as_end():
    extra = ("<TimeSpan><begin>2026-12-28T08:00:00+08:00</begin>"
             "<end>2026-12-28T10:30:00+08:00</end></TimeSpan>")
    tracks, _, _, _ = parse(kml(line("110.12,34.25 110.13,34.26", name="L1", extra=extra)))
    track = tracks[0]
    assert track["start_time"] == "2026-12-28T08:00:00+08:00"
    assert track["end_time"] == "2026-12-28T10:30:00+08:00"
    assert track["time_status"] == TIME_OK


def test_linestring_timespan_only_begin_leaves_end_null():
    extra = "<TimeSpan><begin>2026-12-28T08:00:00+08:00</begin></TimeSpan>"
    tracks, _, _, _ = parse(kml(line("110.12,34.25 110.13,34.26", name="L1", extra=extra)))
    track = tracks[0]
    assert track["start_time"] == "2026-12-28T08:00:00+08:00"
    assert track["end_time"] is None
    assert track["time_status"] == TIME_OK


def test_linestring_timespan_with_invalid_end_is_marked_not_partially_guessed():
    extra = ("<TimeSpan><begin>2026-12-28T08:00:00+08:00</begin>"
             "<end>2026/12/28 10:30</end></TimeSpan>")
    tracks, _, _, _ = parse(kml(line("110.12,34.25 110.13,34.26", name="L1", extra=extra)))
    track = tracks[0]
    assert track["start_time"] is None and track["end_time"] is None
    assert track["time_status"] == TIME_INVALID


def test_gx_track_without_whens_uses_placemark_timespan():
    extra = ("<TimeSpan><begin>2026-12-28T08:00:00+08:00</begin>"
             "<end>2026-12-28T10:00:00+08:00</end></TimeSpan>")
    xml = kml(placemark("T1", "<gx:Track><gx:coord>110.12 34.25</gx:coord>"
                              "<gx:coord>110.13 34.26</gx:coord></gx:Track>", extra))
    tracks, _, _, invalid_time = parse(xml)
    assert invalid_time == 0
    assert tracks[0]["start_time"] == "2026-12-28T08:00:00+08:00"
    assert tracks[0]["end_time"] == "2026-12-28T10:00:00+08:00"
    assert tracks[0]["time_status"] == TIME_OK


def test_gx_track_accepts_kml23_interleaved_when_and_coord():
    # KML 2.3 允许 when / coord 交错出现；按各自出现顺序配对，不依赖“先全部 when 后全部 coord”。
    geometry = (
        "<gx:Track>"
        "<when>2026-12-28T08:00:00Z</when><gx:coord>110.12 34.25</gx:coord>"
        "<when>2026-12-28T08:00:10Z</when><gx:coord>110.13 34.26</gx:coord>"
        "</gx:Track>"
    )
    tracks, _, invalid, invalid_time = parse(kml(placemark("T1", geometry)))
    assert invalid == 0 and invalid_time == 0
    track = tracks[0]
    assert [p["time"] for p in track["points"]] == [
        "2026-12-28T08:00:00+00:00", "2026-12-28T08:00:10+00:00",
    ]
    assert [(p["lon"], p["lat"]) for p in track["points"]] == [
        (110.12, 34.25), (110.13, 34.26),
    ]


def test_invalid_coordinates_are_counted_and_dropped():
    coords_text = "110.12,34.25,100 200,34.26 bad 110.13,nan 110.14,34.27,inf"
    tracks, stations, invalid, _ = parse(kml(line(coords_text, name="L1")))
    assert stations == []
    assert invalid == 4
    assert tracks[0]["point_count"] == 1
    assert tracks[0]["points"][0]["lon"] == 110.12


def test_invalid_altitude_is_counted():
    xml = kml(line("110.12,34.25,abc 110.13,34.26,100", name="L1"))
    tracks, _, invalid, _ = parse(xml)
    assert invalid == 1 and tracks[0]["point_count"] == 1


def test_invalid_point_and_empty_geometry_counted():
    inner = (
        "<Placemark><name>坏点</name><Point><coordinates>200,34.25</coordinates></Point></Placemark>"
        "<Placemark><name>空点</name><Point><coordinates></coordinates></Point></Placemark>"
        "<Placemark><name>空线</name><LineString><coordinates></coordinates></LineString></Placemark>"
        + point(110.1, 34.2, name="好点")
    )
    tracks, stations, invalid, _ = parse(kml(inner))
    assert invalid == 3
    assert tracks == []
    assert [s["name"] for s in stations] == ["好点"]


def test_only_invalid_geometry_raises_400():
    xml = kml(point(200, 34.25, name="坏点"))
    with pytest.raises(HTTPException) as exc:
        parse(xml)
    assert exc.value.status_code == 400


def test_geometry_without_any_placemark_raises_400():
    with pytest.raises(HTTPException) as exc:
        parse(kml("<name>空文档</name>"))
    assert exc.value.status_code == 400


def test_default_names_when_placemark_name_missing():
    inner = (
        "<Placemark><LineString><coordinates>110.1,34.2 110.11,34.21</coordinates></LineString></Placemark>"
        "<Placemark><Point><coordinates>110.1,34.2</coordinates></Point></Placemark>"
    )
    tracks, stations, _, _ = parse(kml(inner))
    assert tracks[0]["name"] == "轨迹 1"
    assert stations[0]["name"] == "站点 1"


def test_title_and_description_truncated():
    long_name = "名" * 200
    long_desc = "注" * 600
    xml = kml(point(110.1, 34.2, name=long_name, description=long_desc))
    _, stations, _, _ = parse(xml)
    assert len(stations[0]["name"]) == 160
    assert len(stations[0]["note"]) == 500


def test_namespaceless_kml_is_accepted():
    xml = ('<kml><Document><Placemark><name>S</name>'
           '<Point><coordinates>110.1,34.2</coordinates></Point></Placemark></Document></kml>')
    _, stations, _, _ = parse(xml)
    assert len(stations) == 1


def test_coordinate_conversion_gcj02_and_bd09():
    w_lon, w_lat = 116.3912, 39.9067
    g_lon, g_lat = coords.wgs84_to_gcj02(w_lon, w_lat)
    xml_gcj = kml(point(f"{g_lon:.7f}", f"{g_lat:.7f}", name="S"))
    _, stations, invalid, _ = parse(xml_gcj, "gcj02")
    assert invalid == 0
    assert abs(stations[0]["lon"] - w_lon) < 1e-5
    assert abs(stations[0]["lat"] - w_lat) < 1e-5
    # 不声明坐标系时按 WGS84 原样入库，产生可观测偏移（说明转换不是隐式猜测）
    _, raw_stations, _, _ = parse(xml_gcj, "wgs84")
    assert abs(raw_stations[0]["lon"] - w_lon) > 0.003

    b_lon, b_lat = coords.gcj02_to_bd09(g_lon, g_lat)
    xml_bd = kml(point(f"{b_lon:.7f}", f"{b_lat:.7f}", name="S"))
    _, stations, invalid, _ = parse(xml_bd, "bd09")
    assert invalid == 0
    assert abs(stations[0]["lon"] - w_lon) < 1e-5
    assert abs(stations[0]["lat"] - w_lat) < 1e-5


def test_epsg_projected_input_is_converted_before_range_check():
    pytest.importorskip("pyproj")
    from pyproj import Transformer

    forward = Transformer.from_crs("EPSG:4326", "EPSG:32650", always_xy=True)
    x, y = forward.transform(116.3912, 39.9067)
    xml = kml(point(f"{x:.3f}", f"{y:.3f}", 50, name="S"))
    _, stations, invalid, _ = parse(xml, "epsg:32650")
    assert invalid == 0
    assert abs(stations[0]["lon"] - 116.3912) < 1e-4
    assert abs(stations[0]["lat"] - 39.9067) < 1e-4
    assert stations[0]["alt"] == 50.0


def test_unknown_epsg_coordinates_counted_invalid():
    pytest.importorskip("pyproj")
    xml = kml(point("500000", "3000000", name="S"))
    with pytest.raises(HTTPException) as exc:
        parse(xml, "epsg:999999")
    assert exc.value.status_code == 400


def test_dtd_and_entity_rejected():
    doctype = '<?xml version="1.0"?><!DOCTYPE kml [<!ENTITY x "y">]><kml><Document/></kml>'
    with pytest.raises(HTTPException) as exc:
        parse(doctype)
    assert exc.value.status_code == 400
    entity_only = '<kml><!ENTITY x "y"><Document/></kml>'
    with pytest.raises(HTTPException) as exc:
        parse(entity_only)
    assert exc.value.status_code == 400


def test_non_utf8_rejected():
    with pytest.raises(HTTPException) as exc:
        parse_route("<kml><Document/></kml>".encode("utf-16"))
    assert exc.value.status_code == 400


def test_malformed_xml_rejected():
    with pytest.raises(HTTPException) as exc:
        parse("<kml><Document><Placemark>")
    assert exc.value.status_code == 400


def test_wrong_root_element_rejected():
    with pytest.raises(HTTPException) as exc:
        parse("<gpx><wpt/></gpx>")
    assert exc.value.status_code == 400


def test_nul_byte_rejected():
    with pytest.raises(HTTPException) as exc:
        parse("<kml>\x00<Document/></kml>")
    assert exc.value.status_code == 400


def test_station_limit_500_enforced():
    inner = "".join(point(110.1, 34.2, name=f"S{i}") for i in range(500))
    _, stations, _, _ = parse(kml(inner))
    assert len(stations) == 500
    inner_501 = inner + point(110.1, 34.2, name="S500")
    with pytest.raises(HTTPException) as exc:
        parse(kml(inner_501))
    assert exc.value.status_code == 413


def test_track_limit_500_enforced():
    one = line("110.1,34.2 110.11,34.21", name="L")
    xml = kml(one * 500)
    tracks, _, _, _ = parse(xml)
    assert len(tracks) == 500
    with pytest.raises(HTTPException) as exc:
        parse(kml(one * 501))
    assert exc.value.status_code == 413


def test_track_point_limit_50000_enforced():
    coords_text = " ".join(["110.1,34.2,100"] * 50_001)
    with pytest.raises(HTTPException) as exc:
        parse(kml(line(coords_text, name="L")))
    assert exc.value.status_code == 413


# ---- unpack_kml ---------------------------------------------------------

def make_zip(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def test_unpack_kml_returns_bytes_and_name():
    data = b"<kml/>"
    assert unpack_kml(data, "route.KML") == (data, "route.KML")


def test_unpack_kml_rejects_oversized_kml():
    with pytest.raises(HTTPException) as exc:
        unpack_kml(b"x" * (2 * MB + 1), "route.kml")
    assert exc.value.status_code == 413


@pytest.mark.parametrize("name", ["route.txt", "route", "route.gpx"])
def test_unpack_kml_rejects_other_extensions(name):
    with pytest.raises(HTTPException) as exc:
        unpack_kml(b"<kml/>", name)
    assert exc.value.status_code == 400


def test_unpack_kmz_reads_doc_kml():
    payload = make_zip({"doc.kml": b"<kml><Document/></kml>", "files/a.png": b"png"})
    xml, name = unpack_kml(payload, "route.kmz")
    assert xml == b"<kml><Document/></kml>"
    assert name == "doc.kml"


def test_unpack_kmz_prefers_doc_kml_regardless_of_case():
    payload = make_zip({"aaa.kml": b"<kml>other</kml>", "DOC.KML": b"<kml>doc</kml>"})
    xml, name = unpack_kml(payload, "route.kmz")
    assert xml == b"<kml>doc</kml>"
    assert name.lower() == "doc.kml"


def test_unpack_kmz_falls_back_to_first_kml_and_cleans_path():
    payload = make_zip({"aaa/other.kml": b"<kml>a</kml>", "zzz/last.kml": b"<kml>z</kml>"})
    xml, name = unpack_kml(payload, "route.kmz")
    assert xml == b"<kml>a</kml>"
    assert name == "other.kml"


def test_unpack_kmz_without_kml_rejected():
    payload = make_zip({"readme.txt": b"hello"})
    with pytest.raises(HTTPException) as exc:
        unpack_kml(payload, "route.kmz")
    assert exc.value.status_code == 400


def test_unpack_kmz_bad_zip_rejected():
    with pytest.raises(HTTPException) as exc:
        unpack_kml(b"not a zip", "route.kmz")
    assert exc.value.status_code == 400


def test_unpack_kmz_oversized_inner_kml_rejected():
    payload = make_zip({"doc.kml": b"x" * (2 * MB + 1)})
    with pytest.raises(HTTPException) as exc:
        unpack_kml(payload, "route.kmz")
    assert exc.value.status_code == 413


def test_unpack_kmz_only_selects_kml_not_other_entries(monkeypatch):
    # 不可读取的杂项条目不应影响 doc.kml 的解析
    payload = make_zip({"doc.kml": b"<kml/>", "big.bin": b"0" * 1000})
    xml, name = unpack_kml(payload, "route.kmz")
    assert xml == b"<kml/>" and name == "doc.kml"
