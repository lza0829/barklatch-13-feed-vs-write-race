import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Align() {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");

  const load = async () => {
    setErr("");
    try {
      setData(await api.align());
    } catch (e) {
      setErr(String(e.message || e));
    }
  };

  useEffect(() => {
    load();
  }, []);

  const counts = data?.碰撞桶计数 || {};

  return (
    <div className="page">
      <h1>对读屏</h1>
      <p className="sub">
        一次读快照内取全量投影，节拍流水、写成格、碰撞桶、未落拍账、节拍灯可互相重放。未落拍账开着时近节拍不装绿。
      </p>
      <div className="panel">
        <div className="row">
          <button className="ghost" onClick={load}>
            刷新对读
          </button>
          {data && <span className="tag">当前臂 · {data.策略}</span>}
        </div>
        {err && <div className="err">{err}</div>}
        {data && (
          <div className="muted mono">
            排查顺序：{data.排查顺序.join(" → ")}
          </div>
        )}
      </div>
      {data && (
        <>
          <div className="panel">
            <h3>碰撞桶计数（第一站）</h3>
            {Object.entries(counts).map(([bid, c]) => (
              <div key={bid} className="muted mono">
                板#{bid}：挡写 {c.挡写} · 挂账 {c.挂账} · 双成 {c.双成}
              </div>
            ))}
            <div className="muted mono">
              合计：挡写 {data.碰撞桶合计.挡写} · 挂账 {data.碰撞桶合计.挂账} · 双成 {data.碰撞桶合计.双成}
            </div>
          </div>

          <div className="panel">
            <h3>节拍灯</h3>
            <table>
              <thead>
                <tr>
                  <th>板</th>
                  <th>已喂灯</th>
                  <th>可装绿</th>
                  <th>未落拍</th>
                  <th>开账</th>
                </tr>
              </thead>
              <tbody>
                {data.节拍灯?.map((b) => (
                  <tr key={b.board_id}>
                    <td>
                      #{b.board_id} {b.板名}
                    </td>
                    <td>
                      <span
                        className={`tag ${b.已喂灯 === "已喂" ? "open" : b.已喂灯 === "待落拍" ? "pending" : "tripped"}`}
                      >
                        {b.已喂灯}
                      </span>
                    </td>
                    <td className="mono">{b.节拍可装绿 ? "是" : "否"}</td>
                    <td className="mono">{b.未落拍笔数}</td>
                    <td className="mono">{b.开账笔数}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="panel">
            <h3>未落拍账 · {(data.未落拍账 || []).length}</h3>
            <table>
              <thead>
                <tr>
                  <th>ID</th>
                  <th>板</th>
                  <th>状态</th>
                  <th>喂狗</th>
                  <th>写回执</th>
                  <th>说明</th>
                </tr>
              </thead>
              <tbody>
                {(data.未落拍账 || []).map((m) => (
                  <tr key={m.id}>
                    <td className="mono">{m.id}</td>
                    <td className="mono">{m.board_id}</td>
                    <td>
                      <span className="tag tripped">{m.status}</span>
                    </td>
                    <td className="mono">#{m.claim_id}</td>
                    <td className="mono">#{m.write_id}</td>
                    <td>{m.detail}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="panel">
            <h3>板卡投影</h3>
            <table>
              <thead>
                <tr>
                  <th>ID</th>
                  <th>名称</th>
                  <th>闩态</th>
                  <th>世代</th>
                  <th>最后喂狗</th>
                </tr>
              </thead>
              <tbody>
                {(data.板卡投影 || []).map((b) => (
                  <tr key={b.id}>
                    <td className="mono">{b.id}</td>
                    <td>{b.name}</td>
                    <td>
                      <span className={`tag ${b.latch_state === "开闩" ? "open" : "tripped"}`}>{b.latch_state}</span>
                    </td>
                    <td className="mono">{b.feed_generation}</td>
                    <td className="mono">{b.last_feed_at}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="panel">
            <h3>碰撞桶明细（喂写交错行）</h3>
            <table>
              <thead>
                <tr>
                  <th>ID</th>
                  <th>板</th>
                  <th>臂</th>
                  <th>裁决</th>
                  <th>喂狗</th>
                  <th>写回执</th>
                  <th>未落拍账</th>
                  <th>说明</th>
                </tr>
              </thead>
              <tbody>
                {(data.碰撞桶 || []).map((r) => (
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
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="panel">
            <h3>事件痕（交错行，可对读）</h3>
            <table>
              <thead>
                <tr>
                  <th>ID</th>
                  <th>类型</th>
                  <th>板</th>
                  <th>详情</th>
                  <th>时间</th>
                </tr>
              </thead>
              <tbody>
                {(data.事件痕 || []).map((e) => (
                  <tr key={e.id}>
                    <td className="mono">{e.id}</td>
                    <td>{e.kind}</td>
                    <td className="mono">{e.board_id ?? "-"}</td>
                    <td>{e.detail}</td>
                    <td className="mono">{e.at}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="panel">
            <h3>近节拍（未落拍账开着则不装绿）</h3>
            <table>
              <thead>
                <tr>
                  <th>ID</th>
                  <th>板</th>
                  <th>世代</th>
                  <th>落拍凭证</th>
                  <th>灯</th>
                  <th>装绿</th>
                  <th>时间</th>
                </tr>
              </thead>
              <tbody>
                {(data.近节拍 || []).map((t) => (
                  <tr key={t.id}>
                    <td className="mono">{t.id}</td>
                    <td className="mono">{t.board_id}</td>
                    <td className="mono">{t.generation}</td>
                    <td className="mono">{t.claim_id ?? "-"}</td>
                    <td>{t.节拍灯}</td>
                    <td className={t.装绿 ? "ok mono" : "err mono"}>{t.装绿说明}</td>
                    <td className="mono">{t.at}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="panel">
            <h3>近写口</h3>
            <table>
              <thead>
                <tr>
                  <th>ID</th>
                  <th>板</th>
                  <th>结果</th>
                  <th>备注</th>
                  <th>时间</th>
                </tr>
              </thead>
              <tbody>
                {(data.近写口 || []).map((w) => (
                  <tr key={w.id}>
                    <td className="mono">{w.id}</td>
                    <td className="mono">{w.board_id}</td>
                    <td>
                      <span className={`tag ${w.result === "写成" ? "open" : "tripped"}`}>{w.result}</span>
                    </td>
                    <td>{w.note}</td>
                    <td className="mono">{w.at}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="panel">
            <h3>开窗投影 · {(data.开窗投影 || []).length}</h3>
            <pre className="mono" style={{ whiteSpace: "pre-wrap", color: "#cbb79a", margin: 0 }}>
              {JSON.stringify(data.开窗投影 || [], null, 2)}
            </pre>
          </div>
        </>
      )}
    </div>
  );
}
