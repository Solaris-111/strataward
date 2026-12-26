import re
from pathlib import Path


DATA_DIR = Path(__file__).resolve().parent / "data"
TOP_K = 3
MIN_COVERAGE = 0.30

SAMPLES = {
    "demo_周口店路线.md": """# 周口店路线

示例数据：本文件仅用于验证检索流程，不代表真实路线、点位或通行指引。

## 观察点记录

记录观察点时，先填写点号、日期和位置，再描述露头、岩性和可见构造。照片编号应与点号对应。

事实描述和地质解释分开记录；暂时无法判断的内容标注为待核实。
""",
    "demo_常见岩性描述.txt": """【常见岩性描述】

示例数据：��文件为简化教学材料，不替代正式鉴定标准。

【石灰岩】

在教学鉴定中，石灰岩遇稀盐酸通常可见气泡。描述时可同时记录颜色、结构和可见化石。

【砂岩】

描述砂岩时，可记录砂粒粒度、分选程度、磨圆程度以及可见层理。
""",
}

# Markdown ATX 标题，以及纯文本中独占一行的【标题】。
MD_HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)\s*$")
TXT_HEADING = re.compile(r"^【([^】]+)】$")
TOKEN_RUN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+|[a-z0-9]+")


def ensure_samples():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    for name, content in SAMPLES.items():
        path = DATA_DIR / name
        try:
            with path.open("x", encoding="utf-8") as file:
                file.write(content)
        except FileExistsError:
            pass


def split_document(path, lines):
    """按标题和空行分块，保留原始行号（从 1 开始，含首尾）。"""
    chunks = []
    headings = []
    paragraph = []
    paragraph_no = 0
    start_line = 0

    def flush():
        nonlocal paragraph_no
        if not paragraph:
            return

        paragraph_no += 1
        chunks.append({
            "text": "\n".join(paragraph),
            "path": path,
            "section": " / ".join(title for _, title in headings) or "正文",
            "paragraph": paragraph_no,
            "start": start_line,
            "end": start_line + len(paragraph) - 1,
        })
        paragraph.clear()

    for line_no, raw in enumerate(lines, start=1):
        line = raw.strip()
        md = MD_HEADING.fullmatch(line)
        txt = TXT_HEADING.fullmatch(line) if path.suffix.lower() == ".txt" else None

        if md or txt:
            flush()
            if md:
                level = len(md.group(1))
                title = re.sub(r"[ \t]+#+$", "", md.group(2))
            else:
                level, title = 1, txt.group(1)
            while headings and headings[-1][0] >= level:
                headings.pop()
            headings.append((level, title))
            paragraph_no = 0
        elif not line:
            flush()
        else:
            if not paragraph:
                start_line = line_no
            paragraph.append(raw)

    flush()
    return chunks


def read_lines(path):
    # 同时接受普通 UTF-8 和 Windows 工具可能写出的 UTF-8 BOM。
    return path.read_text(encoding="utf-8-sig").splitlines()


def load_documents():
    documents = []
    chunks = []
    skipped = []

    for path in sorted(DATA_DIR.iterdir()):
        if not path.is_file() or path.suffix.lower() not in {".txt", ".md"}:
            continue
        try:
            lines = read_lines(path)
        except (OSError, UnicodeError) as exc:
            skipped.append((path.name, str(exc)))
            continue
        documents.append(path)
        chunks.extend(split_document(path, lines))

    return documents, chunks, skipped


def terms(text):
    """中文取相邻双字，英文及数字取整词；不跨标点拼接。"""
    result = set()
    for run in TOKEN_RUN.findall(text.lower()):
        if run.isascii():
            result.add(run)
        else:
            result.update(run[i:i + 2] for i in range(len(run) - 1))
    return result


def build_index(chunks):
    index = {}
    for chunk_id, chunk in enumerate(chunks):
        searchable = f"{chunk['section']}\n{chunk['text']}"
        for term in terms(searchable):
            index.setdefault(term, []).append(chunk_id)
    return index


