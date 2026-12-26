from __future__ import annotations

import argparse
import json
import math
import re
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from PIL import Image
from PIL.TiffImagePlugin import IFDRational


ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DEMO = DATA / "demo"
SUFFIXES = {".jpg", ".jpeg"}

GPS_IFD = 34853
EXIF_IFD = 34665
DATE_TIME_ORIGINAL = 36867
OFFSET_TIME_ORIGINAL = 36881
DEMO_NOTICE = "示例数据非真实实测"


@dataclass
class Coordinate:
    latitude: float
    longitude: float


@dataclass
class Photo:
    index: int
    filename: str
    gps_status: str
    coordinate: Coordinate | None
    time_status: str
    captured_at: str | None
    issues: list[str]


@dataclass
class Fieldbook:
    date: str | None
    date_source: str | None
    route: str | None
    station: str | None
    coordinate: Coordinate | None
    coordinate_photo_indexes: list[int]
    observation: str | None
    photos: list[Photo]
    missing: list[str]
    is_demo: bool


def create_demo_photos() -> list[Path]:
    DEMO.mkdir(parents=True, exist_ok=True)
    paths = [DEMO / "01_with_gps.jpg", DEMO / "02_without_gps.jpg"]

    for index, path in enumerate(paths):
        if path.exists():
            continue

        exif = Image.Exif()
        capture = {DATE_TIME_ORIGINAL: "2025:05:18 09:30:00"}
        if index == 0:
            capture[OFFSET_TIME_ORIGINAL] = "+08:00"
            exif[GPS_IFD] = {
                1: "N",
                2: tuple(IFDRational(n, 1) for n in (31, 12, 0)),
                3: "E",
                4: tuple(IFDRational(n, 1) for n in (121, 30, 0)),
            }
        exif[EXIF_IFD] = capture

        color = (138, 112, 80) if index == 0 else (104, 120, 96)
        with Image.new("RGB", (120, 80), color) as image:
            image.save(path, format="JPEG", exif=exif)

    return paths


def text(value: object) -> str:
    if isinstance(value, bytes):
        value = value.decode("ascii")
    if not isinstance(value, str):
        raise ValueError("应为 EXIF 文本字段")
    return value.strip(" \t\r\n\x00")


def decode_dms(raw: object, ref: object, positive: str, negative: str,
               limit: int) -> float:
    hemisphere = text(ref)
    if hemisphere not in (positive, negative):
        raise ValueError(f"半球方向应为 {positive} 或 {negative}")

    if not isinstance(raw, (tuple, list)) or len(raw) != 3:
        raise ValueError("坐标必须包含度、分、秒三项")

    degrees, minutes, seconds = (float(part) for part in raw)
    if not all(math.isfinite(n) and n >= 0 for n in
               (degrees, minutes, seconds)):
        raise ValueError("度、分、秒必须是有限的非负数")
    if minutes >= 60 or seconds >= 60:
        raise ValueError("分与秒必须小于 60")

    result = degrees + minutes / 60 + seconds / 3600
    if result > limit or (degrees == limit and (minutes or seconds)):
        raise ValueError(f"坐标超出 ±{limit}°")

    return -result if hemisphere == negative else result


def parse_gps(exif: Image.Exif) -> tuple[str, Coordinate | None, str | None]:
    if GPS_IFD not in exif:
        return "无 GPS", None, None

    try:
        gps = exif.get_ifd(GPS_IFD)
        if not gps:
            raise ValueError("GPS IFD 存在但为空或不可读")
        if not any(tag in gps for tag in (1, 2, 3, 4)):
            return "无 GPS", None, None

        lat = decode_dms(gps[2], gps[1], "N", "S", 90)
        lon = decode_dms(gps[4], gps[3], "E", "W", 180)
        return "有 GPS", Coordinate(lat, lon), None
    except KeyError:
        return "非法坐标", None, "经纬度或半球方向标签不完整"
    except (ValueError, TypeError, ArithmeticError, OSError) as exc:
        return "非法坐标", None, str(exc)


