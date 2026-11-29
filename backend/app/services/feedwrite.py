"""喂狗与业务写的同笔裁决。

术语对照（读侧/写侧同名）：
- 喂狗节拍（feed_ticks）：已落拍的节拍流水，一笔记一行。
- 未落拍喂狗（feed_claim，喂中）：已启拍、尚未收口落拍的喂狗。
- 未落拍账（unsettled_ledger）：喂未收口期间写口落下的「写成未喂」缺口账，必须可核、可消。
- 碰撞桶（collisions）：每一次「喂中叠发写」的裁决记录，只能是 挡写 或 挂账，绝不记双成。
- 节拍灯（板卡册已喂灯）：已喂 / 待落拍 / 写成未喂。

两臂（由板规 feed_write_policy 全局选定，交错处不再逐笔征求）：
- 挡写：喂未收口 → 写口整笔失败，结果 拒写，不进写成，碰撞桶记 挡写。
- 挂账：喂未收口 → 写口写成，但挂 未落拍账；板卡册露 写成未喂；缺口关闭前节拍灯不得回填 已喂。
"""
from __future__ import annotations

import uuid
from app.services.common import emit, now_iso, row_to_dict, rows_to_list

POLICY_KEY = "feed_write_policy"
ARM_BLOCK = "挡写"
ARM_LEDGER = "挂账"
ARMS = (ARM_BLOCK, ARM_LEDGER)
DEFAULT_POLICY = ARM_BLOCK

CLAIM_OPEN = "未落拍"
CLAIM_SETTLED = "已落拍"
LEDGER_OPEN = "开账"
LEDGER_CLOSED = "已消"

LAMP_FED = "已喂"
LAMP_PENDING = "待落拍"
LAMP_WRITTEN_UNFED = "写成未喂"
LAMP_UNFED = "未喂"

# 对读屏「排查顺序」——先数碰撞桶，再看写回执，再看节拍灯，再看未落拍账戳，最后看近节拍。
TRIAGE_ORDER = ["碰撞桶计数", "写回执", "节拍灯", "未落拍账戳", "对读近节拍"]


class DomainError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def get_policy(conn) -> str:
    row = conn.execute("SELECT value FROM settings WHERE key=?", (POLICY_KEY,)).fetchone()
    value = row["value"] if row else DEFAULT_POLICY
    return value if value in ARMS else DEFAULT_POLICY


def _board_or_404(conn, board_id: int) -> dict:
    board = conn.execute("SELECT * FROM boards WHERE id=?", (board_id,)).fetchone()
    if not board:
        raise DomainError(404, "板不存在")
    return row_to_dict(board)


def _open_claim(conn, board_id: int) -> dict:
    return row_to_dict(
        conn.execute(
            "SELECT * FROM feed_claims WHERE board_id=? AND status=? ORDER BY id DESC LIMIT 1",
            (board_id, CLAIM_OPEN),
        ).fetchone()
    )


def _open_ledgers(conn, board_id: int) -> list[dict]:
    return rows_to_list(
        conn.execute(
            "SELECT * FROM unsettled_ledgers WHERE board_id=? AND status=? ORDER BY id",
            (board_id, LEDGER_OPEN),
        ).fetchall()
    )


def board_state(conn, board_id: int) -> dict:
    """节拍灯与缺口投影：任何未落拍账开着，灯不得回填 已喂。"""
    open_claim = _open_claim(conn, board_id)
    ledgers = _open_ledgers(conn, board_id)
    last_tick = row_to_dict(
        conn.execute(
            "SELECT * FROM feed_ticks WHERE board_id=? ORDER BY id DESC LIMIT 1",
            (board_id,),
        ).fetchone()
    )
    if ledgers:
        lamp = LAMP_WRITTEN_UNFED
    elif open_claim:
        lamp = LAMP_PENDING
    elif last_tick:
        lamp = LAMP_FED
    else:
        lamp = LAMP_UNFED
    return {
        "已喂灯": lamp,
        "未落拍喂狗": open_claim,
        "未落拍账": ledgers,
        "未落拍笔数": 1 if open_claim else 0,
        "开账笔数": len(ledgers),
        "最近节拍": last_tick,
        "节拍可装绿": lamp == LAMP_FED,
    }


