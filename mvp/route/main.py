from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
import zlib


KML_NS = "http://www.opengis.net/kml/2.2"
GX_NS = "http://www.google.com/kml/ext/2.2"

MAX_KML_BYTES = 2 * 1024 * 1024
MAX_KMZ_BYTES = 16 * 1024 * 1024
MAX_KMZ_MEMBERS = 128
MAX_KMZ_EXPANDED_BYTES = 16 * 1024 * 1024
MAX_COMPRESSION_RATIO = 200

NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
FORBIDDEN_XML = re.compile(r"<!\s*(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)
XML_ENCODING = re.compile(
    r"""^<\?xml\s+[^?]*?\bencoding\s*=\s*(['"])([^'"]+)\1"""
)

ZIP_ERRORS = (
    OSError, ValueError, RuntimeError, EOFError, zipfile.BadZipFile, zlib.error
)

EXAMPLE_KML = """<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"
     xmlns:gx="http://www.google.com/kml/ext/2.2">
  <Document>
    <name>野外路线示例</name>
    <Placemark>
      <name>路线 A</name>
      <LineString>
        <coordinates>
          116.3800,39.9000,42
          116.3810,39.9010,45
          116.3820,39.9020,48
        </coordinates>
      </LineString>
    </Placemark>
    <Folder>
      <name>观察点</name>
      <Placemark>
        <name>起点露头</name>
        <TimeStamp><when>2025-06-01T08:30:00+08:00</when></TimeStamp>
        <Point><coordinates>116.3800,39.9000,42</coordinates></Point>
      </Placemark>
      <Placemark>
        <name>中途观察点</name>
        <MultiGeometry>
          <Point><coordinates>116.3810,39.9010</coordinates></Point>
        </MultiGeometry>
      </Placemark>
      <Placemark>
        <name>终点露头</name>
        <TimeSpan>
          <begin>2025-06-01T09:05:00+08:00</begin>
          <end>2025-06-01T09:15:00+08:00</end>
        </TimeSpan>
        <Point><coordinates>116.3820,39.9020,48</coordinates></Point>
      </Placemark>
    </Folder>
    <Placemark>
      <name>暂不支持的轨迹</name>
      <gx:Track>
        <when>2025-06-01T08:30:00+08:00</when>
        <gx:coord>116.3800 39.9000 42</gx:coord>
      </gx:Track>
    </Placemark>
  </Document>
</kml>
"""


def create_examples():
    data_dir = Path(__file__).resolve().parent / "data"
    data_dir.mkdir(exist_ok=True)
    kml_path = data_dir / "example.kml"
    kmz_path = data_dir / "example.kmz"
    payload = EXAMPLE_KML.encode("utf-8")

    # 不覆盖使用者已修改的示例文件。
    if not kml_path.exists():
        kml_path.write_bytes(payload)
    if not kmz_path.exists():
        with zipfile.ZipFile(kmz_path, "x", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("doc.kml", payload)

    return [kml_path, kmz_path]


def parse_kml(raw, warn):
    # 先限制输入并统一解码，再检查 DTD / 实体声明，最后交给 ElementTree。
    # 本 MVP 只接受 UTF-8，可带 BOM；不启用外部实体或 XInclude。
    if len(raw) > MAX_KML_BYTES:
        raise ValueError(f"KML 超过 {MAX_KML_BYTES} 字节")
    text = raw.decode("utf-8-sig")
    if "\x00" in text:
        raise ValueError("XML 含 NUL，或使用了不支持的编码")
    encoding = XML_ENCODING.match(text)
    if encoding and encoding.group(2).lower() not in {"utf-8", "utf8"}:
        raise ValueError(f"仅支持 UTF-8 KML，声明为 {encoding.group(2)!r}")
    if FORBIDDEN_XML.search(text):
        raise ValueError("拒绝���含 DTD 或实体声明的 XML")
    root = ET.fromstring(text)

    if root.tag == f"{{{KML_NS}}}kml":
        prefix = f"{{{KML_NS}}}"
    elif root.tag == "kml":
        prefix = ""
        warn("KML 未声明命名空间，按无命名空间文件兼容读取")
    else:
        raise ValueError(f"不支持的 KML 根元素：{root.tag!r}")

    def q(local):
        return prefix + local

    def child_text(node, local):
        return (node.findtext(q(local)) or "").strip() or None

    def read_time(placemark, label):
        times = []
        for child in placemark:
            if child.tag == q("TimeStamp"):
                when = child_text(child, "when")
                if when is None:
                    warn(f"{label}：TimeStamp 缺少 when")
                else:
                    times.append({"TimeStamp": when})
            elif child.tag == q("TimeSpan"):
                begin = child_text(child, "begin")
                end = child_text(child, "end")
                if begin is None and end is None:
                    warn(f"{label}：TimeSpan 没有 begin 或 end")
                else:
                    # 单端 TimeSpan 可以是开放区间，缺失端保持为 None。
                    times.append({"TimeSpan": {"begin": begin, "end": end}})
        return times or None

    def read_coordinates(node, kind):
        coord_nodes = node.findall(q("coordinates"))
        if len(coord_nodes) != 1:
            raise ValueError("需要恰好一个 coordinates 元素")

        tokens = (coord_nodes[0].text or "").split()
        if kind == "Point" and len(tokens) != 1:
            raise ValueError("Point 必须恰好包含一个坐标组")
        if kind == "LineString" and len(tokens) < 2:
            raise ValueError("LineString 至少需要两个坐标组")

        points = []
        for index, token in enumerate(tokens, start=1):
            fields = token.split(",")
            if len(fields) not in (2, 3) or not all(
                NUMBER.fullmatch(field) for field in fields
            ):
                raise ValueError(f"第 {index} 个坐标不是 lon,lat[,alt]")

            lon, lat = map(float, fields[:2])
            alt = float(fields[2]) if len(fields) == 3 else None
            if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                raise ValueError(f"第 {index} 个坐标的经纬度越界")
            if alt is not None and not (-float("inf") < alt < float("inf")):
                raise ValueError(f"第 {index} 个坐标的高程不是有限值")

            points.append((lon, lat, alt))
        return points

    containers = {q(local) for local in ("kml", "Document", "Folder", "MultiGeometry")}
    supported = containers | {
        q(local) for local in (
            "Placemark", "name", "LineString", "Point", "coordinates",
            "TimeStamp", "TimeSpan", "when", "begin", "end",
        )
    }

    # 每种不支持的元素只告警一次；gx:Track 单独说明丢失什么。
    unknown = set()
    for node in root.iter():
        if node.tag in supported or node.tag in unknown:
            continue
        unknown.add(node.tag)
        if node.tag == f"{{{GX_NS}}}Track":
            warn("不支持 gx:Track：该轨迹及其逐点时间未导入")
        else:
            warn(f"不支持的元素：{node.tag!r}")

    records = []
    # 反向入栈，使访问顺序与 XML 顺序一致；不递归，不按名称或时间排序。
    stack = [(root, None, None)]
    while stack:
        node, name, times = stack.pop()

        if node.tag == q("Placemark"):
            name = child_text(node, "name")
            times = read_time(node, name or "未命名 Placemark")
        elif node.tag in {q("Point"), q("LineString")}:
            kind = "Point" if node.tag == q("Point") else "LineString"
            try:
                points = read_coordinates(node, kind)
            except ValueError as exc:
                # 不跳过坏轨迹中的单个点，以免把坏点两侧误连成新路段。
                warn(f"跳过 {kind} {name or '未命名'!r}：{exc}")
            else:
                records.append((kind, name, points, times))
            continue
        elif node.tag not in containers:
            # 不从 ExtendedData、gx:Track 等未支持的子树提取几何。
            continue

        stack.extend((child, name, times) for child in reversed(node))

    if not records:
        warn("没有解析出有效的 LineString 或 Point")
    return records


def unsafe_member_name(name):
    # 使用 ZipInfo.orig_filename，避免漏掉 ZipInfo.filename 已截断的 NUL。
    if not name or "\\" in name or ":" in name or any(ord(c) < 32 for c in name):
        return True
    parts = name.removesuffix("/").split("/")
    return any(not part or part.endswith((".", " ")) for part in parts)


def import_file(path):
    documents = []
    warnings = []

    def add_kml(source, raw):
        def warn(message):
            warnings.append(f"{source}：{message}")

        try:
            documents.append((source, parse_kml(raw, warn)))
        except (ET.ParseError, ValueError) as exc:
            warn(f"KML 读取失败：{exc}")

    try:
        suffix = path.suffix.lower()
        if suffix == ".kml":
            with path.open("rb") as stream:
                add_kml(path.name, stream.read(MAX_KML_BYTES + 1))

        elif suffix == ".kmz":
            with path.open("rb") as archive:
                if archive.seek(0, 2) > MAX_KMZ_BYTES:
                    raise ValueError(f"KMZ 超过 {MAX_KMZ_BYTES} 字节")
                archive.seek(0)

                with zipfile.ZipFile(archive) as zf:
                    members = zf.infolist()
                    if len(members) > MAX_KMZ_MEMBERS:
                        raise ValueError(f"KMZ 条目数超过 {MAX_KMZ_MEMBERS}")
                    if sum(m.file_size for m in members) > MAX_KMZ_EXPANDED_BYTES:
                        raise ValueError("KMZ 声明的解压总大小超限")

                    kml_count = 0
                    for member in members:
                        name = member.orig_filename
                        # 不调用 extract / extractall；成员数据只读到内存。
                        if unsafe_member_name(name):
                            warnings.append(f"跳过 KMZ 条目 {name!r}：路径越界或不安全")
                            continue
                        unix_type = (member.external_attr >> 16) & 0o170000
                        if unix_type == 0o120000:
                            warnings.append(f"跳过 KMZ 条目 {name!r}：符号链接")
                            continue
                        if member.is_dir() or not name.lower().endswith(".kml"):
                            continue

                        kml_count += 1
                        if member.file_size > MAX_KML_BYTES:
                            warnings.append(f"跳过 {name!r}：KML 解压大小超限")
                            continue
                        if member.file_size > MAX_COMPRESSION_RATIO * max(
                            1, member.compress_size
                        ):
                            warnings.append(f"跳过 {name!r}：压缩比超限")
                            continue
                        if member.flag_bits & 0x1 or member.compress_type not in {
                            zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED
                        }:
                            warnings.append(f"跳过 {name!r}：加密或不支持的压缩方式")
                            continue

                        try:
                            with zf.open(member) as stream:
                                raw = stream.read(MAX_KML_BYTES + 1)
                            add_kml(repr(name), raw)
                        except ZIP_ERRORS as exc:
                            warnings.append(f"跳过 {name!r}：KMZ 条目读取失败：{exc}")

                    if kml_count == 0:
                        warnings.append("KMZ 内没有路径安全的 KML 文件")
                    elif kml_count > 1:
                        warnings.append("KMZ 含多个 KML：按归档条目顺序分别解析，不合并")

        else:
            warnings.append("不支持的文件扩展名，仅接受 .kml 和 .kmz")
    except ZIP_ERRORS as exc:
        warnings.append(f"文件读取失败或触发安全限制：{exc}")

    return documents, warnings


def print_report(path, documents, warnings):
    print(f"\n=== 验证报告：{path} ===")
    if not documents:
        print("没有成功读取的 KML 文档。")

    for source, records in documents:
        track_count = sum(kind == "LineString" for kind, *_ in records)
        station_count = len(records) - track_count
        print(f"\n[{source}] 轨迹 {track_count} 条，站点 {station_count} 个")
        for index, (kind, name, points, times) in enumerate(records, start=1):
            label = "轨迹" if kind == "LineString" else "站点"
            print(f"  {index}. {label} {name or '未命名'!r} | 时间：{times or '无时间'}")
            print(f"     (lon, lat, alt)：{points}")

        missing_time = sum(times is None for _, _, _, times in records)
        missing_name = sum(kind == "Point" and name is None for kind, name, _, _ in records)
        missing_alt = sum(
            alt is None for _, _, points, _ in records for _, _, alt in points
        )
        print(
            f"  缺失数据：{missing_time} 条记录无时间；"
            f"{missing_name} 个站点无名称；{missing_alt} 个坐标无高程。"
        )
        if track_count:
            print("  LineString 不提供逐点时间；记录上显示的时间属于 Placemark。")

    print("\n兼容性警告：")
    for warning in warnings:
        print(f"  - {warning}")
    if not warnings:
        print("  无")


def main():
    # 兼容部分 Windows 终端无法显示的输入字符，不因报告输出而中断批次。
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")

    paths = [Path(arg) for arg in sys.argv[1:]]
    try:
        examples = create_examples()
    except ZIP_ERRORS as exc:
        print(f"警告：示例生成失败：{exc}")
        examples = []

    for path in paths or examples:
        print_report(path, *import_file(path))

    print("\n=== 真实奥维兼容性尚未验证 ===")
    print("待收集：脱敏导出原文件、导出版本、坐标系说明、已知位置对照点。")
    print("难点：KMZ 安全、KML 命名空间、gx:Track 等导出元素、坐标顺序、时间粒度。")
    return 0 if paths or examples else 1


if __name__ == "__main__":
    raise SystemExit(main())