"""全球数据中心设施级数据集 仪表板。用法: python -I make_dashboard.py <global_dc 目录>"""
import sys, json, os
import pandas as pd, numpy as np
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import PolyCollection
from matplotlib.patches import FancyBboxPatch
from matplotlib import font_manager as fm

root = sys.argv[1]
fm.fontManager.addfont('/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc')
plt.rcParams['font.family'] = 'WenQuanYi Zen Hei'
P_DARK, P_MID, P_LIGHT, P_PALE = '#5B3F8C', '#8E79B8', '#C9BEDF', '#EEEAF5'
INK, MUTED, LAND, BG = '#2B2540', '#7A7590', '#DCD8E6', '#FAF9FC'

d = pd.read_csv(f'{root}/output/global_dc_facilities.csv', encoding='utf-8-sig', low_memory=False)
c = d.dropna(subset=['lat', 'lon'])
N, NC = len(d), d.country_iso3.nunique()

# 国家边界
polys = []
for f in json.load(open(f'{root}/raw/countries.geojson', encoding='utf-8'))['features']:
    g = f['geometry']
    if not g: continue
    parts = g['coordinates'] if g['type'] == 'MultiPolygon' else [g['coordinates']]
    for p in parts: polys.append(np.array(p[0])[:, :2])

fig = plt.figure(figsize=(19.2, 10.8), dpi=110, facecolor=BG)
def panel(x, y, w, h, title=None):
    fig.patches.append(FancyBboxPatch((x, y), w, h, boxstyle='round,pad=0,rounding_size=0.006',
                       transform=fig.transFigure, fc='white', ec=P_LIGHT, lw=1.2, zorder=-1))
    if title: fig.text(x + 0.010, y + h - 0.012, title, fontsize=15, color=INK, weight='bold', va='top')
def draw_map(ax, ext, s, alpha):
    ax.add_collection(PolyCollection(polys, fc=LAND, ec='white', lw=0.3))
    ax.scatter(c.lon, c.lat, s=s, c=P_DARK, alpha=alpha, lw=0)
    ax.set_xlim(ext[0], ext[1]); ax.set_ylim(ext[2], ext[3]); ax.set_aspect('equal', adjustable='box'); ax.axis('off')

fig.text(0.5, 0.966, '全球数据中心设施级数据集', ha='center', fontsize=24, va='center', weight='bold', color=INK)
fig.text(0.5, 0.928, f'v0.1 合并数据集（ATLAS 为底表，合并 DCWMap、PeeringDB、OSM、Compute Atlas、SciData 中国 POI、ORNAQ 欧洲等 17 个来源，跨来源去重）· 地图仅显示有坐标的 {len(c):,} 条',
         ha='center', fontsize=12, color=MUTED)

# 世界地图 + 区域小图
panel(0.015, 0.355, 0.60, 0.565)
draw_map(fig.add_axes([0.02, 0.50, 0.59, 0.415]), (-170, 190, -58, 82), 1.2, 0.45)
regions = [('北美', (-128, -62, 14, 56)), ('欧洲', (-12, 35, 35, 63)), ('东亚', (98, 146, 18, 50)), ('东南亚', (92, 130, -11, 22))]
for i, (nm, ext) in enumerate(regions):
    x = 0.022 + i * 0.148
    panel(x, 0.362, 0.142, 0.135)
    draw_map(fig.add_axes([x + 0.003, 0.365, 0.136, 0.112]), ext, 1.5, 0.5)
    n = ((c.lon.between(ext[0], ext[1])) & (c.lat.between(ext[2], ext[3]))).sum()
    fig.text(x + 0.006, 0.488, f'{nm}  ', fontsize=12, weight='bold', color=INK, va='center')
    fig.text(x + 0.136, 0.488, f'{n:,} 个点', fontsize=10, color=MUTED, va='center', ha='right')

