from __future__ import annotations
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.db import db_immediate, db_snapshot
from app.services import feedwrite as fw
from app.services.common import rows_to_list

router = APIRouter(tags=["业务写口"])


class WriteIn(BaseModel):
    board_id: int
    payload: str = Field(min_length=1, max_length=200)


@router.get("/写口")
def list_writes(board_id: int | None = None):
    with db_snapshot() as conn:
        if board_id is None:
            rows = conn.execute("SELECT * FROM write_attempts ORDER BY id DESC LIMIT 80").fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM write_attempts WHERE board_id=? ORDER BY id DESC LIMIT 80",
                (board_id,),
            ).fetchall()
        return rows_to_list(rows)


@router.post("/写口/试写")
def try_write(body: WriteIn):
    """业务写口：与喂狗同笔裁决。撞上未落拍喂狗时按选定臂处理并落碰撞桶。"""
    with db_immediate() as conn:
        try:
            result = fw.attempt_write(conn, body.board_id, body.payload)
        except fw.DomainError as e:
            raise HTTPException(e.status, e.detail)
    # 事务已提交：拒写审计与碰撞桶行必须落盘，不能被 409 回滚掉。
    if not result["ok"]:
        raise HTTPException(409, result["detail"])
    return result["write"]
