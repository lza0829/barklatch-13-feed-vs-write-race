import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Collisions() {
  const [data, setData] = useState({ 计数: null, 行: [] });
  const [err, setErr] = useState("");

  const load = async () => {
    setErr("");
    try {
      setData(await api.collisions());
    } catch (e) {
      setErr(String(e.message || e));
    }
  };

  useEffect(() => {
    load();
  }, []);

  const c = data.计数;

  return (
    <div className="page">
      <h1>碰撞桶</h1>
      <p className="sub">
        每次「喂中叠发写」落一行裁决：挡写 或 挂账，绝不记双成。排查顺序第一站：先数这里的计数。
      </p>
      <div className="panel">
        <div className="row">
          <button className="ghost" onClick={load}>
            刷新
          </button>
        </div>
        {err && <div className="err">{err}</div>}
        {c && (
          <div className="stat-row">
            <div className="stat">
              <div className="stat-n">{c.挡写}</div>
              <div className="stat-l">挡写</div>
            </div>
            <div className="stat">
              <div className="stat-n">{c.挂账}</div>
              <div className="stat-l">挂账</div>
            </div>
            <div className="stat">
              <div className="stat-n">{c.总}</div>
              <div className="stat-l">总碰撞</div>
            </div>
            <div className="stat">
              <div className="stat-n dim">{c.双成}</div>
              <div className="stat-l">双成（恒 0）</div>
            </div>
          </div>
        )}
      </div>
      <div className="panel">
        <table>
          <thead>
            <tr>
              <th>ID</th>
              <th>板</th>
              <th>臂</th>
              <th>裁决</th>
              <th>未落拍喂狗</th>
              <th>写回执</th>
              <th>未落拍账</th>
              <th>说明</th>
              <th>时间</th>
            </tr>
          </thead>
          <tbody>
            {data.行.map((r) => (
              <tr key={r.id}>
                <td className="mono">{r.id}</td>
                <td className="mono">{r.board_id}</td>
                <td>{r.arm}</td>
                <td>
                  <span className={`tag ${r.outcome === "挡写" ? "tripped" : "pending"}`}>{r.outcome}</span>
                </td>
                <td className="mono">#{r.claim_id ?? "-"}</td>
                <td className="mono">#{r.write_id ?? "-"}</td>
                <td className="mono">#{r.ledger_id ?? "-"}</td>
                <td>{r.detail}</td>
                <td className="mono">{r.at}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