def _insert_claim(conn, board_id: int, generation: int, source: str, note: str | None) -> dict:
    token = uuid.uuid4().hex
    cur = conn.execute(
        "INSERT INTO feed_claims(board_id, generation, status, claim_token, opened_at, source, note)"
        " VALUES (?,?,?,?,?,?,?)",
        (board_id, generation, CLAIM_OPEN, token, now_iso(), source, note),
    )
    return row_to_dict(conn.execute("SELECT * FROM feed_claims WHERE id=?", (cur.lastrowid,)).fetchone())


def _settle_claim_row(conn, claim: dict) -> dict:
    """把一笔未落拍喂狗收口：落拍成节拍，并消掉本板未落拍账。"""
    now = now_iso()
    tick = conn.execute(
        "INSERT INTO feed_ticks(board_id, generation, at, source, claim_id) VALUES (?,?,?,?,?)",
        (claim["board_id"], claim["generation"], now, claim["source"], claim["id"]),
    )
    tick_id = tick.lastrowid
    conn.execute("UPDATE boards SET last_feed_at=? WHERE id=?", (now, claim["board_id"]))
    conn.execute(
        "UPDATE feed_claims SET status=?, settled_at=? WHERE id=?",
        (CLAIM_SETTLED, now, claim["id"]),
    )
    conn.execute(
        "UPDATE unsettled_ledgers SET status=?, closed_at=?, settled_by_feed_id=?"
        " WHERE board_id=? AND status=?",
        (LEDGER_CLOSED, now, tick_id, claim["board_id"], LEDGER_OPEN),
    )
    emit(
        conn,
        "喂狗落拍",
        f"板#{claim['board_id']} 世代{claim['generation']} 落拍，收口未落拍账",
        str(claim["id"]),
        claim["board_id"],
    )
    return row_to_dict(conn.execute("SELECT * FROM feed_ticks WHERE id=?", (tick_id,)).fetchone())


def open_feed(conn, board_id: int, source: str = "人工") -> dict:
    """启拍：进入喂中（未落拍），此窗口内写口会被裁决。"""
    board = _board_or_404(conn, board_id)
    if board["latch_state"] == "已扳闩":
        raise DomainError(409, "已扳闩，须先走恢复再喂狗")
    if _open_claim(conn, board_id):
        raise DomainError(409, "本板已有未落拍喂狗，先落拍再启拍")
    claim = _insert_claim(conn, board_id, board["feed_generation"], source, "启拍")
    emit(conn, "喂狗启拍", f"板#{board_id} 世代{board['feed_generation']} 喂中（未落拍）", str(claim["id"]), board_id)
    return claim


def settle_feed(conn, board_id: int, claim_token: str | None = None) -> dict:
    """落拍：把未落拍喂狗收口为节拍，并消未落拍账（写成后补喂消账）。"""
    _board_or_404(conn, board_id)
    if claim_token:
        claim = row_to_dict(
            conn.execute(
                "SELECT * FROM feed_claims WHERE board_id=? AND claim_token=?",
                (board_id, claim_token),
            ).fetchone()
        )
        if not claim:
            raise DomainError(404, "喂狗凭证不存在")
        if claim["status"] != CLAIM_OPEN:
            raise DomainError(409, "该喂狗已落拍，勿重复收口")
    else:
        claim = _open_claim(conn, board_id)
        if not claim:
            raise DomainError(409, "无未落拍喂狗可落拍")
    return _settle_claim_row(conn, claim)


def feed_once(conn, board_id: int, source: str = "人工") -> dict:
    """一记喂狗：启拍与落拍同笔完成，不对外暴露未落拍窗口。"""
    board = _board_or_404(conn, board_id)
    if board["latch_state"] == "已扳闩":
        raise DomainError(409, "已扳闩，须先走恢复再喂狗")
    if _open_claim(conn, board_id):
        raise DomainError(409, "本板已有未落拍喂狗，先落拍再喂狗")
    claim = _insert_claim(conn, board_id, board["feed_generation"], source, "一记喂狗")
    tick = _settle_claim_row(conn, claim)
    emit(conn, "喂狗", f"板#{board_id} 世代{board['feed_generation']} 来源{source}", str(tick["id"]), board_id)
    return tick


