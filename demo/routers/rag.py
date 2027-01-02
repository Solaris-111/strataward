"""RAG 知识库问答。RAG 负责。"""
from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from .. import db, storage, utils

router = APIRouter()


@router.get("/api/documents")
def list_documents():
    with db.lock, db.database() as conn:
        documents = [
            dict(row)
            for row in conn.execute(
                """
                SELECT d.id, d.title,
                       (SELECT COUNT(*) FROM chunks WHERE doc_id = d.id) AS chunk_count
                FROM documents AS d
                ORDER BY d.rowid
                """
            )
        ]
    return utils.result(documents=documents)


@router.post("/api/documents")
async def upload_document(file: UploadFile = File(...)):
    title = utils.clean_name(file.filename, "资料.txt")
    if Path(title).suffix.lower() not in {".txt", ".md"}:
        raise HTTPException(400, "资料仅支持 UTF-8 编码的 .txt 或 .md")
    raw = await utils.read_upload(file, 128 * 1024)
    try:
        text = raw.decode("utf-8-sig").strip()
    except UnicodeDecodeError as exc:
        raise HTTPException(400, "请将资料保存为 UTF-8 编码") from exc
    if not text or "\x00" in text:
        raise HTTPException(400, "资料为空或不是有效文本")

    # 短段保持完整；长段切成 400 字窗口，相邻窗口重叠 40 字。
    chunks = []
    for paragraph in re.split(r"\n\s*\n", text):
        paragraph = re.sub(r"\s+", " ", paragraph).strip()
        if paragraph:
            chunks.extend(
                paragraph[start:start + 400]
                for start in range(0, max(1, len(paragraph) - 40), 360)
            )
    if len(chunks) > 500:
        raise HTTPException(413, "单份资料最多支持 500 个片段，请合并短段或拆分文件")
    doc = {"id": uuid4().hex, "title": title, "chunks": chunks}
    with db.lock:
        with db.database(write=True) as conn:
            if conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] >= 23:
                raise HTTPException(
                    409,
                    "资料已达上限（3 份内置 + 20 份自定义），如需重置请备份后清理运行数据库 demo/data/strataward.db",
                )
            storage.insert_document(conn, doc)
        storage.index_document(doc)
    return utils.result(document={"id": doc["id"], "title": title, "chunk_count": len(chunks)})


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=300)


@router.post("/api/ask")
def ask(body: Question):
    query = set(storage.terms(body.question))
    with db.lock, db.database() as conn:
        indexed = storage.read_indexed_documents(conn)

    frequencies = Counter()
    candidates = []
    for doc_id, title, rows in indexed:
        for number, excerpt, tokens in rows:
            hits = query & tokens
            if hits:
                frequencies.update(hits)
                candidates.append((doc_id, title, number, excerpt, hits))

    def score(candidate):
        return sum(1 / math.sqrt(frequencies[token]) for token in candidate[4])

    ranked = sorted(candidates, key=score, reverse=True)
    citations = []
    for doc_id, title, number, excerpt, _ in ranked[:3]:
        citations.append({
            "ref": len(citations) + 1,
            "doc_id": doc_id,
            "title": title,
            "chunk": number,
            "excerpt": excerpt,
        })
    if not citations:
        return utils.result(
            answer="当前资料库没有找到相关片段。请换用更具体的术语，或先上传相关资料。",
            citations=[],
        )
    answer = "从资料库检索到以下摘录：\n" + "\n".join(
        f"- {item['excerpt']} [{item['ref']}]" for item in citations
    )
    return utils.result(answer=answer, citations=citations)
