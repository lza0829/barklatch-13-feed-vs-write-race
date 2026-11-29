"""喂写抢锁半截的并发夹具：线程级真抢锁，而不是顺序调用。

TestClient 的请求由同一 portal 串行化，未必真的并发。此夹具直接打服务层的
BEGIN IMMEDIATE 事务，用 Barrier 把「启拍」与「试写」顶到同一毫秒抢锁，
断言抢锁半截不会产生双成或半截脏双态。
"""
from __future__ import annotations

import os
import tempfile
import threading

import pytest


@pytest.fixture()
def env(monkeypatch):
    tmpdir = tempfile.mkdtemp(prefix="barklatch-race-")
    monkeypatch.setenv("BARKLATCH_DB", os.path.join(tmpdir, "race.db"))
    from app.db import close_all, db, db_immediate
    from app.seed import seed_if_empty
    from app.services import feedwrite as fw

    close_all()
    seed_if_empty()
    yield fw, db, db_immediate
    close_all()


def _set_policy(fw, db, arm):
    with db() as conn:
        conn.execute(
            "INSERT INTO settings(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (fw.POLICY_KEY, arm),
        )


def _race(env, threads_spec):
    """threads_spec: list of (name, fn)。用 Barrier 同步起跑，返回 {name: result}。"""
    fw, db, db_immediate = env
    barrier = threading.Barrier(len(threads_spec))
    results = {}
    errors = {}

    def runner(name, fn):
        try:
            barrier.wait(timeout=10)
            results[name] = fn()
        except Exception as e:  # noqa: BLE001 - 夹具需要捕获一切以断言
            errors[name] = e

    threads = [threading.Thread(target=runner, args=(n, f)) for n, f in threads_spec]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=40)
    return results, errors


def _open_feed(fw, db_immediate, bid):
    with db_immediate() as conn:
        return fw.open_feed(conn, bid)


def _write(fw, db_immediate, bid, payload):
    with db_immediate() as conn:
        return fw.attempt_write(conn, bid, payload)


def test_race_block_arm_never_double_success(env):
    fw, db, db_immediate = env
    _set_policy(fw, db, "挡写")
    bid = 1

    results, errors = _race(
        env,
        [
            ("feed", lambda: _open_feed(fw, db_immediate, bid)),
            ("write", lambda: _write(fw, db_immediate, bid, "race")),
        ],
    )
    assert not errors, errors

    with db() as conn:
        counts = fw.collision_counts(conn, bid)
        claims = conn.execute(
            "SELECT COUNT(*) c FROM feed_claims WHERE board_id=? AND status=?", (bid, fw.CLAIM_OPEN)
        ).fetchone()["c"]
        writes = conn.execute(
            "SELECT COUNT(*) c FROM write_attempts WHERE board_id=? AND result='写成' AND payload='race'",
            (bid,),
        ).fetchone()["c"]
        ledgers = conn.execute(
            "SELECT COUNT(*) c FROM unsettled_ledgers WHERE board_id=? AND status=?", (bid, fw.LEDGER_OPEN)
        ).fetchone()["c"]

    # 抢锁只有两种顺序：写先落（无碰撞、无开账）或喂先占（拒写+挡写碰撞）。
    if counts["挡写"]:
        assert results["write"]["ok"] is False
        assert writes == 0
    else:
        assert results["write"]["ok"] is True
        assert writes == 1
    # 绝不双成；挡写臂不挂账；至多一笔未落拍喂狗
    assert counts["双成"] == 0
    assert counts["挂账"] == 0
    assert ledgers == 0
    assert claims <= 1


def test_race_ledger_arm_never_double_success(env):
    fw, db, db_immediate = env
    _set_policy(fw, db, "挂账")
    bid = 2

    results, errors = _race(
        env,
        [
            ("feed", lambda: _open_feed(fw, db_immediate, bid)),
            ("write", lambda: _write(fw, db_immediate, bid, "race")),
        ],
    )
    assert not errors, errors

    with db() as conn:
        counts = fw.collision_counts(conn, bid)
        ledger_open = conn.execute(
            "SELECT COUNT(*) c FROM unsettled_ledgers WHERE board_id=? AND status=?",
            (bid, fw.LEDGER_OPEN),
        ).fetchone()["c"]
        writes = conn.execute(
            "SELECT COUNT(*) c FROM write_attempts WHERE board_id=? AND result='写成' AND payload='race'",
            (bid,),
        ).fetchone()["c"]

    if counts["挂账"]:
        # 撞上未落拍：写成 + 挂账，二者一一对应
        assert results["write"]["ok"] is True
        assert writes == 1
        assert ledger_open == 1
    else:
        # 写先落，未撞
        assert writes == 1
        assert ledger_open == 0
    assert counts["双成"] == 0
    assert counts["挡写"] == 0


def test_many_writers_vs_one_feed_consistent(env):
    """多写手对一笔喂中叠发：计数与账目自洽，绝不双成。"""
    fw, db, db_immediate = env
    _set_policy(fw, db, "挂账")
    bid = 3
    _open_feed(fw, db_immediate, bid)

    results, errors = _race(
        env,
        [(f"w{i}", (lambda i=i: _write(fw, db_immediate, bid, f"p{i}"))) for i in range(8)],
    )
    assert not errors, errors

    with db() as conn:
        counts = fw.collision_counts(conn, bid)
        written = conn.execute(
            "SELECT COUNT(*) c FROM write_attempts WHERE board_id=? AND result='写成'", (bid,)
        ).fetchone()["c"]
        ledgers = conn.execute(
            "SELECT COUNT(*) c FROM unsettled_ledgers WHERE board_id=? AND status=?", (bid, fw.LEDGER_OPEN)
        ).fetchone()["c"]

    # 每笔写要么落账，要么经写成；挂账数 == 开账数 == 写成数，且无挡写/无双成
    assert counts["挂账"] == 8
    assert counts["挡写"] == 0
    assert counts["双成"] == 0
    assert written == 8
    assert ledgers == 8


def test_block_arm_writer_waits_on_feed_lock_then_refuses(env):
    """确定性抢锁：喂狗先持 BEGIN IMMEDIATE 写锁，写口阻塞其后，
    拿到锁时必须重新读到「未落拍」并整笔拒写——不得读到旧快照放行。"""
    fw, db, db_immediate = env
    _set_policy(fw, db, "挡写")
    bid = 1

    feed_conn = None
    started = threading.Event()
    result = {}

    def writer():
        started.wait(timeout=5)
        result["write"] = _write(fw, db_immediate, bid, "waited")

    t = threading.Thread(target=writer)
    t.start()

    with db_immediate() as conn:  # 喂狗先占写锁
        fw.open_feed(conn, bid)
        started.set()
        # 写手此刻阻塞在 BEGIN IMMEDIATE，直到本事务提交
        import time

        time.sleep(0.2)
    t.join(timeout=20)

    assert result["write"]["ok"] is False
    with db() as conn:
        counts = fw.collision_counts(conn, bid)
        written = conn.execute(
            "SELECT COUNT(*) c FROM write_attempts WHERE board_id=? AND result='写成'", (bid,)
        ).fetchone()["c"]
    assert counts == {"挡写": 1, "挂账": 0, "总": 1, "双成": 0}
    assert written == 0

