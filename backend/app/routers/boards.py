from __future__ import annotations
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.db import db_immediate, db_snapshot
from app.services import feedwrite as fw
from app.services.common import emit, now_iso, row_to_dict, rows_to_list

router = APIRouter(tags=["板卡册"])


class BoardIn(BaseModel):
    name: str = Field(min_length=1)
    timeout_sec: int = Field(default=8, ge=1, le=120)
    note: str = ""


@router.get("/板卡")
def list_boards():
    with db_snapshot() as conn:
        boards = rows_to_list(conn.execute("SELECT * FROM boards ORDER BY id").fetchall())
        for b in boards:
            state = fw.board_state(conn, b["id"])
            b["已喂灯"] = state["已喂灯"]
            b["节拍可装绿"] = state["节拍可装绿"]
            b["未落拍笔数"] = state["未落拍笔数"]
            b["开账笔数"] = state["开账笔数"]
        return boards


@router.post("/板卡")
def create_board(body: BoardIn):
    with db_immediate() as conn:
        cur = conn.execute(
            "INSERT INTO boards(name, timeout_sec, latch_state, feed_generation, last_feed_at, note) VALUES (?,?,?,?,?,?)",
            (body.name, body.timeout_sec, "开闩", 1, now_iso(), body.note),
        )
        bid = cur.lastrowid
        emit(conn, "板卡登记", f"板#{bid} {body.name}", str(bid), bid)
        return row_to_dict(conn.execute("SELECT * FROM boards WHERE id=?", (bid,)).fetchone())


@router.post("/板卡/{board_id}/撤册")
def retire_board(board_id: int):
    with db_immediate() as conn:
        b = conn.execute("SELECT * FROM boards WHERE id=?", (board_id,)).fetchone()
        if not b:
            raise HTTPException(404, "板不存在")
        open_miss = conn.execute(
            "SELECT COUNT(*) AS c FROM miss_ledgers WHERE board_id=? AND status='待补'",
            (board_id,),
        ).fetchone()["c"]
        open_win = conn.execute(
            "SELECT COUNT(*) AS c FROM reset_windows WHERE board_id=? AND status='开窗'",
            (board_id,),
        ).fetchone()["c"]
        open_ledger = conn.execute(
            "SELECT COUNT(*) AS c FROM unsettled_ledgers WHERE board_id=? AND status=?",
            (board_id, fw.LEDGER_OPEN),
        ).fetchone()["c"]
        open_claim = conn.execute(
            "SELECT COUNT(*) AS c FROM feed_claims WHERE board_id=? AND status=?",
            (board_id, fw.CLAIM_OPEN),
        ).fetchone()["c"]
        if open_miss or open_win or open_ledger or open_claim:
            raise HTTPException(409, "有未收口漏喂/复位窗/未落拍喂狗/未落拍账，拒撤")
        conn.execute("DELETE FROM boards WHERE id=?", (board_id,))
        emit(conn, "板卡撤册", f"板#{board_id} 已撤", str(board_id), board_id)
        return {"ok": True, "id": board_id}
