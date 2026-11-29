"""喂狗闩 · 喂写同笔裁决矩阵。

覆盖：
- 先喂后写 / 先写后喂 / 双人并发
- 半截脏双态回滚 / 喂失败后写口是否自动放行
- 写成未喂缺口关闭后节拍是否回填
- 未落拍账下对读近节拍是否装绿
- 两条臂（挡写 / 挂账）结论分开验
- 碰撞桶不计双成
- 喂写抢锁与写成后补喂消未落拍（独立夹具）
"""
from __future__ import annotations

import os
import tempfile
import threading

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(monkeypatch):
    tmpdir = tempfile.mkdtemp(prefix="barklatch-test-")
    db_path = os.path.join(tmpdir, "test.db")
    monkeypatch.setenv("BARKLATCH_DB", db_path)
    # 库路径运行期解析，每用例切独立临时库；先清掉本线程缓存连接，避免串库。
    from app.db import close_all
    close_all()
    import app.seed as app_seed
    import app.main as app_main

    app_seed.seed_if_empty()
    with TestClient(app_main.app) as c:
        yield c
    close_all()


def _policy(client, arm):
    r = client.post("/api/板规", json={"key": "feed_write_policy", "value": arm})
    assert r.status_code == 200, r.text


def _board(client, board_id):
    return next(b for b in client.get("/api/板卡").json() if b["id"] == board_id)


# ---------------------------------------------------------------- 挡写臂


def test_block_arm_write_fails_whole_transaction(client):
    _policy(client, "挡写")
    assert client.post("/api/节拍/启拍", json={"board_id": 1}).status_code == 200

    r = client.post("/api/写口/试写", json={"board_id": 1, "payload": "cfg"})
    assert r.status_code == 409
    assert "挡写" in r.json()["detail"]

    writes = client.get("/api/写口?board_id=1").json()
    assert [w["result"] for w in writes] == ["拒写"]
    # 不得进写成格
    proj = client.get("/api/对读/板/1").json()
    assert proj["写成格"] == []
    # 碰撞桶记挡写、不计双成
    counts = client.get("/api/碰撞桶/计数?board_id=1").json()
    assert counts == {"挡写": 1, "挂账": 0, "总": 1, "双成": 0}


def test_block_arm_settle_then_write_succeeds(client):
    _policy(client, "挡写")
    client.post("/api/节拍/启拍", json={"board_id": 1})
    assert client.post("/api/写口/试写", json={"board_id": 1, "payload": "a"}).status_code == 409
    assert client.post("/api/节拍/落拍", json={"board_id": 1}).status_code == 200
    r = client.post("/api/写口/试写", json={"board_id": 1, "payload": "b"})
    assert r.status_code == 200 and r.json()["result"] == "写成"


# ---------------------------------------------------------------- 挂账臂


def test_ledger_arm_write_lands_and_posts_ledger(client):
    _policy(client, "挂账")
    client.post("/api/节拍/启拍", json={"board_id": 2})

    r = client.post("/api/写口/试写", json={"board_id": 2, "payload": "cfg"})
    assert r.status_code == 200 and r.json()["result"] == "写成"

    open_ledgers = client.get("/api/未落拍账/开账").json()
    assert len(open_ledgers) == 1
    assert open_ledgers[0]["board_id"] == 2

    counts = client.get("/api/碰撞桶/计数?board_id=2").json()
    assert counts == {"挡写": 0, "挂账": 1, "总": 1, "双成": 0}


def test_ledger_arm_lamp_never_backfills_until_gap_closed(client):
    _policy(client, "挂账")
    client.post("/api/节拍/启拍", json={"board_id": 2})
    client.post("/api/写口/试写", json={"board_id": 2, "payload": "cfg"})

    # 写成未喂：灯不得回填已喂
    assert _board(client, 2)["已喂灯"] == "写成未喂"
    assert _board(client, 2)["节拍可装绿"] is False
    # 对读近节拍不得装绿
    align = client.get("/api/对读").json()
    lamp = next(x for x in align["节拍灯"] if x["board_id"] == 2)
    assert lamp["已喂灯"] == "写成未喂" and lamp["节拍可装绿"] is False
    proj = client.get("/api/对读/板/2").json()
    assert proj["近节拍"], "应有既有节拍可对读"
    assert all(t["装绿"] is False and t["节拍灯"] == "写成未喂" for t in proj["近节拍"])

    # 补喂落拍消账后，灯才回填
    assert client.post("/api/节拍/落拍", json={"board_id": 2}).status_code == 200
    assert client.get("/api/未落拍账/开账").json() == []
    assert _board(client, 2)["已喂灯"] == "已喂"


# ---------------------------------------------------------------- 先写后喂


def test_write_before_feed_no_collision(client):
    _policy(client, "挡写")
    r = client.post("/api/写口/试写", json={"board_id": 3, "payload": "x"})
    assert r.status_code == 200
    # 先写后喂不构成碰撞
    assert client.get("/api/碰撞桶/计数?board_id=3").json()["总"] == 0
    assert client.post("/api/节拍/喂狗", json={"board_id": 3}).status_code == 200


# ---------------------------------------------------------------- 双人并发