def retrieve(question, chunks, index, top_k=TOP_K):
    query_terms = terms(question)
    if not query_terms or top_k <= 0:
        return []

    matches = {}
    for term in query_terms:
        for chunk_id in index.get(term, []):
            matches[chunk_id] = matches.get(chunk_id, 0) + 1

    scored = []
    for chunk_id, count in matches.items():
        coverage = count / len(query_terms)
        if count >= min(2, len(query_terms)) and coverage >= MIN_COVERAGE:
            scored.append((chunk_id, coverage))

    # 分数相同时按入库顺序排列，保证重复运行的结果稳定。
    scored.sort(key=lambda hit: (-hit[1], hit[0]))
    return [(chunks[chunk_id], score) for chunk_id, score in scored[:top_k]]


def locator(chunk):
    return (
        f"{chunk['path'].name} · {chunk['section']} · "
        f"第 {chunk['paragraph']} 段 · "
        f"L{chunk['start']}-L{chunk['end']}"
    )


def print_answer(hits):
    if not hits:
        print("未检索到足够相关的片段，暂不能依据当前资料回答。")
        return
    for rank, (chunk, score) in enumerate(hits, start=1):
        print(f"[{rank}] {chunk['text']}")
        print(f"    来源：{locator(chunk)}（问题词项覆盖率 {score:.0%}）")


def citation_resolves(chunk):
    """重新读取源文件，检查引用的行号能否还原原文。"""
    try:
        lines = read_lines(chunk["path"])
    except (OSError, UnicodeError):
        return False

    start, end = chunk["start"], chunk["end"]
    return (
        1 <= start <= end <= len(lines)
        and "\n".join(lines[start - 1:end]) == chunk["text"]
    )


def main():
    ensure_samples()
    documents, chunks, skipped = load_documents()
    index = build_index(chunks)

    # 元组为：问题、预期 Top-1 来源、预期原文短语。
    # 来源为 None 表示应当拒答。
    cases = [
        (
            "周口店路线如何记录观察点？",
            "demo_周口店路线.md",
            "先填写点号、日期和位置",
        ),
        (
            "石灰岩遇稀盐酸有什么现象？",
            "demo_常见岩性描述.txt",
            "通常可见气泡",
        ),
        ("火星基地的氧气库存是多少？", None, None),
    ]

    passed = 0
    citations = 0
    resolved = 0

    for question, expected_file, expected_text in cases:
        print(f"\n问：{question}")
        hits = retrieve(question, chunks, index)
        print_answer(hits)

        if expected_file is None:
            correct = not hits
        else:
            correct = bool(
                hits
                and hits[0][0]["path"].name == expected_file
                and expected_text in hits[0][0]["text"]
            )
        passed += int(correct)
        print(f"用例检查：{'通过' if correct else '未通过'}")

        for chunk, _ in hits:
            citations += 1
            resolved += int(citation_resolves(chunk))

    print("\n=== 验证报告 ===")
    print(f"入库：成功读取 {len(documents)} 个文件，跳过 {len(skipped)} 个。")
    for name, error in skipped:
        print(f"  跳过 {name}：{error}")
    print(f"分块与索引：{len(chunks)} 个片段，{len(index)} 个不同词项。")
    print(f"检索与规则回答：{passed}/{len(cases)} 个用例符合预期。")
    print(f"引用定位：{resolved}/{citations} 条可按源文件行号还原原文。")
    ok = bool(documents and chunks and index and citations)
    ok = ok and not skipped and passed == len(cases) and resolved == citations
    print(f"端到端结果：{'通过' if ok else '未通过'}（仅验证当前数据和固定用例）。")
    print("缺数据：授权地质手册、区域调查资料、带出处的评测问答集。")
    print("难点：分块粒度、中文同义表达召回、源文档改动后的引用定位。")
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()