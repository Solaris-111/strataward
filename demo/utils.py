"""通用常量与工具函数。共享，基本不改。"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException, UploadFile

LABEL = "示例数据非真实实测"
MB = 1024 * 1024
KML_LIMIT = 2 * MB


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def result(**data):
    return {"label": LABEL, **data}


def clean_name(name: str | None, fallback: str):
    return (name or fallback).replace("\\", "/").rsplit("/", 1)[-1][:160] or fallback


async def read_upload(file: UploadFile, limit: int):
    try:
        data = await file.read(limit + 1)
    finally:
        await file.close()
    if not data:
        raise HTTPException(400, "文件为空")
    if len(data) > limit:
        raise HTTPException(413, f"文件过大，最多允许 {limit // 1024} KiB")
    return data