def _record_refusal(conn, board_id: int, payload: str, note: str, kind: str) -> dict:
    cur = conn.execute(
        "INSERT INTO write_attempts(board_id, payload, result, at, note) VALUES (?,?,?,?,?)",
        (board_id, payload, "拒写", now_iso(), note),
    )
    emit(conn, kind, f"板#{board_id} {note}", str(cur.lastrowid), board_id)
    return row_to_dict(conn.execute("SELECT * FROM write_attempts WHERE id=?", (cur.lastrowid,)).fetchone())


def attempt_write(conn, board_id: int, payload: str) -> dict:
    """业务写口：复位窗/扳闩门槛之后，对抗未落拍喂狗做同笔裁决。

    返回 {"ok": bool, "write": row, "detail": str, ...}。ok=False 时已提交审计（拒写/碰撞），
    由路由层转成 409；业务写成本身未发生。
    """
    board = _board_or_404(conn, board_id)
    now = now_iso()
    win = conn.execute(
        "SELECT * FROM reset_windows WHERE board_id=? AND status='开窗' ORDER BY id DESC LIMIT 1",
        (board_id,),
    ).fetchone()
    if win and win["forbid_write"]:
        row = _record_refusal(conn, board_id, payload, "复位窗内禁业务写", "拒写")
        return {"ok": False, "detail": "复位窗内禁业务写", "write": row}
    if board["latch_state"] == "已扳闩" and not win:
        row = _record_refusal(conn, board_id, payload, "已扳闩且无开窗记录", "拒写")
        return {"ok": False, "detail": "已扳闩，禁止业务写", "write": row}

    claim = _open_claim(conn, board_id)
    if not claim:
        cur = conn.execute(
            "INSERT INTO write_attempts(board_id, payload, result, at, note) VALUES (?,?,?,?,?)",
            (board_id, payload, "写成", now, "开闩放行"),
        )
        emit(conn, "业务写", f"板#{board_id} 写成", str(cur.lastrowid), board_id)
        return {"ok": True, "write": row_to_dict(conn.execute("SELECT * FROM write_attempts WHERE id=?", (cur.lastrowid,)).fetchone())}

    # 喂中叠发写：同笔裁决，两臂结论分列。
    arm = get_policy(conn)
    if arm == ARM_BLOCK:
        row = _record_refusal(
            conn, board_id, payload,
            f"喂狗未落拍（claim#{claim['id']}），挡写整笔失败",
            "拒写",
        )
        col = conn.execute(
            "INSERT INTO collisions(board_id, at, arm, outcome, claim_id, write_id, detail)"
            " VALUES (?,?,?,?,?,?,?)",
            (board_id, now, ARM_BLOCK, "挡写", claim["id"], row["id"], "未落拍喂狗挡住业务写，未进写成"),
        )
        emit(conn, "碰撞", f"板#{board_id} 挡写：喂未收口，写口整笔失败", str(col.lastrowid), board_id)
        return {
            "ok": False,
            "detail": "喂狗未落拍，业务写整笔失败（挡写臂）",
            "write": row,
            "collision": row_to_dict(conn.execute("SELECT * FROM collisions WHERE id=?", (col.lastrowid,)).fetchone()),
            "arm": arm,
        }

    # 挂账臂：写口先落，挂未落拍账，写成未喂。
    cur = conn.execute(
        "INSERT INTO write_attempts(board_id, payload, result, at, note) VALUES (?,?,?,?,?)",
        (board_id, payload, "写成", now, f"喂狗未落拍（claim#{claim['id']}）挂账落写"),
    )
    write_row = row_to_dict(conn.execute("SELECT * FROM write_attempts WHERE id=?", (cur.lastrowid,)).fetchone())
    ledger = conn.execute(
        "INSERT INTO unsettled_ledgers(board_id, claim_id, write_id, status, opened_at, detail)"
        " VALUES (?,?,?,?,?,?)",
        (board_id, claim["id"], write_row["id"], LEDGER_OPEN, now, "写成未喂：喂狗未落拍，写口先落"),
    )
    ledger_row = row_to_dict(conn.execute("SELECT * FROM unsettled_ledgers WHERE id=?", (ledger.lastrowid,)).fetchone())
    col = conn.execute(
        "INSERT INTO collisions(board_id, at, arm, outcome, claim_id, write_id, ledger_id, detail)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (board_id, now, ARM_LEDGER, "挂账", claim["id"], write_row["id"], ledger_row["id"], "写口先落并挂未落拍账"),
    )
    emit(conn, "碰撞", f"板#{board_id} 挂账：写口先落，挂未落拍账#{ledger_row['id']}", str(col.lastrowid), board_id)
    return {
        "ok": True,
        "detail": "写口先落并挂未落拍账（挂账臂）",
        "write": write_row,
        "ledger": ledger_row,
        "collision": row_to_dict(conn.execute("SELECT * FROM collisions WHERE id=?", (col.lastrowid,)).fetchone()),
        "arm": arm,
    }


