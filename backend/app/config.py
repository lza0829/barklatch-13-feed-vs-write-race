from __future__ import annotations
import os
from pathlib import Path

PROJECT_NAME = "喂狗闩"


def db_path() -> Path:
    """运行期解析库路径：便于测试逐用例切换临时库，避免导入期固化。"""
    path = Path(os.environ.get("BARKLATCH_DB", Path(__file__).resolve().parents[2] / "data" / "barklatch.db"))
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


DB_PATH = db_path()
