"""今日成果图（竖版，适合手机）：工作流程概览 + 字段覆盖率前后对比。
用法: python -I make_daily_summary.py <global_dc 目录>"""
import sys, json
import pandas as pd, numpy as np
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
from matplotlib import font_manager as fm

root = sys.argv[1]; out = f'{root}/viz'
fm.fontManager.addfont('/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc')
plt.rcParams['font.family'] = 'WenQuanYi Zen Hei'
P_DARK, P_MID, P_LIGHT, P_PALE = '#5B3F8C', '#8E79B8', '#C9BEDF', '#EEEAF5'
INK, MUTED, BG = '#2B2540', '#7A7590', '#FAF9FC'
o = f'{root}/output/'
rep = json.load(open(o + 'coverage_report.json', encoding='utf-8'))
srep = json.load(open(o + 'service/service_coverage_report.json', encoding='utf-8'))
d = pd.read_csv(o + 'global_dc_facilities.csv', encoding='utf-8-sig', low_memory=False)
rel = pd.read_csv(o + 'facility_operator_relations.csv', encoding='utf-8-sig', low_memory=False)
cs = pd.read_csv(o + 'facility_coverage_summary.csv', encoding='utf-8-sig', low_memory=False)
ncov = sum(1 for _ in open(o + 'facility_coverage.csv', encoding='utf-8-sig')) - 1
N = len(d); ms = rep['合并统计']

# ---------- 图 1：工作流程 ----------
fig = plt.figure(figsize=(7.2, 12.8), dpi=150, facecolor=BG)
def box(x, y, w, h, fc='white', ec=P_LIGHT, lw=1.2):
    fig.patches.append(FancyBboxPatch((x, y), w, h, boxstyle='round,pad=0,rounding_size=0.012', transform=fig.transFigure, fc=fc, ec=ec, lw=lw))
def arrow(y0, y1):
    fig.patches.append(FancyArrowPatch((0.5, y0), (0.5, y1), transform=fig.transFigure, arrowstyle='-|>', mutation_scale=22, color=P_MID, lw=2.5))
T = lambda x, y, s, **k: fig.text(x, y, s, **{'color': INK, 'va': 'center', **k})
T(0.5, 0.965, '今日数据工作流程', ha='center', fontsize=22)
T(0.5, 0.94, '全球数据中心设施级数据集 v0.1 · 2026-12-07', ha='center', fontsize=11, color=MUTED)

# ① 来源
src = d.sources.str.split(';').explode().replace({'OSM（已建成并被测绘，推定）': 'OSM', 'ATLAS_raw': 'ATLAS', 'Zer0_cloud_region': 'Zer0'})
src = src.groupby(level=0).unique().explode().value_counts()
names = {'ATLAS': 'ATLAS（底表）', 'DCWMap': 'DCWMap 数据中心地图', 'PeeringDB': 'PeeringDB', 'OSM': 'OpenStreetMap',
         'ComputeAtlas': 'Compute Atlas（美）', 'SciData_CN2024': 'SciData 中国 POI', 'tedngai': 'AI 园区（tedngai）',
         'Zer0': 'Zer0 / 云区域', 'Google': 'Google PUE', 'philippemiron': 'philippemiron', 'JapanDCWatch': 'Japan DC Watch'}
