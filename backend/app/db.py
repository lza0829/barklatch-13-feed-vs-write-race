from __future__ import annotations
import sqlite3
import threading
from contextlib import contextmanager
from app import config

# 线程内长连接池。
# WAL 库在「最后一个连接关闭」时会做一次 checkpoint（含 fsync）。若每笔请求开关连接，
# 每一次喂写都会触发 checkpoint——在本环境下实测 ~300ms/笔（WSL2 overlayfs）。
# 按线程保留长连接后，checkpoint 交给 WAL 的自动阈值（默认 1000 页）批量做，
# 喂写抢锁回到毫秒级，且不改变事务语义。
_local = threading.local()


def connect() -> sqlite3.Connection:
    path = str(config.db_path())
    bucket = getattr(_local, "conns", None)
    if bucket is None:
        bucket = {}
        _local.conns = bucket
    conn = bucket.get(path)
    if conn is None:
        conn = sqlite3.connect(path, check_same_thread=False, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        # journal_mode=WAL 持久在库文件头里，只需在 init_schema 里设一次；
        # 每次连接重复设置会反复抢写锁，拖慢并发喂写。
        conn.execute("PRAGMA busy_timeout=30000")
        # WAL 下 NORMAL 是推荐档：每次提交不强制 fsync（仅断电风险，崩溃不丢已提交事务），
        # 喂写常在同一毫秒内交错，硬同步会让抢锁显著变慢。
        conn.execute("PRAGMA synchronous=NORMAL")
        bucket[path] = conn
    return conn


@contextmanager
def db():
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


@contextmanager
def db_immediate():
    """单笔写事务。

    喂狗与业务写必须同笔裁决：用 BEGIN IMMEDIATE 抢占写锁，保证「读开喂状态 + 写裁决」
    在一次事务内完成，杜绝读到「未落拍」后又被并发推进的 TOCTOU 半截。
    """
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


@contextmanager
def db_snapshot():
    """读侧一致快照：对读屏重放时在同一读事务内取数，避免节拍与写成跨快照错位。"""
    conn = connect()
    try:
        conn.execute("BEGIN")
        yield conn
    finally:
        conn.rollback()


def close_all() -> None:
    """测试/重载用：关闭本线程已缓存连接。"""
    bucket = getattr(_local, "conns", None)
    if not bucket:
        return
    for conn in list(bucket.values()):
        try:
            conn.close()
        except Exception:
            pass
    bucket.clear()


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, decl: str) -> None:
    cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")


def init_schema(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS boards (
          id INTEGER PRIMARY KEY,
          name TEXT NOT NULL,
          timeout_sec INTEGER NOT NULL DEFAULT 8,
          latch_state TEXT NOT NULL DEFAULT '开闩',
          feed_generation INTEGER NOT NULL DEFAULT 1,
          last_feed_at TEXT,
          note TEXT
        );
        CREATE TABLE IF NOT EXISTS feed_ticks (
          id INTEGER PRIMARY KEY,
          board_id INTEGER NOT NULL,
          generation INTEGER NOT NULL,
          at TEXT NOT NULL,
          source TEXT NOT NULL DEFAULT '人工',
          claim_id INTEGER,
          FOREIGN KEY(board_id) REFERENCES boards(id)
        );
        CREATE TABLE IF NOT EXISTS latch_events (
          id INTEGER PRIMARY KEY,
          board_id INTEGER NOT NULL,
          action TEXT NOT NULL,
          generation INTEGER NOT NULL,
          at TEXT NOT NULL,
          detail TEXT,
          FOREIGN KEY(board_id) REFERENCES boards(id)
        );
        CREATE TABLE IF NOT EXISTS reset_windows (
          id INTEGER PRIMARY KEY,
          board_id INTEGER NOT NULL,
          status TEXT NOT NULL,
          opened_at TEXT NOT NULL,
          closes_at TEXT,
          forbid_write INTEGER NOT NULL DEFAULT 1,
          FOREIGN KEY(board_id) REFERENCES boards(id)
        );
        CREATE TABLE IF NOT EXISTS write_attempts (
          id INTEGER PRIMARY KEY,
          board_id INTEGER NOT NULL,
          payload TEXT NOT NULL,
          result TEXT NOT NULL,
          at TEXT NOT NULL,
          note TEXT,
          FOREIGN KEY(board_id) REFERENCES boards(id)
        );
        CREATE TABLE IF NOT EXISTS miss_ledgers (
          id INTEGER PRIMARY KEY,
          board_id INTEGER NOT NULL,
          status TEXT NOT NULL,
          opened_at TEXT NOT NULL,
          closed_at TEXT,
          detail TEXT NOT NULL,
          FOREIGN KEY(board_id) REFERENCES boards(id)
        );
        CREATE TABLE IF NOT EXISTS feed_claims (
          id INTEGER PRIMARY KEY,
          board_id INTEGER NOT NULL,
          generation INTEGER NOT NULL,
          status TEXT NOT NULL DEFAULT '未落拍',
          claim_token TEXT NOT NULL UNIQUE,
          opened_at TEXT NOT NULL,
          settled_at TEXT,
          source TEXT NOT NULL DEFAULT '人工',
          note TEXT,
          FOREIGN KEY(board_id) REFERENCES boards(id)
        );
        CREATE UNIQUE INDEX IF NOT EXISTS ux_feed_claim_open
          ON feed_claims(board_id) WHERE status='未落拍';
        CREATE TABLE IF NOT EXISTS unsettled_ledgers (
          id INTEGER PRIMARY KEY,
          board_id INTEGER NOT NULL,
          claim_id INTEGER,
          write_id INTEGER,
          status TEXT NOT NULL DEFAULT '开账',
          opened_at TEXT NOT NULL,
          closed_at TEXT,
          settled_by_feed_id INTEGER,
          detail TEXT NOT NULL,
          FOREIGN KEY(board_id) REFERENCES boards(id),
          FOREIGN KEY(claim_id) REFERENCES feed_claims(id),
          FOREIGN KEY(write_id) REFERENCES write_attempts(id)
        );
        CREATE TABLE IF NOT EXISTS collisions (
          id INTEGER PRIMARY KEY,
          board_id INTEGER NOT NULL,
          at TEXT NOT NULL,
          arm TEXT NOT NULL,
          outcome TEXT NOT NULL,
          claim_id INTEGER,
          write_id INTEGER,
          ledger_id INTEGER,
          detail TEXT NOT NULL,
          CHECK (outcome IN ('挡写','挂账')),
          FOREIGN KEY(board_id) REFERENCES boards(id),
          FOREIGN KEY(claim_id) REFERENCES feed_claims(id),
          FOREIGN KEY(write_id) REFERENCES write_attempts(id),
          FOREIGN KEY(ledger_id) REFERENCES unsettled_ledgers(id)
        );
        CREATE TABLE IF NOT EXISTS events (
          id INTEGER PRIMARY KEY,
          kind TEXT NOT NULL,
          ref TEXT,
          detail TEXT NOT NULL,
          at TEXT NOT NULL,
          board_id INTEGER
        );
        CREATE TABLE IF NOT EXISTS settings (
          key TEXT PRIMARY KEY,
          value TEXT NOT NULL
        );
        """
    )
    # 旧库升级：补齐后加字段（新库由上面的建表语句直接带出，这里为幂等空操作）。
    _ensure_column(conn, "feed_ticks", "claim_id", "INTEGER")
    _ensure_column(conn, "events", "board_id", "INTEGER")
