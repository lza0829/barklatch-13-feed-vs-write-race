from __future__ import annotations
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from app.db import db, db_immediate, db_snapshot
from app.services import feedwrite as fw
from app.services.common import emit, rows_to_list

router = APIRouter(tags=["板规"])


class SettingIn(BaseModel):
    key: str
    value: str


@router.get("/板规")
def list_settings():
    with db_snapshot() as conn:
        return rows_to_list(conn.execute("SELECT * FROM settings ORDER BY key").fetchall())


@router.post("/板规")
def upsert_setting(body: SettingIn):
    with db_immediate() as conn:
        if body.key == fw.POLICY_KEY and body.value not in fw.ARMS:
            raise HTTPException(422, f"feed_write_policy 只能是 {'/'.join(fw.ARMS)}")
        conn.execute(
            "INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (body.key, body.value),
        )
        emit(conn, "板规", f"{body.key}={body.value}")
        return {"key": body.key, "value": body.value}


@router.get("/事件")
def list_events(limit: int = 60, board_id: int | None = None):
    with db_snapshot() as conn:
        if board_id is None:
            rows = conn.execute("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM events WHERE board_id=? ORDER BY id LIMIT ?", (board_id, limit)
            ).fetchall()
        return rows_to_list(rows)
