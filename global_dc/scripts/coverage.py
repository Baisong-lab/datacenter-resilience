"""单个数据中心的服务覆盖范围（facility_coverage）。

用法: python -I coverage.py <global_dc 目录> [国家 ISO3,逗号分隔，默认 GBR,DEU]
输入: output/global_dc_facilities.csv、output/facility_operator_relations.csv、
      raw/peeringdb_global_2026-12-07/（PeeringDB 全球网络在场聚合 + IXP 列表；缺失时用 peeringdb_gb_de_2026-12-07）、raw/countries.geojson
输出: output/facility_coverage.csv（每行 = 设施 × 覆盖地区）、output/facility_coverage_summary.csv（每设施一行）
字段定义见 README「服务覆盖范围」一节。
"""
import csv, json, math, os, re, sys
from collections import Counter, defaultdict

import pycountry
from shapely.geometry import Point, shape
from shapely.ops import nearest_points

ROOT = sys.argv[1]
ISO_ARG = sys.argv[2] if len(sys.argv) > 2 else "ALL"
ISO = None if ISO_ARG == "ALL" else set(ISO_ARG.split(","))
# 优先用全球聚合（service_relations.py 由 PeeringDB 全量快照生成）；没有时退回英德试点
PDB_DIR = os.path.join(ROOT, "raw", "peeringdb_global_2026-12-07")
if not os.path.exists(os.path.join(PDB_DIR, "fac_network_presence_agg.txt")):
    PDB_DIR = os.path.join(ROOT, "raw", "peeringdb_gb_de_2026-12-07")
AS_OF_PDB = "2026-12-07"
OUT = os.path.join(ROOT, "output")

SCOPE = {"G": ("全球", "global", "GLOBAL", "全球"), "EU": ("洲际/大区", "continent", "EUR", "欧洲"),
         "NA": ("洲际/大区", "continent", "NAM", "北美"), "AP": ("洲际/大区", "continent", "APAC", "亚太"),
         "SA": ("洲际/大区", "continent", "SAM", "南美"), "AF": ("洲际/大区", "continent", "AFR", "非洲"),
         "AU": ("洲际/大区", "continent", "OCE", "大洋洲"), "ME": ("洲际/大区", "continent", "MEA", "中东"),
         "R": ("国家/区域", "country", None, None), "ND": ("未披露", "unknown", "ND", "未披露")}
TYPE = {"N": "NSP 网络服务商", "I": "接入网/ISP", "C": "内容/云", "E": "企业", "R": "教育科研", "P": "非营利",
        "S": "路由服务器", "V": "网络服务", "O": "政府", "X": "未披露"}


def a2_to_a3(a2):
    try:
        return pycountry.countries.get(alpha_2=a2).alpha_3
    except Exception:
        return a2


def cname(a3):
    try:
        return pycountry.countries.get(alpha_3=a3).name
    except Exception:
        return a3


def hav(lat1, lon1, lat2, lon2):
    p = math.pi / 180
    a = math.sin((lat2 - lat1) * p / 2) ** 2 + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2
    return 12742 * math.asin(math.sqrt(a))


def counts(s):
    out = []
    for tok in (s or "").split():
        m = re.match(r"^(\?\?|[A-Z]+)(\d+)$", tok)
        if m:
            out.append((m.group(1), int(m.group(2))))
    return out


# ---------------------------------------------------------------- 读入
fac = [r for r in csv.DictReader(open(os.path.join(OUT, "global_dc_facilities.csv"), encoding="utf-8-sig"))
       if ISO is None or r["country_iso3"] in ISO]
rel = defaultdict(list)
for r in csv.DictReader(open(os.path.join(OUT, "facility_operator_relations.csv"), encoding="utf-8-sig")):
    rel[r["dc_id"]].append(r)
pdb = {}
for line in open(os.path.join(PDB_DIR, "fac_network_presence_agg.txt"), encoding="utf-8"):
    p = line.rstrip("\n").split("|")
    if len(p) < 7:
        continue
    ix = [x.lstrip("x") for x in re.split(r"[ ,]+", p[6]) if x]
    pdb[p[0]] = dict(n=int(p[2]), scope=counts(p[3]), typ=counts(p[4]), org=counts(p[5]), ix=ix)
