"""英国、德国数据中心服务覆盖范围图（PNG + 交互 HTML）。
用法: python -I make_uk_de_coverage.py <global_dc 目录>
依赖: pandas, numpy, matplotlib, pycountry"""
import sys, json
import numpy as np, pandas as pd, pycountry
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import PolyCollection, LineCollection
from matplotlib.patches import Polygon as MPoly, FancyBboxPatch
from matplotlib.lines import Line2D
from matplotlib import font_manager as fm

root = sys.argv[1]; out = f'{root}/viz'
fm.fontManager.addfont('/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc')
plt.rcParams['font.family'] = 'WenQuanYi Zen Hei'
INK, MUTED, LAND, LAND_HI, BG = '#2B2540', '#7A7590', '#E4E1EC', '#CFC8E0', '#FAF9FC'
TIER = {  # 层级 → (半径, 颜色, 简称)
    '区域（超大规模/云/AI）': (1500, '#C0392B', '云/AI 超大规模 1,500 km'),
    '区域枢纽（互联中心）': (1000, '#5B3F8C', '互联枢纽 1,000 km'),
    '城域/区域（托管）': (300, '#2E86AB', '一般托管 300 km'),
    '城域（企业/小型）': (50, '#8A8A8A', '企业/小型 50 km'),
    '边缘': (50, '#E09F3E', '边缘 50 km'),
}
CN = {'GBR': '英国', 'DEU': '德国'}
ZH = {'USA': '美国', 'IRL': '爱尔兰', 'DEU': '德国', 'FRA': '法国', 'NLD': '荷兰', 'SGP': '新加坡', 'CHN': '中国', 'GBR': '英国',
      'CHE': '瑞士', 'AUT': '奥地利', 'POL': '波兰', 'ITA': '意大利', 'AUS': '澳大利亚', 'ROU': '罗马尼亚', 'CAN': '加拿大',
      'ZAF': '南非', 'HKG': '中国香港', 'RUS': '俄罗斯', 'SWE': '瑞典', 'BEL': '比利时', 'ESP': '西班牙', 'JPN': '日本', 'LUX': '卢森堡', 'CZE': '捷克', 'DNK': '丹麦', 'HUN': '匈牙利', 'NOR': '挪威', 'FIN': '芬兰', 'UKR': '乌克兰', 'PRT': '葡萄牙', 'GRC': '希腊', 'BGR': '保加利亚', 'TUR': '土耳其', 'ISR': '以色列', 'IND': '印度', 'BRA': '巴西', 'LTU': '立陶宛', 'LVA': '拉脱维亚', 'EST': '爱沙尼亚', 'SVK': '斯洛伐克', 'SVN': '斯洛文尼亚', 'HRV': '克罗地亚', 'SRB': '塞尔维亚'}

o = f'{root}/output/'
s = pd.read_csv(o + 'facility_coverage_summary.csv', encoding='utf-8-sig', low_memory=False)
fac = pd.read_csv(o + 'global_dc_facilities.csv', encoding='utf-8-sig', low_memory=False,
                  usecols=['dc_id', 'name', 'lat', 'lon', 'coord_precision', 'facility_type'])
s = s[s.country_iso3.isin(['GBR', 'DEU'])].merge(fac, on='dc_id', how='left')
cov = pd.read_csv(o + 'facility_coverage.csv', encoding='utf-8-sig', low_memory=False)
cov = cov[cov.country_iso3.isin(['GBR', 'DEU'])]
m2 = cov[(cov.method == 'M2_网络来源国') & (cov.region_code != cov.country_iso3)]
m5 = cov[cov.method == 'M5_延迟半径']
m5x = m5[m5.region_code != m5.country_iso3]
pts = s.dropna(subset=['lat', 'lon']).copy()
pts['label'] = pts.facility_name.fillna(pts.name).fillna(pts.dc_id)
pts['m5_foreign'] = pts.dc_id.map(m5x.groupby('dc_id').region_name.apply(lambda x: '、'.join(x.head(8))))
pts['m2_top'] = pts.dc_id.map(m2.sort_values('value', ascending=False).groupby('dc_id').apply(
    lambda g: '、'.join(f'{r.region_name} {int(r.value)}' for r in g.head(6).itertuples()), include_groups=False))

# 国家多边形与中心点（最大多边形顶点均值）
polys, cent = [], {}
for f in json.load(open(f'{root}/raw/countries.geojson', encoding='utf-8'))['features']:
    g = f['geometry']
    if not g: continue
    parts = g['coordinates'] if g['type'] == 'MultiPolygon' else [g['coordinates']]
    arrs = [np.array(p[0])[:, :2] for p in parts]
    big = max(arrs, key=len)
    for a in arrs: polys.append((f['properties']['code'], a))
    cent[f['properties']['code']] = big.mean(0)
