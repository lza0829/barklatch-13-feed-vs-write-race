import React, { useEffect, useState } from "react";
import { api } from "../api";

const LAMP_CLASS = {
  已喂: "open",
  待落拍: "pending",
  写成未喂: "tripped",
  未喂: "tripped",
};

export default function Feeds() {
  const [boards, setBoards] = useState([]);
  const [claims, setClaims] = useState([]);
  const [ticks, setTicks] = useState([]);
  const [boardId, setBoardId] = useState(1);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");

  const load = async () => {
    setErr("");
    try {
      const b = await api.boards();
      setBoards(b);
      setClaims(await api.openClaims());
      setTicks(await api.feeds());
      if (b.length && !b.find((x) => x.id === boardId)) setBoardId(b[0].id);
    } catch (e) {
      setErr(String(e.message || e));
    }
  };

  useEffect(() => {
    load();
  }, []);

  const board = boards.find((x) => x.id === Number(boardId));

  const feed = async () => {
    setErr("");
    setMsg("");
    try {
      await api.feed({ board_id: Number(boardId), source: "人工" });
      setMsg("已喂狗并落拍");
      await load();
    } catch (e) {
      setErr(String(e.message || e));
      await load();
    }
  };

  const openFeed = async () => {
    setErr("");
    setMsg("");
    try {
      await api.openFeed({ board_id: Number(boardId), source: "人工" });
      setMsg("已启拍（喂中 / 未落拍）——此刻业务写会被同笔裁决");
      await load();
    } catch (e) {
      setErr(String(e.message || e));
      await load();
    }
  };

  const settle = async () => {
    setErr("");
    setMsg("");
    try {
      const r = await api.settleFeed({ board_id: Number(boardId) });
      setMsg(`已落拍#${r.节拍.id}，未落拍账已消`);
      await load();
    } catch (e) {
      setErr(String(e.message || e));
      await load();
    }
  };

  return (
    <div className="page">
      <h1>喂狗节拍</h1>
      <p className="sub">
        一记喂狗即启拍落拍同笔完成；要观察与业务写的抢锁，用「启拍」进入未落拍窗口，再「落拍」收口并消未落拍账。
      </p>
      <div className="panel">
        <div className="row">
          <select value={boardId} onChange={(e) => setBoardId(Number(e.target.value))}>
            {boards.map((b) => (
              <option key={b.id} value={b.id}>
                #{b.id} {b.name}
              </option>
            ))}
          </select>
          {board && (
            <span className={`tag ${LAMP_CLASS[board.已喂灯] || ""}`} title="节拍灯">
              节拍灯 · {board.已喂灯}
            </span>
          )}
          <button onClick={feed}>一记喂狗</button>
          <button className="ghost" onClick={openFeed}>
            启拍（喂中）
          </button>
          <button className="ghost" onClick={settle}>
            落拍收口
          </button>
          <button className="ghost" onClick={load}>
            刷新
          </button>
        </div>
        {board && board.开账笔数 > 0 && (
          <div className="warn">
            本板有 {board.开账笔数} 笔未落拍账（写成未喂），缺口关闭前节拍灯不得回填已喂。
          </div>
        )}
        <div className="tick-strip">
          {ticks.slice(0, 16).map((t) => (
            <div key={t.id} className="tick on" title={`#${t.board_id} g${t.generation}`} />
          ))}
        </div>
        {err && <div className="err">{err}</div>}
        {msg && <div className="ok">{msg}</div>}
      </div>

      <div className="panel">
        <h3>未落拍喂狗（喂中）· {claims.length}</h3>
        <table>
          <thead>
            <tr>
              <th>ID</th>
              <th>板</th>
              <th>世代</th>
              <th>状态</th>
              <th>来源</th>
              <th>启拍</th>
            </tr>
          </thead>
          <tbody>
            {claims.length === 0 && (
              <tr>
                <td colSpan={6} className="muted">
                  当前无未落拍喂狗。
                </td>
              </tr>
            )}
            {claims.map((c) => (
              <tr key={c.id}>
                <td className="mono">{c.id}</td>
                <td className="mono">{c.board_id}</td>
                <td className="mono">{c.generation}</td>
                <td>
                  <span className="tag tripped">{c.status}</span>
                </td>
                <td>{c.source}</td>
                <td className="mono">{c.opened_at}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="panel">
        <table>
          <thead>
            <tr>
              <th>ID</th>
              <th>板</th>
              <th>世代</th>
              <th>来源</th>
              <th>落拍凭证</th>
              <th>时间</th>
            </tr>
          </thead>
          <tbody>
            {ticks.map((t) => (
              <tr key={t.id}>
                <td className="mono">{t.id}</td>
                <td className="mono">{t.board_id}</td>
                <td className="mono">{t.generation}</td>
                <td>{t.source}</td>
                <td className="mono">{t.claim_id ?? "-"}</td>
                <td className="mono">{t.at}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
