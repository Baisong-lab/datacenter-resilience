// opengridworks.com 数据中心图层导出（用户凭书面许可，在自己的浏览器里手动运行）
// 用法：1) 用 Chrome/Edge 打开 https://opengridworks.com 并点同意条款，等地图出来，确认“Data centers”图层是打开的；
//       2) 按 F12 打开开发者工具 → Console（控制台），整段粘贴本文件内容，回车（若提示先输入 allow pasting 就照做）；
//       3) 约 2–3 分钟后浏览器会下载 3 个 CSV：ogw_ornaq_europe.csv、ogw_megaprojects.csv、ogw_epoch.csv；
//       4) 把它们放进 E:\NUS\NUS2026\科研记录\datacenter resilience\data\raw\opengridworks_<日期>\ 告诉 Claude 即可。
// 原理：地图只在浏览器里加载这些图层；脚本把地图移到全球各处，收集已加载的要素属性后存成 CSV。
(async () => {
  const m = window.__jpMap;
  if (!m) { console.error('没找到地图对象，请等地图加载完再运行'); return; }
  const L = [['datacenters_ornaq', 'datacenters_ornaq'], ['datacenters_megaprojects', 'datacenters_megaprojects'], ['datacenters_epoch', 'datacenters']];
  const got = { datacenters_ornaq: {}, datacenters_megaprojects: {}, datacenters_epoch: {} };
  const idle = () => new Promise(r => { let d = false; m.once('idle', () => { d = true; r(); }); setTimeout(() => { if (!d) r(); }, 8000); });
  const grab = () => {
    for (const [s, sl] of L) {
      if (!m.getSource(s)) continue;
      for (const f of m.querySourceFeatures(s, { sourceLayer: sl })) {
        const p = f.properties, id = p.entry_id || p.ornaq_id || p.id || p.epoch_handle || p.Name;
        const g = f.geometry.type === 'Point' ? f.geometry.coordinates : null;
        if (!got[s][id]) got[s][id] = { ...p, _lon: g && +g[0].toFixed(6), _lat: g && +g[1].toFixed(6) };
      }
    }
  };
  const views = [[[0, 20], 1.5], [[-100, 40], 2.5], [[10, 48], 2.5], [[110, 30], 2.5]];
  for (let lat = -50; lat <= 70; lat += 20) for (let lon = -170; lon <= 170; lon += 30) views.push([[lon, lat], 4]);
  for (let lat = 36; lat <= 70; lat += 6) for (let lon = -10; lon <= 40; lon += 10) views.push([[lon, lat], 5]);
  for (let i = 0; i < views.length; i++) { m.jumpTo({ center: views[i][0], zoom: views[i][1] }); await idle(); grab(); console.log(`${i + 1}/${views.length}`, Object.fromEntries(Object.entries(got).map(([k, v]) => [k, Object.keys(v).length]))); }
  const esc = v => { if (v === undefined || v === null) return ''; const s = String(v); return /[",\n\r]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; };
  const save = (name, o, drop = []) => {
    const cols = [...new Set(Object.values(o).flatMap(r => Object.keys(r)))].filter(c => !drop.includes(c));
    const txt = [cols.join(','), ...Object.values(o).map(r => cols.map(c => esc(r[c])).join(','))].join('\n');
    const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob(['\ufeff' + txt], { type: 'text/csv' })); a.download = name; document.body.appendChild(a); a.click(); a.remove();
  };
  save('ogw_ornaq_europe.csv', got.datacenters_ornaq, ['PopupInfo', 'Name']);
  await new Promise(r => setTimeout(r, 1000));
  save('ogw_megaprojects.csv', got.datacenters_megaprojects);
  await new Promise(r => setTimeout(r, 1000));
  save('ogw_epoch.csv', got.datacenters_epoch, ['PopupInfo', 'Name']);
  console.log('完成', Object.fromEntries(Object.entries(got).map(([k, v]) => [k, Object.keys(v).length])));
})();
