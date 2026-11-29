import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Writes() {
  const [boards, setBoards] = useState([]);
  const [rows, setRows] = useState([]);
  const [counts, setCounts] = useState(null);
  const [boardId, setBoardId] = useState(1);
  const [payload, setPayload] = useState("cfg=1");
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [last, setLast] = useState(null);

  const load = async () => {
    setErr("");
    try {
      setBoards(await api.boards());
      setRows(await api.writes());
      setCounts(await api.collisionCounts());
    } catch (e) {
      setErr(String(e.message || e));
    }
  };

  useEffect(() => {
    load();
  }, []);

  const tryWrite = async () => {
    setErr("");
    setMsg("");
    setLast(null);
    try {
      const w = await api.tryWrite({ board_id: Number(boardId), payload });
      setLast({ ok: true, note: w.note });
      setMsg(`写成 #${w.id}`);
      await load();
    } catch (e) {
      setLast({ ok: false, note: String(e.message || e) });
      setErr(String(e.message || e));
      await load();
    }
  };

  const board = boards.find((x) => x.id === Number(boardId));

  return (
    <div className="page">
      <h1>业务写口</h1>
      <p className="sub">
        复位窗禁写或已扳闩时拒写留痕。喂狗未落拍时按板规臂同笔裁决：挡写→整笔失败；挂账→写成并挂未落拍账。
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
          <input value={payload} onChange={(e) => setPayload(e.target.value)} style={{ minWidth: 180 }} />
          <button onClick={tryWrite}>试写</button>
          <button className="ghost" onClick={load}>
            刷新
          </button>
          {board && (
            <span className="tag" title="节拍灯">
              节拍灯 · {board.已喂灯}
            </span>
          )}
        </div>
        {counts && (
          <div className="muted mono">
            碰撞桶 · 挡写 {counts.挡写} / 挂账 {counts.挂账} / 双成 {counts.双成}（恒 0）
          </div>
        )}
        {last && (
          <div className={last.ok ? "ok" : "err"}>
            {last.ok ? "写口先落：" : "写口整笔失败："}
            {last.note}
          </div>
        )}
        {err && <div className="err">{err}</div>}
        {msg && <div className="ok">{msg}</div>}
      </div>
      <div className="panel">
        <table>
          <thead>
            <tr>
              <th>ID</th>
              <th>板</th>
              <th>载荷</th>
              <th>结果</th>
              <th>备注</th>
              <th>时间</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td className="mono">{r.id}</td>
                <td className="mono">{r.board_id}</td>
                <td className="mono">{r.payload}</td>
                <td>
                  <span className={`tag ${r.result === "写成" ? "open" : "tripped"}`}>{r.result}</span>
                </td>
                <td>{r.note}</td>
                <td className="mono">{r.at}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