def parse_time(exif: Image.Exif) -> tuple[str, str | None, str | None]:
    try:
        capture = exif.get_ifd(EXIF_IFD)
        raw_time = capture.get(DATE_TIME_ORIGINAL)
        if raw_time is None:
            return "无拍摄时间", None, None
        moment = datetime.strptime(text(raw_time), "%Y:%m:%d %H:%M:%S")
    except (ValueError, TypeError, OSError) as exc:
        return "非法拍摄时间", None, str(exc)

    raw_offset = capture.get(OFFSET_TIME_ORIGINAL)
    if raw_offset is None:
        return "无时区", moment.isoformat(), None

    try:
        offset = text(raw_offset)
        if not offset:
            return "无时区", moment.isoformat(), None
        if not re.fullmatch(r"[+-](?:[01][0-9]|2[0-3]):[0-5][0-9]", offset):
            raise ValueError("OffsetTimeOriginal 应为有效的 ±HH:MM")
        delta = timedelta(hours=int(offset[1:3]), minutes=int(offset[4:6]))
        if offset.startswith("-"):
            delta = -delta
        return "有时区", moment.replace(tzinfo=timezone(delta)).isoformat(), None
    except (ValueError, TypeError) as exc:
        return "非法时区", moment.isoformat(), str(exc)


def read_photo(index: int, path: Path) -> Photo:
    try:
        with Image.open(path) as image:
            if image.format != "JPEG":
                raise ValueError("文件内容不是 JPEG")
            exif = image.getexif()
            gps_status, coordinate, gps_issue = parse_gps(exif)
            time_status, captured_at, time_issue = parse_time(exif)
    except (OSError, ValueError, SyntaxError, TypeError) as exc:
        return Photo(index, path.name, "读取失败", None, "读取失败", None,
                     [f"无法读取 JPEG 或 EXIF：{exc}"])

    issues = [issue for issue in (gps_issue, time_issue) if issue]
    return Photo(index, path.name, gps_status, coordinate, time_status,
                 captured_at, issues)


def build_fieldbook(args: argparse.Namespace, photos: list[Photo],
                    is_demo: bool) -> Fieldbook:
    missing: list[str] = []
    route = args.route or ("示例路线 A" if is_demo else None)
    station = args.station or ("示例站点 01" if is_demo else None)
    observation = args.observation or (
        "用于验证野簿字段拼装；未进行岩性鉴定。" if is_demo else None
    )

    day = args.date.isoformat() if args.date else None
    date_source = "手工输入" if day else None
    photo_days = {p.captured_at[:10] for p in photos if p.captured_at}
    if day is None and len(photo_days) == 1 and all(p.captured_at for p in photos):
        day = next(iter(photo_days))
        date_source = "各照片 EXIF 本地拍摄日期一致，未做时区换算"
    if day is None:
        missing.append("野簿日期：请用 --date 提供；照片日期缺失或不一致")
    for label, value in (("路线", route), ("站点", station), ("观察", observation)):
        if not value:
            missing.append(f"未提供{label}")

    located = [p for p in photos if p.coordinate is not None]
    coordinate = None
    coordinate_indexes: list[int] = []
    if not located:
        missing.append("站点参考坐标：无可用照片 GPS")
    elif all(p.coordinate == located[0].coordinate for p in located):
        coordinate = located[0].coordinate
        coordinate_indexes = [p.index for p in located]
    else:
        missing.append("站点参考坐标：照片 GPS 不一致，需人工确认；已保留逐照坐标")

    for p in photos:
        prefix = f"照片 #{p.index}（{p.filename}）"
        if p.gps_status == "读取失败":
            missing.append(f"{prefix}：JPEG 或 EXIF 读取失败")
            continue
        if p.gps_status != "有 GPS":
            missing.append(f"{prefix}：{p.gps_status}")
        if p.time_status != "有时区":
            missing.append(f"{prefix}：{p.time_status}")

    return Fieldbook(day, date_source, route, station, coordinate,
                     coordinate_indexes, observation, photos, missing, is_demo)


def md(value: str | None) -> str:
    if value is None:
        return "—"
    value = " ".join(value.splitlines()).strip()
    value = value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return re.sub(r"([\\`*_{}\[\]()#+\-.!|])", r"\\\1", value)


def format_coordinate(coordinate: Coordinate | None) -> str:
    if coordinate is None:
        return "—"
    return f"{coordinate.latitude:.6f}, {coordinate.longitude:.6f}"


