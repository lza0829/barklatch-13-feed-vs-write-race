from __future__ import annotations
from fastapi import APIRouter
from app.db import db_snapshot
from app.services import feedwrite as fw
from app.services.common import rows_to_list

router = APIRouter(tags=["未落拍账"])


@router.get("/未落拍账")
def list_ledgers(board_id: int | None = None, status: str | None = None):
    with db_snapshot() as conn:
        clauses, params = [], []
        if board_id is not None:
            clauses.append("board_id=?")
            params.append(board_id)
        if status is not None:
            clauses.append("status=?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"SELECT * FROM unsettled_ledgers {where} ORDER BY id DESC LIMIT 80", params
        ).fetchall()
        return rows_to_list(rows)


@router.get("/未落拍账/开账")
def open_ledgers():
    with db_snapshot() as conn:
        return rows_to_list(
            conn.execute(
                "SELECT * FROM unsettled_ledgers WHERE status=? ORDER BY id", (fw.LEDGER_OPEN,)
            ).fetchall()
        )