def c3(iso3):
    try: return cent.get(pycountry.countries.get(alpha_3=iso3).alpha_2)
    except Exception: return None
cent['GB'] = np.array([-1.5, 52.8]); cent['FR'] = np.array([2.4, 46.6]); cent['NO'] = np.array([9, 61]); cent['NL'] = np.array([5.5, 52.2])

# 跨境流：外国网络来源国（M2）按两国汇总
flows = m2.groupby(['country_iso3', 'region_code', 'region_name']).value.sum().reset_index()
hub = {k: np.average(g[['lon', 'lat']], axis=0, weights=g.n_networks.clip(lower=0.01))
       for k, g in pts[pts.n_networks > 0].groupby('country_iso3')}

# 统计
st = {}
for k in ['GBR', 'DEU']:
    a, p = s[s.country_iso3 == k], pts[pts.country_iso3 == k]
    st[k] = dict(n=len(a), coords=len(p), pdb=int((a.n_networks > 0).sum()),
                 m5x=int(p.dc_id.isin(m5x.dc_id).sum()),
                 fshare=float(np.average(a.share_foreign_networks.dropna(), weights=a.loc[a.share_foreign_networks.notna(), 'n_networks'])),
                 fnet=int(flows[flows.country_iso3 == k].value.sum()))

# ---------------- PNG ----------------
EXT = (-11, 21, 44.5, 61)
fig = plt.figure(figsize=(19.2, 9.6), dpi=110, facecolor=BG)
fig.text(0.5, 0.962, '英国与德国数据中心服务覆盖范围', ha='center', va='center', fontsize=24, color=INK)
fig.text(0.5, 0.925, f'左：按设施层级推测的服务半径（M5，规则推定，低置信度）　右：在场网络的来源国，反映跨境服务（M2，PeeringDB 2026-12-07，中置信度）'
         f'　地图仅含有坐标的 {len(pts):,} 个设施（共 {len(s):,} 个）', ha='center', fontsize=11.5, color=MUTED)
def basemap(ax):
    ax.add_collection(PolyCollection([a for c, a in polys], fc=[LAND_HI if c in ('GB', 'DE') else LAND for c, a in polys], ec='white', lw=0.5))
    ax.set_xlim(EXT[0], EXT[1]); ax.set_ylim(EXT[2], EXT[3]); ax.set_aspect(1 / np.cos(np.radians(52))); ax.set_autoscale_on(False)
    ax.set_xticks([]); ax.set_yticks([])
    for sp in ax.spines.values(): sp.set_color('#D8D3E4')
def circle(lon, lat, r):
    t = np.linspace(0, 2 * np.pi, 90)
    return np.c_[lon + r / (111.3 * np.cos(np.radians(lat))) * np.cos(t), lat + r / 111.3 * np.sin(t)]

# 左：按层级拆成小多图
TG = [('企业/小型与边缘（50 km）', ['城域（企业/小型）', '边缘'], 50),
      ('一般托管（300 km）', ['城域/区域（托管）'], 300),
      ('互联枢纽（1,000 km）', ['区域枢纽（互联中心）'], 1000),
      ('云/AI 超大规模（1,500 km）', ['区域（超大规模/云/AI）'], 1500)]
