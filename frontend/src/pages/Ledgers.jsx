import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Ledgers() {
  const [rows, setRows] = useState([]);
  const [err, setErr] = useState("");

  const load = async () => {
    setErr("");
    try {
      setRows(await api.ledgers());
    } catch (e) {
      setErr(String(e.message || e));
    }
  };

  useEffect(() => {
    load();
  }, []);

  const open = rows.filter((r) => r.status === "开账");

  return (
    <div className="page">
      <h1>未落拍账</h1>
      <p className="sub">
        挂账臂下「写成未喂」的缺口账：写成已落，但喂狗未落拍。缺口关闭前节拍灯不得回填已喂。
        补喂落拍即自动消账，并记下被哪一拍节拍收口。
      </p>
      <div className="panel">
        <div className="row">
          <span className="tag tripped">开账 · {open.length}</span>
          <button className="ghost" onClick={load}>
            刷新
          </button>
        </div>
        {err && <div className="err">{err}</div>}
        {open.length > 0 && (
          <div className="warn">
            有 {open.length} 笔未落拍账开着：对读屏近节拍不得装绿，节拍灯停在「写成未喂」。去「喂狗节拍」对本板落拍收口。
          </div>
        )}
      </div>
      <div className="panel">
        <table>
          <thead>
            <tr>
              <th>ID</th>
              <th>板</th>
              <th>状态</th>
              <th>未落拍喂狗</th>
              <th>写回执</th>
              <th>收口节拍</th>
              <th>说明</th>
              <th>开账</th>
              <th>关闭</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td className="mono">{r.id}</td>
                <td className="mono">{r.board_id}</td>
                <td>
                  <span className={`tag ${r.status === "开账" ? "tripped" : "open"}`}>{r.status}</span>
                </td>
                <td className="mono">#{r.claim_id ?? "-"}</td>
                <td className="mono">#{r.write_id ?? "-"}</td>
                <td className="mono">#{r.settled_by_feed_id ?? "-"}</td>
                <td>{r.detail}</td>
                <td className="mono">{r.opened_at}</td>
                <td className="mono">{r.closed_at || "-"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
