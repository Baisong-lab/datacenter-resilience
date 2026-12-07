"""服务对象关系第一版概览图：python -I make_service_overview.py <global_dc 目录>"""
import csv, json, os, sys
from collections import Counter
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
fm.fontManager.addfont('/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc')
plt.rcParams['font.family'] = 'WenQuanYi Zen Hei'
ROOT = sys.argv[1]; S = os.path.join(ROOT, "output", "service")
sys.path.insert(0, os.path.join(ROOT, "scripts")); from sector_map import ICIO_LABEL
INK, MUTED, BLUE, GRID = "#191919", "#666666", "#257de0", "#e6e6e6"
summ = list(csv.DictReader(open(os.path.join(S, "facility_service_summary.csv"), encoding="utf-8-sig")))
dep = list(csv.DictReader(open(os.path.join(S, "dc_dependency.csv"), encoding="utf-8-sig")))
N = len(summ)
has = lambda r: r["has_direct"] == "1" or r["has_indirect"] == "1"
cov = [("有任意企业依赖", sum(has(r) for r in summ)), ("直接（网络在场/租户）", sum(r["has_direct"] == "1" for r in summ)),
       ("间接（云/托管/CDN/SaaS）", sum(r["has_indirect"] == "1" for r in summ)),
       ("含非电信/IT 行业企业", sum(int(r["n_non_telecom_it_companies"]) > 0 for r in summ))]
comp = {}
for d in dep:
    if d["dc_id"] and d["relation_type"] not in ("operator", "owner"): comp[d["company_id"]] = d["icio_sector"]
sec = Counter(v or "未识别" for v in comp.values())
ctry = Counter(r["country_iso3"] for r in summ if has(r)).most_common(15)

fig, ax = plt.subplots(1, 3, figsize=(18, 7.5), gridspec_kw=dict(width_ratios=[1, 1.25, 1]))
def barh(a, labels, vals, fmt, title):
    y = range(len(vals))[::-1]
    a.barh(list(y), vals, color=BLUE, height=0.62)
    a.set_yticks(list(y)); a.set_yticklabels(labels, fontsize=10, color=INK)
    for yi, v in zip(y, vals): a.text(v, yi, " " + fmt(v), va="center", fontsize=9, color=MUTED)
    a.set_title(title, fontsize=13, color=INK, loc="left", weight="bold")
    for s in ("top", "right"): a.spines[s].set_visible(False)
    a.spines["left"].set_color(GRID); a.spines["bottom"].set_color(GRID)
    a.tick_params(axis="x", colors=MUTED, labelsize=9); a.xaxis.grid(True, color=GRID); a.set_axisbelow(True)
    a.set_xlim(0, max(vals) * 1.22)
barh(ax[0], [k for k, _ in cov], [v / N * 100 for _, v in cov], lambda v: f"{v:.1f}%", f"设施覆盖率（共 {N:,} 个设施）")
top = [k for k, _ in sec.most_common() if k not in ("J61", "J62_63", "未识别")][:18]
barh(ax[1], [f"{k} {ICIO_LABEL.get(k, '')}" for k in top], [sec[k] for k in top], lambda v: f"{v:,}",
     f"与设施相连的企业数：按 ICIO 部门\n（另有电信 {sec['J61']:,}、IT {sec['J62_63']:,}、未识别 {sec['未识别']:,}）")
barh(ax[2], [k for k, _ in ctry], [v for _, v in ctry], lambda v: f"{v:,}", "有企业依赖的设施数：前 15 国")
fig.suptitle("全球数据中心服务对象关系 v0.1（PeeringDB + DCWMap + Wikidata 企业 DNS 推断，2026-12-07）", fontsize=16, color=INK, weight="bold")
fig.text(0.01, 0.01, "直接 = PeeringDB/DCWMap 列出的在场网络与租户；间接 = 企业官网 DNS→云区域/托管商/CDN/邮件 SaaS→设施（低置信度，按设施数均分权重）。行业：Wikidata P452、PeeringDB 类型与名称关键词。",
         fontsize=9, color=MUTED)
plt.tight_layout(rect=(0, 0.03, 1, 0.94))
out = os.path.join(ROOT, "viz", "service_relations_overview.png"); plt.savefig(out, dpi=130, facecolor="white"); print(out)