def export_markdown(book: Fieldbook, output: Path) -> None:
    notice = DEMO_NOTICE if book.is_demo else (
        f"本工具为 MVP；自动样件标识为「{DEMO_NOTICE}」。"
        "本簿使用导入照片，未独立核验实测真实性。"
    )
    lines = [
        "# GeoIntern-Agent 野簿",
        "",
        f"> {notice}",
        "",
        f"- 日期：{md(book.date)}",
        f"- 日期来源：{md(book.date_source)}",
        f"- 路线：{md(book.route)}",
        f"- 站点：{md(book.station)}",
        f"- 站点参考坐标（纬度, 经度）：{format_coordinate(book.coordinate)}",
        f"- 坐标来源："
        + (", ".join(f"照片 #{i}" for i in book.coordinate_photo_indexes)
           + "（照片位置，非独立站点实测）"
           if book.coordinate_photo_indexes else "—"),
        f"- 观察：{md(book.observation)}",
        "",
        "## 照片索引",
        "",
        "| 编号 | 文件 | GPS 状态 | 纬度, 经度 | 拍摄时间 | 时间状态 | 备注 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for p in book.photos:
        lines.append(
            f"| {p.index} | {md(p.filename)} | {p.gps_status} | "
            f"{format_coordinate(p.coordinate)} | {md(p.captured_at)} | "
            f"{p.time_status} | {md('；'.join(p.issues) or None)} |"
        )
    lines.extend(["", "## 缺项与异常", ""])
    lines.extend(f"- {md(item)}" for item in book.missing or ["无"])

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")


def print_report(book: Fieldbook, output: Path) -> None:
    print("\n=== 验证报告 ===")
    print(f"输入：{'自动样件' if book.is_demo else '导入照片'}；共 {len(book.photos)} 张")
    print("已有野簿字段：" + ("、".join(
        label for label, value in (
            ("日期", book.date), ("路线", book.route), ("站点", book.station),
            ("站点参考坐标", book.coordinate), ("观察", book.observation),
            ("照片索引", book.photos),
        ) if value is not None
    ) or "无"))
    print(f"有效 GPS：{sum(p.coordinate is not None for p in book.photos)} 张")
    print(f"有效拍摄时区：{sum(p.time_status == '有时区' for p in book.photos)} 张")
    print("缺项与异常：")
    for item in book.missing or ["无"]:
        print(f"  - {item}")
    print("难点：缺时区不能补猜；照片 GPS 不等于站点实测；路线、站点和观察需要人工来源。")
    print(f"Markdown：{output.resolve()}")


def parse_cli_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("日期应为 YYYY-MM-DD") from exc


def main() -> None:
    parser = argparse.ArgumentParser(description="照片 → 规则野簿 → Markdown")
    parser.add_argument("--photos", type=Path, help="JPEG 目录，仅扫描这一层")
    parser.add_argument("--out", type=Path, default=ROOT / "fieldbook.md")
    parser.add_argument("--date", type=parse_cli_date)
    for name in ("route", "station", "observation"):
        parser.add_argument(f"--{name}", type=str.strip)
    args = parser.parse_args()

    folder = args.photos if args.photos is not None else DATA
    if args.photos is not None and not folder.is_dir():
        parser.error(f"照片目录不存在或不是目录：{folder}")

    paths = sorted(
        (p for p in folder.iterdir() if p.is_file()
         and p.suffix.lower() in SUFFIXES),
        key=lambda p: (p.name.casefold(), p.name),
    ) if folder.is_dir() else []
    if not paths:
        if args.photos is not None:
            parser.error(f"目录中没有 .jpg/.jpeg：{folder}")
        paths = create_demo_photos()

    is_demo = all(p.resolve().parent == DEMO.resolve() for p in paths)
    photos = [read_photo(index, path) for index, path in enumerate(paths, 1)]
    print(f"照片目录：{paths[0].parent.resolve()}")
    for photo in photos:
        print(json.dumps(asdict(photo), ensure_ascii=False, allow_nan=False))

    book = build_fieldbook(args, photos, is_demo)
    export_markdown(book, args.out)
    print_report(book, args.out)


if __name__ == "__main__":
    main()