ixl = {}
for line in open(os.path.join(PDB_DIR, "ix.txt"), encoding="utf-8"):
    i, name, city, cc = line.rstrip("\n").split("|")
    ixl[i] = dict(name=name, city=city, cc=a2_to_a3(cc))
cpolys = []
for f in json.load(open(os.path.join(ROOT, "raw", "countries.geojson"), encoding="utf-8"))["features"]:
    try:
        cpolys.append((a2_to_a3(f["properties"]["code"]), f["properties"]["name"], shape(f["geometry"])))
    except Exception:
        pass
# 运营商足迹（全表）
allfac = list(csv.DictReader(open(os.path.join(OUT, "global_dc_facilities.csv"), encoding="utf-8-sig")))
foot = defaultdict(Counter)
for r in allfac:
    if r["operator"]:
        foot[r["operator"]][r["country_iso3"]] += 1
CLOUD = {"Amazon", "Microsoft", "Google", "Alibaba Cloud", "Tencent", "Huawei", "Oracle", "IBM", "OVHcloud"}

rows, summ = [], []


def continent(r):
    if r["lat"] in ("", None):
        return "", ""
    la, lo = float(r["lat"]), float(r["lon"])
    if 12 <= la <= 42 and 34 <= lo <= 63 and not (la > 36 and lo < 45):
        return "MEA", "中东"
    if 35 <= la <= 72 and -25 <= lo <= 45:
        return "EUR", "欧洲"
    if la >= 7 and -170 <= lo <= -50:
        return "NAM", "北美"
    if la < 13 and -82 <= lo <= -34:
        return "SAM", "南美"
    if -35 <= la <= 37 and -18 <= lo <= 52:
        return "AFR", "非洲"
    if la <= -10 and 110 <= lo <= 180:
        return "OCE", "大洋洲"
    return "APAC", "亚太"
A2 = defaultdict(str)
for _c in pycountry.countries:
    A2[_c.alpha_3] = _c.alpha_2
# DCWMap（map.datacente.rs 2026-12-07 快照）：每设施的 IXP / 网络 / 云 / CDN / 光纤列表
DCW = {}
_dp = os.path.join(ROOT, "raw", "datacenters_rs_2026-12-07", "world.json")
if os.path.exists(_dp):
    for f in json.load(open(_dp, encoding="utf-8"))["features"]:
        DCW[f["properties"]["id"]] = f["properties"]


def add(r, level, rtype, code, name, metric, value, share, method, basis, conf, source):
    rows.append(dict(dc_id=r["dc_id"], facility_name=r["name"], operator=r["operator"], country_iso3=r["country_iso3"],
                     city=r["city"], coverage_level=level, region_type=rtype, region_code=code, region_name=name,
                     metric=metric, value=value, share=share, method=method, basis=basis, confidence=conf, source=source))


def countries_within(lat, lon, km):
    pt = Point(lon, lat)
    out = []
    for a3, nm, poly in cpolys:
        minx, miny, maxx, maxy = poly.bounds
        # 粗筛：经纬度框距离
        dlat = max(miny - lat, 0, lat - maxy) * 111
        dlon = max(minx - lon, 0, lon - maxx) * 111 * max(math.cos(math.radians(lat)), 0.2)
        if math.hypot(dlat, dlon) > km * 1.3:
            continue
        q = nearest_points(pt, poly)[1]
        d = 0 if poly.contains(pt) else hav(lat, lon, q.y, q.x)
        if d <= km:
            out.append((a3, nm, round(d)))
    return sorted(out, key=lambda t: t[2])


