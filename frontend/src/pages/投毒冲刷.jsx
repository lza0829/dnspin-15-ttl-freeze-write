import React, { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";

function 提炼错(e) {
  const m = e?.message || String(e);
  try {
    const j = JSON.parse(m);
    if (j && typeof j === "object") return `${j.错码 ? `【${j.错码}】` : ""}${j.详情 || JSON.stringify(j)}`;
  } catch {}
  return m;
}

export default function 投毒冲刷() {
  const [区号, set区号] = useState("Q01");
  const [名键, set名键] = useState("P1");
  const [条号, set条号] = useState("");
  const [夹具, set夹具] = useState("poison_flush_ok");
  const [移除, set移除] = useState(false);
  const [概况, set概况] = useState(null);
  const [全链, set全链] = useState(null);
  const [对拍, set对拍] = useState(null);
  const [样张, set样张] = useState([]);
  const [回执, set回执] = useState(null);
  const [核对, set核对] = useState(null);
  const [错, set错] = useState("");
  const [忙, set忙] = useState(false);

  const 刷 = useCallback(async () => {
    const q = `?区号=${encodeURIComponent(区号)}&名键=${encodeURIComponent(名键)}`;
    const [g, a, p, s] = await Promise.all([
      api("/api/冲刷概况"),
      api("/api/全链核对"),
      api(`/api/作用域对拍${q}`),
      api(`/api/冲刷样张${q}`),
    ]);
    set概况(g); set全链(a); set对拍(p); set样张(s);
  }, [区号, 名键]);

  useEffect(() => {
    刷().catch((e) => set错(提炼错(e)));
  }, [刷]);

  const 跑 = async (fn, 后刷 = true) => {
    set错(""); set忙(true);
    try {
      const r = await fn();
      if (后刷) await 刷();
      return r;
    } catch (e) {
      set错(提炼错(e));
      return null;
    } finally {
      set忙(false);
    }
  };

  const 播种 = () => 跑(async () => {
    const r = await api("/api/播种毒刷场景", {
      method: "POST", body: JSON.stringify({ 夹具名: 夹具 || null }),
    });
    set回执(null); set核对(null);
    return r;
  });

  const 冲刷 = () => 跑(async () => {
    const r = await api("/api/投毒冲刷", {
      method: "POST",
      body: JSON.stringify({ 区号: 区号.trim(), 名键: 名键.trim(), 条号: 条号.trim() || null }),
    });
    set回执(r);
    const k = await api(`/api/冲刷核对/${encodeURIComponent(r.条号)}`);
    set核对(k);
    return r;
  });

  const 撕条 = () => 跑(async () => {
    const 目标 = 条号.trim() || 回执?.条号 || 全链?.逐条?.[0]?.条号;
    if (!目标) throw new Error("没有可撕的条：请先点名冲刷，或在条号框填写条号");
    return await api("/api/撕条", {
      method: "POST", body: JSON.stringify({ 条号: 目标, 移除 }),
    });
  });

  const 全区清空 = () => 跑(async () =>
    api("/api/全区清空", { method: "POST", body: JSON.stringify({ 区号: 区号.trim() }) }));

  const 绿 = 核对?.核对位 === "通过";
  const 链绿 = 全链?.核对位 === "通过";

  return (
    <div className="卡">
      <h2>投毒冲刷作用域</h2>
      <p className="副">
        权威轴唯一：<b>区目录侧记账</b>（区目录 → 区声明 → 冲刷条同事务）。
        冲刷条含 <b>区号 / 名键 / 条号</b>；缓存格不贴条（双轴并行即错）。
        只清声明区目标键，对拍口径固定为「本区已清 / 邻区仍活」。
      </p>

      <div className="表单">
        <label>区号
          <input value={区号} onChange={(e) => set区号(e.target.value)} placeholder="Q01" />
        </label>
        <label>名键
          <input value={名键} onChange={(e) => set名键(e.target.value)} placeholder="P1（禁通配符）" />
        </label>
        <label className="宽">条号（留空=自动生成；同号重放=幂等/对撞）
          <input value={条号} onChange={(e) => set条号(e.target.value)} placeholder="条-Q01-P1-…" />
        </label>
        <label>播种夹具
          <select value={夹具} onChange={(e) => set夹具(e.target.value)}>
            <option value="poison_flush_ok">poison_flush_ok（绿）</option>
            <option value="poison_flush_torn">poison_flush_torn（半写）</option>
          </select>
        </label>
        <label className="勾选">
          <input type="checkbox" checked={移除} onChange={(e) => set移除(e.target.checked)} />
          撕条时移除条行（否则留已撕墓碑）
        </label>
      </div>

      <div className="行">
        <button className="珀" onClick={播种} disabled={忙}>播种毒刷场景</button>
        <button onClick={冲刷} disabled={忙}>点名投毒冲刷</button>
        <button className="珀" onClick={撕条} disabled={忙}>撕条</button>
        <button className="次" onClick={全区清空} disabled={忙}>全区清空（分键入口）</button>
        <button className="次" onClick={() => 刷().catch((e) => set错(提炼错(e)))}>刷新</button>
      </div>

      {错 && <div className="错">✗ {错}</div>}

      {回执 && (
        <div className="回执">
          <b>冲刷回执</b>：{回执.条号}　|　{回执.区号}/{回执.名键}　|
          清正 {回执.清正} · 清负 {回执.清负} · 账行 {回执.账行}　|
          条态 {回执.条态}　|　邻仍活 {String(回执.邻仍活)}　|　幂等 {String(回执.幂等)}
          {核对 && <span className={绿 ? "牌绿" : "牌红"}>　核对位：{核对.核对位}</span>}
        </div>
      )}

      <h3>① 正负缓存格对拍：本区已清 / 邻区仍活（当前坐标 {区号} / {名键}）</h3>
      {对拍 && (
        <>
          <ul className="徽">
            <li className={对拍.本区已清 ? "灯绿" : "灯红"}>
              <b>{String(对拍.本区已清)}</b><span>本区已清（正活 {对拍.本区正活} / 负活 {对拍.本区负活}）</span>
            </li>
            <li className={对拍.邻仍活 ? "灯绿" : "灯红"}>
              <b>{String(对拍.邻仍活)}</b><span>邻区仍活（任一邻区有名键活格）</span>
            </li>
          </ul>
          <table>
            <thead><tr><th>邻区区号</th><th>区名</th><th>区态</th><th>正活</th><th>负活</th><th>仍活</th></tr></thead>
            <tbody>
              {对拍.邻区.length === 0 && <tr><td colSpan={6}>区目录中没有其他在册区（先播种 Q01/Q02 场景）</td></tr>}
              {对拍.邻区.map((r) => (
                <tr key={r.区号}>
                  <td>{r.区号}</td><td>{r.区名}</td><td>{r.区态}</td>
                  <td>{r.正活}</td><td>{r.负活}</td>
                  <td><span className={r.仍活 ? "牌绿" : "牌红"}>{String(r.仍活)}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}

      <h3>② 区目录侧记账概况（按区号分列，邻区清退不画成本区清）</h3>
      {概况 && (
        <>
          <ul className="徽">
            <li><b>{概况.条在}</b><span>冲刷条·在条</span></li>
            <li><b>{概况.条撕}</b><span>冲刷条·已撕</span></li>
            <li className="灯绿"><b>{概况.毒刷水位.条计数}</b><span>毒刷水位·条计数（只认在条）</span></li>
            <li className="灯绿"><b>{概况.毒刷水位.官方清正}/{概况.毒刷水位.官方清负}</b><span>官方清·正/负</span></li>
            <li><b>{概况.区清空账行}</b><span>全区清空账行（分键）</span></li>
          </ul>
          <table>
            <thead><tr><th>区号</th><th>区名</th><th>态</th><th>正活</th><th>负活</th><th>冲清</th></tr></thead>
            <tbody>
              {概况.区目录.length === 0 && <tr><td colSpan={6}>区目录为空，请先「播种毒刷场景」</td></tr>}
              {概况.区目录.map((r) => (
                <tr key={r.区号}>
                  <td>{r.区号}</td><td>{r.区名}</td><td>{r.态}</td>
                  <td>{r.正活}</td><td>{r.负活}</td><td>{r.冲清}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}

      <h3>③ 条栏（冲刷条见证）与全链核对</h3>
      {全链 && (
        <>
          <div className={链绿 ? "牌绿 大块" : "牌红 大块"}>
            全链核对位：{全链.核对位}（逐条 {全链.条数} 条；无条越区违规 {全链.无条越区审计.违规.length} 项）
          </div>
          <table>
            <thead><tr><th>条号</th><th>区号</th><th>名键</th><th>条态</th><th>核对位</th><th>错码</th><th>违规详情</th></tr></thead>
            <tbody>
              {全链.逐条.length === 0 && <tr><td colSpan={7}>条栏空：尚无冲刷条（无条扫邻区键即错码冲刷越区）</td></tr>}
              {全链.逐条.map((k) => (
                <tr key={k.条号}>
                  <td>{k.条号}</td><td>{k.区号}</td><td>{k.名键}</td><td>{k.条态}</td>
                  <td><span className={k.核对位 === "通过" ? "牌绿" : "牌红"}>{k.核对位}</span></td>
                  <td>{k.错码 || ""}</td>
                  <td>{(k.违规 || []).map((v) => `${v.位}:${v.错码}`).join("；")}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {全链.无条越区审计.违规.length > 0 && (
            <div className="错">
              无条越区审计：
              {全链.无条越区审计.违规.map((v, i) => (
                <div key={i}>{v.区号}/{v.名键} → 【{v.错码}】{v.详情}</div>
              ))}
            </div>
          )}
        </>
      )}

      <h3>④ 毒刷样张（按 区号+名键 过滤，必带字段「邻仍活」）</h3>
      <table>
        <thead><tr><th>样张号</th><th>区号</th><th>名键</th><th>冲刷条有无</th><th>条态</th><th>本区已清</th><th>正活</th><th>负活</th><th>邻仍活</th></tr></thead>
        <tbody>
          {样张.length === 0 && <tr><td colSpan={9}>当前过滤条件下无样张（播种并冲刷后生成）</td></tr>}
          {样张.map((s) => (
            <tr key={s.样张号}>
              <td>{s.样张号}</td><td>{s.区号}</td><td>{s.名键}</td>
              <td>{String(s.冲刷条有无)}</td><td>{s.条态 ?? ""}</td>
              <td><span className={s.本区已清 ? "牌绿" : "牌红"}>{String(s.本区已清)}</span></td>
              <td>{s.正活}</td><td>{s.负活}</td>
              <td><span className={s.邻仍活 ? "牌绿" : "牌红"}>{String(s.邻仍活)}</span></td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="副">工程证据见仓库 <code>毒刷工程袋/</code>（对撞、半写、样张）；旁路红样见 <code>旁路袋/</code>，不计入毒刷水位。</p>
    </div>
  );
}
