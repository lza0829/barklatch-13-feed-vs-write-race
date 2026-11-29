import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Rules() {
  const [rows, setRows] = useState([]);
  const [events, setEvents] = useState([]);
  const [key, setKey] = useState("reset_window_sec");
  const [value, setValue] = useState("20");
  const [policy, setPolicy] = useState("挡写");
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");

  const load = async () => {
    setErr("");
    try {
      const s = await api.settings();
      setRows(s);
      const p = s.find((r) => r.key === "feed_write_policy");
      if (p) setPolicy(p.value);
      setEvents(await api.events());
    } catch (e) {
      setErr(String(e.message || e));
    }
  };

  useEffect(() => {
    load();
  }, []);

  const save = async () => {
    setErr("");
    setMsg("");
    try {
      await api.setSetting({ key, value });
      setMsg("板规已写");
      await load();
    } catch (e) {
      setErr(String(e.message || e));
    }
  };

  const savePolicy = async (arm) => {
    setErr("");
    setMsg("");
    try {
      await api.setSetting({ key: "feed_write_policy", value: arm });
      setPolicy(arm);
      setMsg(`喂写臂已定为「${arm}」，喂写交错处不再逐次征求`);
      await load();
    } catch (e) {
      setErr(String(e.message || e));
    }
  };

  return (
    <div className="page">
      <h1>板规</h1>
      <p className="sub">默认超时、复位窗长、漏喂是否自动开立。旁读最近事件。</p>
      <div className="panel">
        <h3>喂写抢点臂</h3>
        <p className="muted">
          全站只贯彻一种。选定后喂写交错处不再征求选型；「挡写」与「挂账」的结论须分开验。
        </p>
        <div className="row">
          <button
            className={policy === "挡写" ? "" : "ghost"}
            onClick={() => savePolicy("挡写")}
          >
            挡写（喂未收口则写整笔失败）
          </button>
          <button
            className={policy === "挂账" ? "" : "ghost"}
            onClick={() => savePolicy("挂账")}
          >
            挂账（写先落并挂未落拍账）
          </button>
          <span className="tag">当前 · {policy}</span>
        </div>
      </div>
      <div className="panel">
        <div className="row">
          <input value={key} onChange={(e) => setKey(e.target.value)} />
          <input value={value} onChange={(e) => setValue(e.target.value)} />
          <button onClick={save}>写入</button>
          <button className="ghost" onClick={load}>
            刷新
          </button>
        </div>
        {err && <div className="err">{err}</div>}
        {msg && <div className="ok">{msg}</div>}
        <table>
          <thead>
            <tr>
              <th>键</th>
              <th>值</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.key}>
                <td className="mono">{r.key}</td>
                <td className="mono">{r.value}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="panel">
        <h3>事件旁读</h3>
        <table>
          <thead>
            <tr>
              <th>ID</th>
              <th>类型</th>
              <th>详情</th>
              <th>时间</th>
            </tr>
          </thead>
          <tbody>
            {events.map((e) => (
              <tr key={e.id}>
                <td className="mono">{e.id}</td>
                <td>{e.kind}</td>
                <td>{e.detail}</td>
                <td className="mono">{e.at}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