for r in fac:
    pids = [s.split(":", 1)[1] for s in r["source_ids"].split(";") if s.startswith("PeeringDB:")]
    P = [pdb[i] for i in pids if i in pdb]
    n_net = sum(p["n"] for p in P)
    ix_ids = sorted({i for p in P for i in p["ix"]}, key=int)
    iso = r["country_iso3"]
    src_pdb = f"PeeringDB netfac/net/org/ixfac（{AS_OF_PDB}）；fac " + ",".join(pids)
    # M1 网络服务地域（info_scope）
    if n_net:
        sc = Counter()
        for p in P:
            for k, v in p["scope"]:
                sc[k] += v
        for k, v in sc.most_common():
            lvl, rt, code, nm = SCOPE.get(k, SCOPE["ND"])
            if k == "R":
                code, nm = iso, cname(iso) + "（国内/区域）"
            add(r, lvl, rt, code, nm, "在场网络数（按网络自报服务地域）", v, round(v / n_net, 3),
                "M1_网络服务地域", "PeeringDB 中在该设施有接入的网络，按其 info_scope（Regional/Europe/Global…）计数",
                "中", src_pdb)
        # M2 网络归属国
        oc = Counter()
        for p in P:
            for k, v in p["org"]:
                oc[k] += v
        for k, v in oc.most_common(10):
            if k == "??":
                continue
            a3 = a2_to_a3(k)
            add(r, "国家" if a3 == iso else "跨境国家", "country", a3, cname(a3), "在场网络数（按网络所属组织国家）", v,
                round(v / n_net, 3), "M2_网络来源国", "在场网络所属组织的注册国家；外国网络多表示该设施对该国用户/流量有服务或中转作用",
                "中", src_pdb)
    # M3 IXP 城域互联
    for i in ix_ids:
        x = ixl.get(i)
        if not x:
            continue
        multi = "," in x["city"]
        add(r, "多城市互联" if multi else "城域", "metro", x["cc"], f"{x['name']}（{x['city']}）", "IXP 在场", 1, "",
            "M3_IXP", "设施内有该交换中心的接入点；IXP 覆盖的城市即该设施的城域互联范围", "高", src_pdb)
    # M4 云区域服务市场
    ops = {e["entity"] for e in rel.get(r["dc_id"], [])} | {r["operator"]}
    cloud_ops = sorted(o for o in ops if o in CLOUD)
    if cloud_ops or r["facility_type"] == "云计算相关":
        who = ", ".join(cloud_ops) or r["operator"]
        add(r, "国家", "country", iso, cname(iso), "云区域服务市场（数据驻留）", "", "", "M4_云区域",
            f"{who} 在该国的云区域/设施：数据驻留与本国客户优先由该区域服务", "中",
            "云厂商公开区域列表（经 Zer0codestuff 快照）+ 运营主体关系表")
        cc_, cn_ = continent(r)
        if cc_:
            add(r, "洲际/大区", "continent", cc_, cn_, "云区域服务市场（低延迟覆盖）", "", "", "M4_云区域",
                f"云区域通常面向所在大区（{cn_}）的客户提供跨境低延迟服务", "低", "推定（按坐标划分大区）")
    # M7 DCWMap 列名的互联与服务接入
    dids = [s.split(":", 1)[1] for s in r["source_ids"].split(";") if s.startswith("DCWMap:")]
    D = [DCW[i] for i in dids if i in DCW]
    dcw_net = 0
    if D:
        src_d = "map.datacente.rs /api/geo/world（2026-12-07）；id " + ",".join(dids)
        metro = r["city"] or cname(iso)
        def lst(k):
            out = []
            for d in D:
                for v in d.get(k) or []:
                    if v not in out:
                        out.append(v)
            return out
        ixs, nets, clouds, cdns, fib = lst("ixps"), lst("networks"), lst("clouds"), lst("cdns"), lst("fibres")
        dcw_net = len(nets)
        for x in ixs:
            add(r, "城域", "metro", iso, f"{x}（{metro}）", "IXP 在场（DCWMap 列名）", 1, "", "M7_DCWMap",
                "DCWMap 设施档案列出的交换中心", "中", src_d)
        if nets:
            add(r, "城域/区域", "metro", iso, metro, "在场网络数（DCWMap 列名）", len(nets), "", "M7_DCWMap",
                "在场网络：" + "、".join(nets[:40]) + ("…" if len(nets) > 40 else ""), "中", src_d)
        if clouds:
            add(r, "国家", "country", iso, cname(iso), "云接入（on-ramp）", len(clouds), "", "M7_DCWMap",
                "可直连的云：" + "、".join(clouds), "中", src_d)
        if cdns:
            add(r, "城域/区域", "metro", iso, metro, "CDN 节点", len(cdns), "", "M7_DCWMap",
                "设施内的 CDN：" + "、".join(cdns) + "（CDN 节点为周边城市/国家的终端用户提供内容）", "中", src_d)
        if fib:
            add(r, "城域/区域", "metro", iso, metro, "光纤/电信接入商", len(fib), "", "M7_DCWMap",
                "光纤接入：" + "、".join(fib[:40]), "中", src_d)
    # M5 延迟/距离服务半径
    if r["lat"] not in ("", None) and r["coord_precision"] in ("建筑轮廓", "建筑级", "建筑级（地址编码）", "未知精度", "近似", "近似（地址编码）", "近似（区域）", "城市中心点"):
        lat, lon = float(r["lat"]), float(r["lon"])
        name = (r["name"] or "").lower()
        if r["facility_type"] in ("云计算相关", "AI相关") or cloud_ops:
            tier, km = "区域（超大规模/云/AI）", 1500
        elif max(n_net, dcw_net) >= 50 or len(ix_ids) >= 3:
            tier, km = "区域枢纽（互联中心）", 1000
        elif re.search(r"\bedge\b", name):
            tier, km = "边缘", 50
        elif max(n_net, dcw_net) >= 1 or any(e["role"] in ("托管/转售商",) for e in rel.get(r["dc_id"], [])):
            tier, km = "城域/区域（托管）", 300
        else:
            tier, km = "城域（企业/小型）", 50
        rtt = round(km / 100 * 1.5, 1)
        cs = countries_within(lat, lon, km)
        for a3, nm, d in cs:
            add(r, tier, "radius", a3, nm, f"服务半径 {km} km 内（往返时延约 ≤{rtt} ms）", d, "", "M5_延迟半径",
                f"按设施层级设定半径：光纤往返约 1 ms/100 km × 1.5 路由系数；value = 设施到该国最近边界距离 km", "低",
                f"规则；坐标精度={r['coord_precision']}")
    else:
        tier, km = "", ""
    # M6 运营商市场范围
    fp = foot.get(r["operator"], Counter())
    if fp:
        nc = len(fp)
        lvl = "全球" if nc >= 10 else "洲际/大区" if nc >= 3 else "国家"
        add(r, lvl, "operator_footprint", ";".join(k for k, _ in fp.most_common(15)), f"{r['operator']} 在 {nc} 个国家有设施",
            "运营商设施覆盖国家数", nc, "", "M6_运营商市场", "运营商在本数据集中的设施分布国家（不等于该设施本身的客户范围）", "中",
            "global_dc_facilities.csv")
    summ.append(dict(dc_id=r["dc_id"], facility_name=r["name"], operator=r["operator"], country_iso3=iso, city=r["city"],
                     peeringdb_fac_ids=";".join(pids), n_networks=n_net, n_ixp=len(ix_ids),
                     dcwmap_ids=";".join(dids), dcwmap_networks=dcw_net,
                     share_global_networks=round(sum(v for p in P for k, v in p["scope"] if k == "G") / n_net, 3) if n_net else "",
                     share_foreign_networks=round(sum(v for p in P for k, v in p["org"] if k not in ("??", A2[iso])) /
                                                  max(sum(v for p in P for k, v in p["org"] if k != "??"), 1), 3) if n_net else "",
                     service_tier=tier, radius_km=km,
                     operator_countries=len(fp),
                     coverage_methods=";".join(sorted({x["method"] for x in rows if x["dc_id"] == r["dc_id"]}))))

COLS = ["dc_id", "facility_name", "operator", "country_iso3", "city", "coverage_level", "region_type", "region_code",
        "region_name", "metric", "value", "share", "method", "basis", "confidence", "source"]
with open(os.path.join(OUT, "facility_coverage.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=COLS)
    w.writeheader()
    w.writerows(rows)
with open(os.path.join(OUT, "facility_coverage_summary.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(summ[0].keys()))
    w.writeheader()
    w.writerows(summ)
print("facilities", len(fac), "rows", len(rows))
print(Counter(x["method"] for x in rows))
print("with PeeringDB networks", sum(1 for s in summ if s["n_networks"]), "with IXP", sum(1 for s in summ if s["n_ixp"]))
print(Counter(s["service_tier"] for s in summ))