# 指标卡
def kpi(x, label, val, unit, note):
    panel(x, 0.80, 0.18, 0.12)
    fig.text(x + 0.012, 0.895, label, fontsize=13, color=MUTED, va='center')
    fig.text(x + 0.012, 0.845, val, fontsize=34, weight='bold', color=P_DARK, va='center')
    fig.text(x + 0.012 + 0.0135 * len(val) + 0.012, 0.838, unit, fontsize=13, color=INK, va='center')
    fig.text(x + 0.012, 0.813, note, fontsize=10, color=MUTED, va='center')
kpi(0.625, '数据总量', f'{N:,}', '条设施记录', f'其中有坐标 {len(c):,} 条（{len(c)/N:.0%}）')
kpi(0.81, '覆盖国家/地区', f'{NC}', '个', f'有坐标记录覆盖 {c.country_iso3.nunique()} 个')

# Top5 国家
panel(0.625, 0.355, 0.18, 0.435, '主要分布国家（Top 5）')
cn = {'USA': '美国', 'CHN': '中国', 'GBR': '英国', 'DEU': '德国', 'FRA': '法国', 'BRA': '巴西', 'IND': '印度', 'CAN': '加拿大', 'NLD': '荷兰', 'AUS': '澳大利亚'}
top = d.country_iso3.value_counts().head(5)
ax = fig.add_axes([0.665, 0.385, 0.105, 0.34])
ax.barh(range(5)[::-1], top.values, color=[P_DARK] + [P_MID] * 4, height=0.55)
for i, v in enumerate(top.values):
    ax.text(v + top.max() * 0.03, 4 - i, f'{v:,}', va='center', fontsize=12, color=INK)
    ax.text(-top.max() * 0.04, 4 - i, cn.get(top.index[i], top.index[i]), va='center', ha='right', fontsize=13, color=INK)
ax.set_xlim(0, top.max() * 1.05); ax.axis('off')
fig.text(0.635, 0.368, f'Top 5 合计占 {top.sum()/N:.0%}', fontsize=10, color=MUTED)

# 运营商示例
panel(0.81, 0.355, 0.18, 0.435, '运营商示例（记录数）')
o = d.operator.fillna('')
dom = [('中国电信', 'China Telecom|中国电信'), ('万国数据 GDS', '^GDS|万国数据'), ('世纪互联 VNET', '^VNET|21Vianet|世纪互联'),
       ('中国移动', 'China Mobile|中国移动'), ('中国联通', 'China Unicom|中国联通'), ('华为云', 'Huawei|华为')]
fgn = [('Amazon (AWS)', '^Amazon'), ('Lumen', '^Lumen'), ('Digital Realty', '^Digital Realty'),
       ('Equinix', '^Equinix'), ('Microsoft', '^Microsoft'), ('NTT', '^NTT')]