def collision_counts(conn, board_id: int | None = None) -> dict:
    where = "WHERE board_id=?" if board_id is not None else ""
    params = (board_id,) if board_id is not None else ()
    rows = conn.execute(
        f"SELECT outcome, COUNT(*) AS c FROM collisions {where} GROUP BY outcome", params
    ).fetchall()
    counts = {"挡写": 0, "挂账": 0}
    for r in rows:
        counts[r["outcome"]] = r["c"]
    total = counts["挡写"] + counts["挂账"]
    # 双成恒为零：碰撞桶只在 挡写 / 挂账 两种裁决下落行。
    return {"挡写": counts["挡写"], "挂账": counts["挂账"], "总": total, "双成": 0}


def recent_ticks(conn, board_id: int | None = None, limit: int = 12) -> list[dict]:
    if board_id is None:
        rows = conn.execute("SELECT * FROM feed_ticks ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM feed_ticks WHERE board_id=? ORDER BY id DESC LIMIT ?",
            (board_id, limit),
        ).fetchall()
    out = []
    for row in rows:
        item = dict(row)
        state = board_state(conn, item["board_id"])
        item["节拍灯"] = state["已喂灯"]
        # 未落拍账开着时，近节拍不得装绿。
        item["装绿"] = bool(state["节拍可装绿"])
        item["装绿说明"] = "可装绿" if state["节拍可装绿"] else f"禁绿（{state['已喂灯']}）"
        out.append(item)
    return out


def interleaved_events(conn, board_id: int, limit: int = 60) -> list[dict]:
    return rows_to_list(
        conn.execute(
            "SELECT * FROM events WHERE board_id=? ORDER BY id LIMIT ?",
            (board_id, limit),
        ).fetchall()
    )


def board_projection(conn, board_id: int) -> dict:
    board = _board_or_404(conn, board_id)
    state = board_state(conn, board_id)
    shields = row_to_dict(
        conn.execute(
            "SELECT * FROM reset_windows WHERE board_id=? ORDER BY id DESC LIMIT 1", (board_id,)
        ).fetchone()
    )
    miss = row_to_dict(
        conn.execute(
            "SELECT * FROM miss_ledgers WHERE board_id=? ORDER BY id DESC LIMIT 1", (board_id,)
        ).fetchone()
    )
    return {
        "板": board,
        **state,
        "最近复位窗": shields,
        "最近漏喂": miss,
        "碰撞桶": rows_to_list(
            conn.execute("SELECT * FROM collisions WHERE board_id=? ORDER BY id", (board_id,)).fetchall()
        ),
        "碰撞计数": collision_counts(conn, board_id),
        "未落拍账全量": rows_to_list(
            conn.execute("SELECT * FROM unsettled_ledgers WHERE board_id=? ORDER BY id", (board_id,)).fetchall()
        ),
        "节拍流水": rows_to_list(
            conn.execute("SELECT * FROM feed_ticks WHERE board_id=? ORDER BY id", (board_id,)).fetchall()
        ),
        "写成格": rows_to_list(
            conn.execute(
                "SELECT * FROM write_attempts WHERE board_id=? AND result='写成' ORDER BY id", (board_id,)
            ).fetchall()
        ),
        "近节拍": recent_ticks(conn, board_id, 12),
        "近写口": rows_to_list(
            conn.execute(
                "SELECT * FROM write_attempts WHERE board_id=? ORDER BY id DESC LIMIT 12", (board_id,)
            ).fetchall()
        ),
        "事件痕": interleaved_events(conn, board_id),
        "排查顺序": TRIAGE_ORDER,
        "可重放": True,
    }
