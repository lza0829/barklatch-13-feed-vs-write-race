from __future__ import annotations
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.db import db, db_immediate, db_snapshot
from app.services import feedwrite as fw
from app.services.common import rows_to_list

router = APIRouter(tags=["喂狗节拍"])


class FeedIn(BaseModel):
    board_id: int
    source: str = Field(default="人工")


class SettleIn(BaseModel):
    board_id: int
    claim_token: str | None = None


def _run(callable_):
    try:
        return callable_()
    except fw.DomainError as e:
        raise HTTPException(e.status, e.detail)


@router.get("/节拍")
def list_ticks(board_id: int | None = None):
    with db_snapshot() as conn:
        if board_id is None:
            rows = conn.execute("SELECT * FROM feed_ticks ORDER BY id DESC LIMIT 80").fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM feed_ticks WHERE board_id=? ORDER BY id DESC LIMIT 80",
                (board_id,),
            ).fetchall()
        return rows_to_list(rows)


@router.post("/节拍/喂狗")
def feed(body: FeedIn):
    """一记喂狗：启拍与落拍同笔完成，适合无交错的常规喂狗。"""
    with db_immediate() as conn:
        return _run(lambda: fw.feed_once(conn, body.board_id, body.source))


@router.post("/节拍/启拍")
def open_feed(body: FeedIn):
    """启拍进入喂中（未落拍）。此窗口内业务写会被同笔裁决。"""
    with db_immediate() as conn:
        claim = _run(lambda: fw.open_feed(conn, body.board_id, body.source))
        return {"喂狗": claim, "板态": fw.board_state(conn, body.board_id)}


@router.post("/节拍/落拍")
def settle_feed(body: SettleIn):
    """落拍收口：把未落拍喂狗落成节拍，并消掉本板未落拍账（写成后补喂）。"""
    with db_immediate() as conn:
        tick = _run(lambda: fw.settle_feed(conn, body.board_id, body.claim_token))
        return {"节拍": tick, "板态": fw.board_state(conn, body.board_id)}


@router.get("/节拍/未落拍")
def open_claims(board_id: int | None = None):
    with db_snapshot() as conn:
        if board_id is None:
            rows = conn.execute(
                "SELECT * FROM feed_claims WHERE status=? ORDER BY id DESC LIMIT 80",
                (fw.CLAIM_OPEN,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM feed_claims WHERE board_id=? ORDER BY id DESC LIMIT 80",
                (board_id,),
            ).fetchall()
        return rows_to_list(rows)