box(0.05, 0.665, 0.90, 0.255)
T(0.08, 0.9, f'① 收集 {len(src)} 个公开来源', fontsize=15, weight='bold', color=P_DARK)
T(0.92, 0.9, '每个来源参与的设施数', fontsize=9, color=MUTED, ha='right')
for i, (k, v) in enumerate(src.items()):
    x, y = 0.08 + (i % 2) * 0.43, 0.865 - (i // 2) * 0.034
    T(x, y, names.get(k, k), fontsize=10.5)
    T(x + 0.39, y, f'{v:,}', fontsize=10.5, ha='right', color=P_DARK, weight='bold')
arrow(0.662, 0.632)

# ② 去重
box(0.05, 0.505, 0.90, 0.125)
T(0.08, 0.61, '② 跨来源去重合并', fontsize=15, weight='bold', color=P_DARK)
steps = [(f'{ms["候选记录对"]:,}', '候选记录对'), (f'{ms["自动合并边"]:,}', '自动合并'), (f'{ms["待复核记录对"]:,}', '待人工复核')]
for i, (v, l) in enumerate(steps):
    x = 0.2 + i * 0.3
    T(x, 0.565, v, fontsize=19, ha='center', weight='bold', color=P_DARK)
    T(x, 0.533, l, fontsize=10, ha='center', color=MUTED)
T(0.5, 0.515, '按坐标、门牌、邮编、运营商、站点代码打分；人工审核网页已上线', fontsize=8.8, ha='center', color=MUTED)
arrow(0.502, 0.472)

# ③ 产出
T(0.08, 0.455, '③ 产出 4 张表', fontsize=15, weight='bold', color=P_DARK)
nrel_multi = int((rel.groupby('dc_id').size() > 1).sum())
pdb = cs[cs.n_networks > 0]
cards = [
    ('设施主表', f'{N:,}', '条设施', [f'{d.country_iso3.nunique()} 个国家/地区', f'有坐标 {d.lat.notna().sum():,}（建筑级 {rep["字段覆盖"]["坐标（建筑级/轮廓）"][0]:,}）',
                                     f'有容量 {d.it_capacity_mw.notna().sum():,} · 有面积 {d.building_area_m2.notna().sum():,}']),
    ('运营主体关系表', f'{len(rel):,}', '行（转租路径）', [f'{nrel_multi:,} 个设施有多个主体', '房东 → 运营商 → 租户/转售商', f'租户/转售类 {rel.level.eq(2).sum():,} 行']),
    ('服务覆盖范围表', f'{ncov:,}', '行', ['7 种方法（网络、IXP、云区域、半径…）', f'{len(pdb):,} 个设施有 PeeringDB 网络', f'覆盖 {pdb.country_iso3.nunique()} 个国家']),
    ('企业依赖表', f'{srep["依赖边总数"]:,}', '条依赖边', [f'{srep["涉及企业数"]:,} 家企业，已标行业 {int(srep["企业行业已识别"].split("/")[0]):,}',
                                               f'{int(srep["有直接依赖（PeeringDB/DCWMap 在场或租户）"].split("（")[0]):,} 个设施有企业依赖', '行业按 OECD ICIO 部门']),
]
for i, (t, v, u, lines) in enumerate(cards):
    x, y = 0.05 + (i % 2) * 0.46, 0.235 - (i // 2) * 0.205
    box(x, y, 0.44, 0.195, fc=P_PALE, ec='none')
    T(x + 0.025, y + 0.17, t, fontsize=12.5, weight='bold')
    T(x + 0.025, y + 0.128, v, fontsize=20, weight='bold', color=P_DARK)
    T(x + 0.025, y + 0.095, u, fontsize=9.5, color=MUTED)
    for j, l in enumerate(lines):
        T(x + 0.025, y + 0.068 - j * 0.023, l, fontsize=8.6)
fig.text(0.5, 0.012, '数据与脚本：global_dc/（raw 快照 + scripts 可复现）', ha='center', fontsize=8.5, color=MUTED)
fig.savefig(f'{out}/daily_workflow.png', facecolor=BG)

# ---------- 图 2：字段覆盖率对比 ----------
atlas = json.load(open(f'{root}/raw/atlas_datacenters.json', encoding='utf-8'))
na = len(atlas)
def a(f): return sum(1 for r in atlas if r.get(f) not in (None, '', [], 0)) / na
cur = {k: float(v[1].rstrip('%')) / 100 for k, v in rep['字段覆盖'].items()}
# 上午 v0.1（加入 DCWMap 与跨来源去重之前，23,984 条）的覆盖率，取自当时的 coverage_report
am = {'运营商': .908, '坐标（任意）': .647, '坐标（建筑级/轮廓）': .336, 'IT 容量 MW（任意口径）': .080, '建筑/设施面积': .126,
      '用地面积': .060, '设施类型（有来源依据，非默认）': .090, '运营状态（已知）': .476, '冷却方式': .024, 'PUE': .004}
base = {'运营商': a('company'), '坐标（任意）': a('city_coords'), '坐标（建筑级/轮廓）': 0, 'IT 容量 MW（任意口径）': a('capacity_mw'),
        '建筑/设施面积': 0, '用地面积': 0, '设施类型（有来源依据，非默认）': 0, '运营状态（已知）': a('status'), '冷却方式': 0, 'PUE': 0}
lab = {'运营商': '运营商', '坐标（任意）': '坐标（任意精度）', '坐标（建筑级/轮廓）': '坐标（建筑级）', 'IT 容量 MW（任意口径）': '容量 MW',
       '建筑/设施面积': '建筑/设施面积', '用地面积': '用地面积', '设施类型（有来源依据，非默认）': '设施类型（有依据）',
       '运营状态（已知）': '运营状态', '冷却方式': '冷却方式', 'PUE': 'PUE'}
keys = list(lab)
fig = plt.figure(figsize=(7.2, 11), dpi=150, facecolor=BG)
fig.text(0.5, 0.965, '字段覆盖率：从 ATLAS 到合并数据集', ha='center', va='center', fontsize=19, color=INK)
kp = [(f'{na:,}', 'ATLAS 原始', P_LIGHT), ('23,984', '上午 v0.1', P_MID), (f'{N:,}', '当前（去重后）', P_DARK)]
for i, (v, l, c) in enumerate(kp):
    x = 0.2 + i * 0.3
    fig.text(x, 0.915, v, ha='center', va='center', fontsize=17, color=c if i else '#9C8FBF', weight='bold')
    fig.text(x, 0.89, l + ' 条', ha='center', va='center', fontsize=9.5, color=MUTED)
ax = fig.add_axes([0.3, 0.07, 0.6, 0.78])
h = 0.26
for j, (vals, col, nm) in enumerate([(base, P_LIGHT, 'ATLAS 原始'), (am, P_MID, '上午 v0.1（简单去重）'), (cur, P_DARK, '当前 v0.1（加 DCWMap + 实体匹配去重）')]):
    ys = np.arange(len(keys))[::-1] + (1 - j) * h
    ax.barh(ys, [vals[k] for k in keys], height=h, color=col, label=nm)
    if j == 2:
        for y, k in zip(ys, keys):
            ax.text(vals[k] + 0.015, y, f'{vals[k]:.1%}', va='center', fontsize=9.5, color=P_DARK, weight='bold')
for y, k in zip(np.arange(len(keys))[::-1], keys):
    ax.text(-0.03, y, lab[k], ha='right', va='center', fontsize=11, color=INK)
    dlt = cur[k] - base[k]
    ax.text(1.16, y, f'+{dlt * 100:.1f}' if dlt > 0.0005 else ('—' if abs(dlt) <= 0.0005 else f'{dlt * 100:.1f}'), ha='right', va='center', fontsize=9.5, color=MUTED)
ax.text(1.16, len(keys) - 0.35, '较 ATLAS\n(百分点)', ha='right', va='bottom', fontsize=8, color=MUTED)
ax.set_xlim(0, 1.16); ax.set_ylim(-0.6, len(keys) - 0.4); ax.axis('off')
ax.legend(loc='lower right', bbox_to_anchor=(0.86, 0.0), ncol=1, fontsize=9, frameon=True, framealpha=0.95, edgecolor=P_LIGHT)
fig.text(0.06, 0.035, 'ATLAS 坐标全部为城市中心点；运营商覆盖率下降是因为新增来源（如 SciData 中国 POI）没有运营商名称。\n'
         '“当前”容量含 DCWMap 总电力口径，明确为 IT 负载的仅 0.6%。', fontsize=8.3, color=MUTED, linespacing=1.6)
fig.savefig(f'{out}/field_coverage_before_after.png', facecolor=BG)
print('ok', len(src), na)
