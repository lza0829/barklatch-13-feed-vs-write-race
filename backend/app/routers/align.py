from __future__ import annotations
from fastapi import APIRouter, HTTPException
from app.db import db_snapshot
from app.services import feedwrite as fw
from app.services.common import rows_to_list

router = APIRouter(tags=["对读屏"])


@router.get("/对读")
def align_snapshot():
    """读侧一致快照：一次读事务内取全量投影，节拍/写成/碰撞/未落拍账可互证重放。"""
    with db_snapshot() as conn:
        boards = rows_to_list(conn.execute("SELECT * FROM boards ORDER BY id").fetchall())
        lamps = {b["id"]: fw.board_state(conn, b["id"]) for b in boards}
        counts = {b["id"]: fw.collision_counts(conn, b["id"]) for b in boards}
        open_windows = rows_to_list(
            conn.execute("SELECT * FROM reset_windows WHERE status='开窗' ORDER BY id").fetchall()
        )
        open_miss = rows_to_list(
            conn.execute("SELECT * FROM miss_ledgers WHERE status='待补' ORDER BY id").fetchall()
        )
        open_ledgers = rows_to_list(
            conn.execute(
                "SELECT * FROM unsettled_ledgers WHERE status=? ORDER BY id", (fw.LEDGER_OPEN,)
            ).fetchall()
        )
        recent_feeds = rows_to_list(
            conn.execute("SELECT * FROM feed_ticks ORDER BY id DESC LIMIT 12").fetchall()
        )
        recent_writes = rows_to_list(
            conn.execute("SELECT * FROM write_attempts ORDER BY id DESC LIMIT 12").fetchall()
        )
        write_rows = rows_to_list(
            conn.execute("SELECT * FROM write_attempts WHERE result='写成' ORDER BY id DESC LIMIT 40").fetchall()
        )
        collisions_all = rows_to_list(
            conn.execute("SELECT * FROM collisions ORDER BY id DESC LIMIT 40").fetchall()
        )
        events = rows_to_list(
            conn.execute("SELECT * FROM events ORDER BY id DESC LIMIT 60").fetchall()
        )
        return {
            "板卡投影": boards,
            "节拍灯": [
                {
                    "board_id": b["id"],
                    "板名": b["name"],
                    "已喂灯": lamps[b["id"]]["已喂灯"],
                    "节拍可装绿": lamps[b["id"]]["节拍可装绿"],
                    "未落拍笔数": lamps[b["id"]]["未落拍笔数"],
                    "开账笔数": lamps[b["id"]]["开账笔数"],
                }
                for b in boards
            ],
            "开窗投影": open_windows,
            "待补漏喂": open_miss,
            "未落拍账": open_ledgers,
            "碰撞桶计数": counts,
            "碰撞桶合计": fw.collision_counts(conn),
            "碰撞桶": collisions_all,
            "近节拍": recent_feeds,
            "近写口": recent_writes,
            "写成格": write_rows,
            "事件痕": events,
            "排查顺序": fw.TRIAGE_ORDER,
            "策略": fw.get_policy(conn),
        }


@router.get("/对读/板/{board_id}")
def align_board(board_id: int):
    with db_snapshot() as conn:
        try:
            return fw.board_projection(conn, board_id)
        except fw.DomainError as e:
            raise HTTPException(e.status, e.detail)
