"""危险标记。后端1 负责。"""
from __future__ import annotations

from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import db, storage, utils

router = APIRouter()


class Hazard(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    note: str = Field(default="", max_length=500)
    lat: float = Field(ge=-90, le=90, allow_inf_nan=False)
    lon: float = Field(ge=-180, le=180, allow_inf_nan=False)


@router.post("/api/hazards", status_code=201)
def add_hazard(body: Hazard):
    title = body.title.strip()
    if not title:
        raise HTTPException(400, "请填写危险标记名称")
    hazard = {
        "id": uuid4().hex,
        "title": title,
        "note": body.note.strip(),
        "lat": body.lat,
        "lon": body.lon,
        "created_at": utils.now(),
    }
    storage.append_limited("hazards", hazard, 200)
    return utils.result(hazard=hazard)


@router.get("/api/hazards")
def list_hazards():
    with db.lock, db.database() as conn:
        return utils.result(hazards=list(reversed(storage.read_hazards(conn))))