CC = {'GBR': '#2E86AB', 'DEU': '#C0392B'}
fig.text(0.012, 0.875, 'A  推测服务半径，按设施层级拆开（M5，规则推定，低置信度）', fontsize=15, color=INK)
for i, (title, tiers, r) in enumerate(TG):
    ax = fig.add_axes([0.008 + (i % 2) * 0.2, 0.455 - (i // 2) * 0.425, 0.198, 0.40]); basemap(ax)
    g = pts[pts.service_tier.isin(tiers)]
    for row in g.itertuples():
        ax.add_patch(MPoly(circle(row.lon, row.lat, r), closed=True, fc=CC[row.country_iso3] if r == 50 else 'none',
                           ec=CC[row.country_iso3], alpha=0.12 if r == 50 else (0.18 if r == 300 else 0.45), lw=0.6, zorder=2))
    ax.scatter(g.lon, g.lat, s=5 if r <= 300 else 18, ec='white' if r > 300 else 'none', lw=0.4 if r > 300 else 0, c=[CC[k] for k in g.country_iso3], zorder=3)
    parts = []
    for k in ['GBR', 'DEU']:
        gk = g[g.country_iso3 == k]; nx = gk.dc_id.isin(m5x.dc_id).sum()
        parts.append(f'{CN[k]} {len(gk)} 个，跨境 {nx / max(len(gk), 1):.0%}')
    ax.set_title(title, loc='left', fontsize=11.5, color=INK, pad=3)
    ax.text(0.02, 0.02, '\n'.join(parts), transform=ax.transAxes, fontsize=8.5, color=INK, va='bottom',
            bbox=dict(boxstyle='round,pad=0.3', fc='white', ec='none', alpha=0.85))
fig.text(0.012, 0.012, '蓝 = 英国设施，红 = 德国设施；圈 = 推测半径（50 km 为填充，其余只画轮廓）。跨境 = 半径内含其他国家领土。半径由层级规则决定，不是实测客户范围。',
         fontsize=9, color=MUTED)

# 右：跨境
ax = fig.add_axes([0.408, 0.03, 0.40, 0.85]); basemap(ax)
ax.set_title('B  跨境服务：设施内外国网络的来源国', loc='left', fontsize=15, color=INK, pad=8)
cols = {'GBR': '#2E86AB', 'DEU': '#C0392B'}
offmap = []
for r in flows.sort_values('value').itertuples():
    p0, p1 = hub[r.country_iso3], c3(r.region_code)
    if p1 is None or r.value < 5: continue
    if not (EXT[0] <= p1[0] <= EXT[1] and EXT[2] <= p1[1] <= EXT[3]):
        offmap.append(r); continue
    mid = (p0 + p1) / 2 + np.array([-(p1 - p0)[1], (p1 - p0)[0]]) * 0.15
    tt = np.linspace(0, 1, 30)[:, None]
    curve = (1 - tt) ** 2 * p0 + 2 * (1 - tt) * tt * mid + tt ** 2 * p1
    ax.plot(curve[:, 0], curve[:, 1], color=cols[r.country_iso3], lw=0.4 + r.value / 25, alpha=0.55, zorder=2, solid_capstyle='round')
    ax.text(p1[0], p1[1], f'{ZH.get(r.region_code, r.region_code)} {int(r.value)}', fontsize=8, color=cols[r.country_iso3], ha='center', va='center', zorder=5,
            bbox=dict(boxstyle='round,pad=0.15', fc='white', ec='none', alpha=0.8))
q = pts[pts.n_networks > 0].sort_values('n_networks')
sc = ax.scatter(q.lon, q.lat, s=8 + q.n_networks * 0.9, c=q.share_foreign_networks, cmap='Purples', vmin=0, vmax=1,
                ec='#5B3F8C', lw=0.4, zorder=4)
ax.scatter(pts[pts.n_networks == 0].lon, pts[pts.n_networks == 0].lat, s=3, c='#B5B0C2', lw=0, zorder=3)
q['cell'] = (q.lat // 1).astype(str) + (q.lon // 1).astype(str)
offs = [(-60, 28), (40, -40), (-40, 40), (50, 25), (-55, 30), (-60, -20)]
for (dx, dy), row in zip(offs, q.sort_values('n_networks', ascending=False).drop_duplicates('cell').head(6).itertuples()):
    ax.annotate(f'{row.label if not str(row.label).startswith("DC0") else row.operator}' + (f'（{row.city}）' if isinstance(row.city, str) else '') + f'\n{int(row.n_networks)} 网络 · 外国 {row.share_foreign_networks:.0%}', (row.lon, row.lat),
                xytext=(dx, dy), textcoords='offset points', fontsize=8.5, color=INK, zorder=6, ha='center',
                bbox=dict(boxstyle='round,pad=0.2', fc='white', ec='#D8D3E4', alpha=0.9),
                arrowprops=dict(arrowstyle='-', color=MUTED, lw=0.6))
cb = fig.add_axes([0.425, 0.075, 0.11, 0.012]); plt.colorbar(sc, cax=cb, orientation='horizontal')
cb.set_title('外国网络占比（点大小 = 在场网络数）', fontsize=9, color=INK); cb.tick_params(labelsize=8)
ax.legend(handles=[Line2D([], [], color=cols[k], lw=2.5, label=f'{CN[k]}设施 ← 来源国（线宽 = 网络数）') for k in cols] +
          [Line2D([], [], marker='o', ls='', color='#B5B0C2', ms=4, label='无 PeeringDB 数据的设施')],
          loc='upper left', fontsize=9.5, framealpha=0.9)

# 右栏：统计 + 来源国条形图
x0 = 0.815
fig.patches.append(FancyBboxPatch((x0, 0.03), 0.175, 0.85, boxstyle='round,pad=0,rounding_size=0.006',
                   transform=fig.transFigure, fc='white', ec='#D8D3E4', lw=1, zorder=-1))
y = 0.86
for k in ['GBR', 'DEU']:
    v = st[k]
    fig.text(x0 + 0.01, y, CN[k], fontsize=15, color=cols[k], va='top')
    fig.text(x0 + 0.01, y - 0.035,
             f'设施 {v["n"]:,}，有坐标 {v["coords"]:,}\n有 PeeringDB 网络数据 {v["pdb"]}（{v["pdb"]/v["n"]:.0%}）\n'
             f'外国网络占比（按网络数加权）{v["fshare"]:.0%}\n推测半径跨出国境的设施 {v["m5x"]}（{v["m5x"]/v["coords"]:.0%}）',
             fontsize=10, color=INK, va='top', linespacing=1.6)
    top = flows[flows.country_iso3 == k].nlargest(7, 'value')
    bx = fig.add_axes([x0 + 0.055, y - 0.36, 0.09, 0.2])
    bx.barh(range(len(top))[::-1], top.value, color=cols[k], alpha=0.75, height=0.6)
    for i, r in enumerate(top.itertuples()):
        bx.text(-top.value.max() * 0.04, len(top) - 1 - i, ZH.get(r.region_code, r.region_name), ha='right', va='center', fontsize=9, color=INK)
        bx.text(r.value + top.value.max() * 0.03, len(top) - 1 - i, f'{int(r.value)}', va='center', fontsize=9, color=INK)
    bx.set_xlim(0, top.value.max() * 1.25); bx.axis('off')
    bx.set_title('外国网络来源国 Top 7（网络数）', fontsize=9.5, color=MUTED, loc='right')
    y -= 0.41
fig.text(x0 + 0.01, 0.045, '网络数为各设施相加，同一网络在多个设施\n会重复计数；美国等洲外来源不在地图内', fontsize=8.5, color=MUTED, linespacing=1.5)
fig.savefig(f'{out}/uk_de_service_coverage.png', dpi=110, facecolor=BG)

# ---------------- HTML ----------------
recs = []
for r in pts.itertuples():
    rad, col, lab = TIER.get(r.service_tier, (r.radius_km, '#8A8A8A', r.service_tier))
    recs.append(dict(id=r.dc_id, n=str(r.label), op=str(r.operator) if pd.notna(r.operator) else '', c=r.country_iso3,
                     city=str(r.city) if pd.notna(r.city) else '', lat=round(r.lat, 5), lon=round(r.lon, 5),
                     prec=str(r.coord_precision), tier=r.service_tier, r=float(r.radius_km), col=col,
                     net=int(r.n_networks), ixp=int(r.n_ixp),
                     g=None if pd.isna(r.share_global_networks) else round(r.share_global_networks, 3),
                     f=None if pd.isna(r.share_foreign_networks) else round(r.share_foreign_networks, 3),
                     m5x=r.m5_foreign if isinstance(r.m5_foreign, str) else '', m2=r.m2_top if isinstance(r.m2_top, str) else ''))
fl = []
for r in flows[flows.value >= 3].itertuples():
    p1 = c3(r.region_code)
    if p1 is None: continue
    fl.append(dict(src=r.country_iso3, to=r.region_name, v=int(r.value), a=[round(hub[r.country_iso3][1], 3), round(hub[r.country_iso3][0], 3)],
                   b=[round(float(p1[1]), 3), round(float(p1[0]), 3)]))
html = open(f'{out}/uk_de_coverage_template.html', encoding='utf-8').read()
html = html.replace('/*DATA*/', 'const PTS=' + json.dumps(recs, ensure_ascii=False) + ';const FLOWS=' + json.dumps(fl, ensure_ascii=False)
                    + ';const TIERS=' + json.dumps({k: [v[0], v[1], v[2]] for k, v in TIER.items()}, ensure_ascii=False)
                    + ';const STATS=' + json.dumps(st, ensure_ascii=False) + ';')
html = html.replace('/*LEAFLET_CSS*/', open(f'{out}/vendor/leaflet.css').read()).replace('/*LEAFLET_JS*/', open(f'{out}/vendor/leaflet.js').read())
open(f'{out}/uk_de_service_coverage.html', 'w', encoding='utf-8').write(html)
print('ok', st)