def chips(items, y0, label):
    fig.text(0.82, y0, label, fontsize=12, color=MUTED, weight='bold')
    for i, (nm, pat) in enumerate(items):
        n = o.str.contains(pat, case=False, regex=True).sum()
        x, y = 0.82 + (i % 2) * 0.084, y0 - 0.045 - (i // 2) * 0.048
        fig.patches.append(FancyBboxPatch((x, y - 0.016), 0.078, 0.036, boxstyle='round,pad=0,rounding_size=0.005',
                           transform=fig.transFigure, fc=P_PALE, ec='none'))
        fig.text(x + 0.005, y + 0.002, nm, fontsize=11, color=INK, va='center')
        fig.text(x + 0.073, y + 0.002, f'{n:,}', fontsize=11, color=P_DARK, weight='bold', va='center', ha='right')
chips(dom, 0.735, '国内')
chips(fgn, 0.545, '国外')

# 类型环形图
panel(0.015, 0.03, 0.315, 0.31, '数据中心类型')
ft = d.facility_type.value_counts().reindex(['普通数据中心', '云计算相关', 'AI相关'])
ax = fig.add_axes([0.03, 0.045, 0.15, 0.25])
ax.pie(ft.values, colors=[P_DARK, P_MID, P_LIGHT], startangle=90, counterclock=False,
       wedgeprops=dict(width=0.32, ec='white', lw=2))
ax.text(0, 0.08, f'{N:,}', ha='center', va='center', fontsize=20, weight='bold', color=INK)
ax.text(0, -0.2, '设施', ha='center', va='center', fontsize=12, color=MUTED)
for i, (k, v) in enumerate(ft.items()):
    y = 0.255 - i * 0.055
    fig.patches.append(FancyBboxPatch((0.195, y - 0.006), 0.010, 0.016, boxstyle='square,pad=0', transform=fig.transFigure,
                       fc=[P_DARK, P_MID, P_LIGHT][i], ec='none'))
    fig.text(0.212, y + 0.002, k, fontsize=12, color=INK, va='center')
    fig.text(0.212, y - 0.024, f'{v:,}（{v/N:.1%}）', fontsize=13, color=P_DARK, weight='bold', va='center')
basis = (~d.facility_type_basis.fillna('默认').str.startswith('默认')).mean()
fig.text(0.195, 0.065, f'普通 = 托管/批发/边缘/电信/企业自用等；\n仅 {basis:.0%} 的类型有来源依据，其余为默认值', fontsize=9.5, color=MUTED, linespacing=1.5)

# 字段覆盖率
panel(0.34, 0.03, 0.40, 0.31, '属性字段覆盖率')
fields = [('IT 容量 (MW)', d.it_capacity_mw.notna().mean(), None),
          ('坐标（经纬度）', d.lat.notna().mean(), d.coord_precision.isin(['建筑级', '建筑轮廓']).mean()),
          ('建筑/设施面积', d.building_area_m2.notna().mean(), None),
          ('用地面积', d.land_area_m2.notna().mean(), None),
          ('设施类型（有依据）', basis, None),
          ('运营状态（已知）', (d.status.fillna('未知') != '未知').mean(), None),
          ('冷却方式', d.cooling_type.notna().mean(), None),
          ('PUE', d.pue.notna().mean(), None)]
ax = fig.add_axes([0.445, 0.05, 0.26, 0.24])
ys = np.arange(len(fields))[::-1]
ax.barh(ys, [1] * len(fields), color=P_PALE, height=0.6)
ax.barh(ys, [f[1] for f in fields], color=P_MID, height=0.6)
for y, (nm, v, sub) in zip(ys, fields):
    if sub is not None: ax.barh(y, sub, color=P_DARK, height=0.6)
    ax.text(-0.02, y, nm, ha='right', va='center', fontsize=11.5, color=INK)
    ax.text(1.02, y, f'{v:.1%}', ha='left', va='center', fontsize=11.5, color=P_DARK, weight='bold')
ax.set_xlim(0, 1); ax.set_ylim(-0.6, len(fields) - 0.4); ax.axis('off')
fig.text(0.445, 0.036, f'深色 = 建筑级/轮廓精度坐标（{fields[1][2]:.1%}）', fontsize=9.5, color=MUTED)

# 冷却方式
panel(0.75, 0.03, 0.235, 0.31, '冷却方式分布')
cl = d.cooling_type.value_counts().reindex(['风冷', '水冷', '混合冷却', '液冷']).fillna(0).astype(int)
ax = fig.add_axes([0.775, 0.10, 0.195, 0.17])
ax.bar(range(4), cl.values, color=[P_MID, P_DARK, P_MID, P_MID], width=0.6)
for i, v in enumerate(cl.values):
    ax.text(i, v + cl.max() * 0.03, f'{v:,}', ha='center', fontsize=13, color=INK, weight='bold')
ax.set_xticks(range(4)); ax.set_xticklabels(cl.index, fontsize=12, color=INK)
ax.tick_params(length=0); ax.set_yticks([]); ax.set_ylim(0, cl.max() * 1.18)
for s in ax.spines.values(): s.set_visible(False)
ax.spines['bottom'].set_visible(True); ax.spines['bottom'].set_color(P_LIGHT)
fig.text(0.76, 0.045, f'仅 {cl.sum():,} 条（{cl.sum()/N:.1%}）有冷却信息，几乎全部为美国记录', fontsize=9.5, color=MUTED)

out = f'{root}/viz/global_dc_dashboard.png'
fig.savefig(out, dpi=110, facecolor=BG)
print(out)