def test_two_people_concurrent_feed_vs_write(client):
    """双人并发：启拍与写并发，必须只有一个未落拍喂狗、碰撞计数自洽、绝不双成。"""
    _policy(client, "挡写")
    results = {}

    def feeder():
        results["feed"] = client.post("/api/节拍/启拍", json={"board_id": 1}).status_code

    def writer():
        results["write"] = client.post("/api/写口/试写", json={"board_id": 1, "payload": "con"}).status_code

    t1 = threading.Thread(target=feeder)
    t2 = threading.Thread(target=writer)
    t1.start(); t2.start(); t1.join(); t2.join()

    counts = client.get("/api/碰撞桶/计数?board_id=1").json()
    assert counts["双成"] == 0
    # 若写撞上未落拍，必是拒写并计碰撞；否则写先落无碰撞。两者不得同时成立。
    if counts["挡写"]:
        assert results["write"] == 409
    else:
        assert results["write"] == 200
    # 未落拍喂狗至多一笔
    claims = client.get("/api/节拍/未落拍?board_id=1").json()
    assert len(claims) <= 1


def test_double_open_feed_rejected(client):
    _policy(client, "挡写")
    assert client.post("/api/节拍/启拍", json={"board_id": 1}).status_code == 200
    assert client.post("/api/节拍/启拍", json={"board_id": 1}).status_code == 409


# ---------------------------------------------------------------- 半截脏双态回滚


def test_half_written_dirty_state_rolls_back(client):
    """半截脏：喂中写失败（挡写），不得留下「已喂非写成」或「写成空节拍」。"""
    _policy(client, "挡写")
    client.post("/api/节拍/启拍", json={"board_id": 1})
    client.post("/api/写口/试写", json={"board_id": 1, "payload": "dirty"})

    proj = client.get("/api/对读/板/1").json()
    # 已喂但未落拍：灯=待落拍，不是已喂；写成格为空
    assert proj["已喂灯"] == "待落拍"
    assert proj["写成格"] == []
    # 未落拍喂狗仍在（未收口），未落拍账必须为空（挡写臂不挂账）
    assert proj["未落拍喂狗"]["status"] == "未落拍"
    assert proj["未落拍账"] == []
    # 碰撞桶与未落拍账字段互相自洽
    assert proj["碰撞计数"]["挡写"] == 1 and proj["碰撞计数"]["双成"] == 0


# ---------------------------------------------------------------- 喂失败后写口是否自动放行


@pytest.fixture()
def feeder_failure_client(client):
    """独立夹具：喂狗失败（已扳闩）后，写口不得因「喂没成」被错误自动放行/挡死。"""
    _policy(client, "挡写")
    assert client.post("/api/闩/扳闩", json={"board_id": 1, "reason": "超时"}).status_code == 200
    return client


def test_write_after_feed_failure_is_governed_by_latch_not_feed(feeder_failure_client):
    c = feeder_failure_client
    # 已扳闩：喂狗失败
    assert c.post("/api/节拍/喂狗", json={"board_id": 1}).status_code == 409
    # 写口此时按扳闩/复位窗规则拒写，而不是按「喂失败」放行
    r = c.post("/api/写口/试写", json={"board_id": 1, "payload": "after-fail"})
    assert r.status_code == 409
    assert "复位窗" in r.json()["detail"] or "扳闩" in r.json()["detail"]
    # 无碰撞产生（喂没启拍，不存在未落拍）
    assert c.get("/api/碰撞桶/计数?board_id=1").json()["总"] == 0


# ---------------------------------------------------------------- 写成后补喂消账


def test_settle_clears_ledger_and_is_auditable(client):
    _policy(client, "挂账")
    client.post("/api/节拍/启拍", json={"board_id": 2})
    client.post("/api/写口/试写", json={"board_id": 2, "payload": "cfg"})
    ledger_id = client.get("/api/未落拍账/开账").json()[0]["id"]

    settle = client.post("/api/节拍/落拍", json={"board_id": 2}).json()
    assert settle["板态"]["开账笔数"] == 0

    closed = client.get("/api/未落拍账?board_id=2").json()
    row = next(x for x in closed if x["id"] == ledger_id)
    assert row["status"] == "已消"
    assert row["settled_by_feed_id"] == settle["节拍"]["id"]
    # 落拍的节拍带 claim_id，可与未落拍账对读
    assert settle["节拍"]["claim_id"] is not None


# ---------------------------------------------------------------- 三入口交错压测


def test_three_entry_stagger_pressure(client):
    """从喂狗钮、业务写钮、碰撞桶旁读三入口交错压测，账目不得混站。"""
    _policy(client, "挂账")
    for i in range(5):
        client.post("/api/节拍/启拍", json={"board_id": 3})
        client.post("/api/写口/试写", json={"board_id": 3, "payload": f"p{i}"})
        client.get("/api/碰撞桶")  # 旁读不得干扰账目
        client.post("/api/节拍/落拍", json={"board_id": 3})

    counts = client.get("/api/碰撞桶/计数?board_id=3").json()
    assert counts == {"挡写": 0, "挂账": 5, "总": 5, "双成": 0}
    assert client.get("/api/未落拍账/开账").json() == []
    assert _board(client, 3)["已喂灯"] == "已喂"


def test_triage_order_exposed(client):
    order = client.get("/api/对读").json()["排查顺序"]
    assert order == ["碰撞桶计数", "写回执", "节拍灯", "未落拍账戳", "对读近节拍"]
