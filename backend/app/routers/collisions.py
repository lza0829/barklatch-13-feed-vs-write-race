from __future__ import annotations
from fastapi import APIRouter
from app.db import db_snapshot
from app.services import feedwrite as fw
from app.services.common import rows_to_list

router = APIRouter(tags=["碰撞桶"])


@router.get("/碰撞桶")
def list_collisions(board_id: int | None = None):
    with db_snapshot() as conn:
        if board_id is None:
            rows = conn.execute("SELECT * FROM collisions ORDER BY id DESC LIMIT 80").fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM collisions WHERE board_id=? ORDER BY id DESC LIMIT 80",
                (board_id,),
            ).fetchall()
        return {"计数": fw.collision_counts(conn, board_id), "行": rows_to_list(rows)}


@router.get("/碰撞桶/计数")
def collision_counts(board_id: int | None = None):
    with db_snapshot() as conn:
        return fw.collision_counts(conn, board_id)
