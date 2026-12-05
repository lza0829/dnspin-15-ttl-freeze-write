import React, { useEffect, useState } from "react";
import { api } from "../api.js";

export default function 析情屏() {
  const [g, setG] = useState(null);
  const [毒, set毒] = useState(null);
  const [错, set错] = useState("");
  const 刷 = () => api("/api/情概况").then(setG).catch((e) => set错(e.message));
  const 刷毒刷 = () => api("/api/冲刷概况").then(set毒).catch(() => {});
  useEffect(() => { 刷(); 刷毒刷(); }, []);
  const 跑 = async (path) => {
    set错("");
    try {
      await api(path, { method: "POST", body: "{}" });
      await 刷();
      await 刷毒刷();
    } catch (e) { set错(e.message); }
  };
  return (
    <>
    <div className="卡">
      <p className="英雄">析钉</p>
      <p className="副">查询入池，正负缓存落格，寿期扫废，权威回填对拍。</p>
      <div className="行">
        <button className="珀" onClick={() => 跑("/api/清场归零")}>清场归零</button>
        <button onClick={() => 跑("/api/灌一撮问询")}>灌一撮问询</button>
        <button className="次" onClick={刷}>刷新</button>
      </div>
      {错 && <div className="错">{错}</div>}
      {g && (
        <ul className="徽">
          <li><b>{g.问询}</b><span>问询</span></li>
          <li><b>{g.正活}</b><span>正格活</span></li>
          <li><b>{g.负活}</b><span>负格活</span></li>
          <li><b>{g.命中}</b><span>命中账</span></li>
          <li><b>{g.权威开}</b><span>权威开</span></li>
          <li><b>{g.空桩}</b><span>空桩</span></li>
        </ul>
      )}
    </div>

    <div className="卡 间距">
      <h2>投毒冲刷作用域 · 区目录侧记账</h2>
      <p className="副">
        按区号分列观察：<b>邻区被扫只记邻区行，绝不画成本区清退</b>；
        毒刷水位只认「在条」冲刷条，旁路（全局同键/前缀毒刷）无条、不计水位。
        完整操作与对拍见左侧「投毒冲刷」页。
      </p>
      <div className="行">
        <button className="次" onClick={刷毒刷}>刷新作用域</button>
      </div>
      {毒 && (
        <>
          <ul className="徽">
            <li className="灯绿"><b>{毒.毒刷水位.条计数}</b><span>官方冲刷条（在条）</span></li>
            <li className="灯绿"><b>{毒.毒刷水位.官方清正}/{毒.毒刷水位.官方清负}</b><span>官方清·正/负</span></li>
            <li><b>{毒.条撕}</b><span>已撕条</span></li>
            <li><b>{毒.区清空账行}</b><span>全区清空账（分键）</span></li>
          </ul>
          <table>
            <thead><tr><th>区号</th><th>区名</th><th>态</th><th>正活</th><th>负活</th><th>冲清</th></tr></thead>
            <tbody>
              {毒.区目录.length === 0 && <tr><td colSpan={6}>区目录暂无数据：先到「投毒冲刷」页播种 poison_flush_ok 场景</td></tr>}
              {毒.区目录.map((r) => (
                <tr key={r.区号}>
                  <td>{r.区号}</td><td>{r.区名}</td><td>{r.态}</td>
                  <td>{r.正活}</td><td>{r.负活}</td><td>{r.冲清}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </div>
    </>
  );
}
