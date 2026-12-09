"""全球数据中心服务对象关系：设施 → 网络/组织(ASN) → 企业 → 行业（ISIC Rev.4 / OECD ICIO）。

用法: python -I service_relations.py <global_dc 目录>
输入: raw/service_2026-12-07/（PeeringDB 全量 net/org/netfac/fac/ix/ixfac、CAIDA as2org、iptoasn、云 IP 段、
      Wikidata 企业、企业域名 DNS），output/global_dc_facilities.csv、output/facility_operator_relations.csv、
      raw/datacenters_rs_2026-12-07/world.json
输出: raw/peeringdb_global_2026-12-07/（coverage.py 用的全球网络在场聚合，格式同英德试点）
      output/service/ 下 company.csv、network_entity.csv、dc_dependency.csv、cloud_region_facility.csv、
      facility_service_summary.csv、facility_sector_exposure.csv、service_coverage_report.json
字段与置信度规则见 README「服务对象关系」一节。
"""
import csv, gzip, ipaddress, json, math, os, re, sys, bisect
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sector_map import ICIO_LABEL, isic_to_icio, classify_text, classify_industry, PDB_TYPE
from cloud_regions import R as CLOUD_REGIONS

ROOT = sys.argv[1]
RAW = os.path.join(ROOT, "raw", "service_2026-12-07")
OUT = os.path.join(ROOT, "output", "service")
AGG = os.path.join(ROOT, "raw", "peeringdb_global_2026-12-07")
ASOF = "2026-12-07"
os.makedirs(OUT, exist_ok=True); os.makedirs(AGG, exist_ok=True)

def rd(p): return list(csv.DictReader(open(p, encoding="utf-8-sig")))
def pdb(o): return [x for x in json.load(open(os.path.join(RAW, "peeringdb", o + ".json"), encoding="utf-8"))["data"] if x.get("status", "ok") == "ok"]
def wr(name, rows, cols):
    with open(os.path.join(OUT, name), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore"); w.writeheader(); w.writerows(rows)
    print("wrote", name, len(rows))

LEGAL = r"\b(inc|incorporated|ltd|limited|llc|l\.l\.c|gmbh|mbh|ag|sa|s\.a|sas|sarl|spa|s\.p\.a|srl|plc|corp|corporation|co|company|bv|b\.v|nv|n\.v|ab|oy|oyj|as|a/s|asa|pte|pty|kk|k\.k|holdings?|group|the|se|kg|ug|sro|s\.r\.o|sp\.? z\.?o\.?o|lp|llp|jsc|pjsc|ojsc|ooo|zao|tbk|bhd|sdn|ltda|s\.a\.s|de c\.v|cv)\b"
def norm(s):
    s = (s or "").lower()
    s = re.sub(r"\(as\d+\)|\bas\d+\b", " ", s)
    s = re.sub(r"[.,'’\"()&/+-]", " ", s)
    s = re.sub(LEGAL, " ", s)
    return re.sub(r"\s+", " ", s).strip()
def domain_of(u):
    u = (u or "").strip().lower()
    if not u: return None
    if "://" not in u: u = "http://" + u
    try:
        from urllib.parse import urlparse
        h = urlparse(u).hostname or ""
    except Exception:
        return None
    h = h[4:] if h.startswith("www.") else h
    return h if "." in h and not re.match(r"^[\d.]+$", h) else None
def reg_domain(d):
    """粗略注册域：取最后两段（若倒数第二段是 co/com/net/org/ac/gov/edu 则取三段）。"""
    if not d: return None
    p = d.split(".")
    if len(p) >= 3 and p[-2] in ("co", "com", "net", "org", "ac", "gov", "edu", "or", "ne", "go"): return ".".join(p[-3:])
    return ".".join(p[-2:])
def hav(a, b, c, d):
    p = math.pi / 180
    x = math.sin((c - a) * p / 2) ** 2 + math.cos(a * p) * math.cos(c * p) * math.sin((d - b) * p / 2) ** 2
    return 12742 * math.asin(math.sqrt(x))

import pycountry
def a3(a2):
    try: return pycountry.countries.get(alpha_2=a2).alpha_3
    except Exception: return a2 or ""

# ------------------------------------------------------------------ 设施
fac = rd(os.path.join(ROOT, "output", "global_dc_facilities.csv"))
F = {r["dc_id"]: r for r in fac}
pdb2dc, dcw2dc = {}, {}
for r in fac:
    for s in r["source_ids"].split(";"):
        if s.startswith("PeeringDB:"): pdb2dc[s.split(":", 1)[1]] = r["dc_id"]
        elif s.startswith("DCWMap:"): dcw2dc[s.split(":", 1)[1]] = r["dc_id"]
rel = rd(os.path.join(ROOT, "output", "facility_operator_relations.csv"))

# ------------------------------------------------------------------ PeeringDB
P_net, P_org, P_nf, P_fac, P_ix, P_ixf = pdb("net"), pdb("org"), pdb("netfac"), pdb("fac"), pdb("ix"), pdb("ixfac")
org = {o["id"]: o for o in P_org}; net = {n["id"]: n for n in P_net}; pfac = {f["id"]: f for f in P_fac}
def itype(n):
    t = n.get("info_types") or ([n["info_type"]] if n.get("info_type") else [])
    return t[0] if t else ""

# 1) 全球网络在场聚合（与 peeringdb_gb_de 同格式，供 coverage.py M1–M3）
SC = {"Regional": "R", "North America": "NA", "Asia Pacific": "AP", "Europe": "EU", "South America": "SA", "Africa": "AF",
      "Australia": "AU", "Middle East": "ME", "Global": "G"}
TC = {"NSP": "N", "Cable/DSL/ISP": "I", "Content": "C", "Enterprise": "E", "Educational/Research": "R", "Non-Profit": "P",
      "Route Server": "S", "Route Collector": "S", "Network Services": "V", "Government": "O"}
nets_at = defaultdict(set)
for x in P_nf:
    if x["net_id"] in net: nets_at[x["fac_id"]].add(x["net_id"])
ix_at = defaultdict(set)
for x in P_ixf: ix_at[x["fac_id"]].add(x["ix_id"])
def fmt(c): return " ".join(f"{k}{v}" for k, v in c.most_common())
with open(os.path.join(AGG, "fac_network_presence_agg.txt"), "w", encoding="utf-8") as f:
    for fid in sorted(pfac):
        ns = [net[i] for i in nets_at.get(fid, ())]
        sc = Counter(SC.get(n.get("info_scope"), "ND") for n in ns)
        tc = Counter(TC.get(itype(n), "X") for n in ns)
        oc = Counter((org.get(n["org_id"], {}).get("country") or "??") for n in ns)
        f.write(f"{fid}|{pfac[fid].get('country','')}|{len(ns)}|{fmt(sc)}|{fmt(tc)}|{' '.join(f'{k}{v}' for k, v in oc.most_common(10))}|{' '.join(str(i) for i in sorted(ix_at.get(fid, ())))}\n")
with open(os.path.join(AGG, "ix.txt"), "w", encoding="utf-8") as f:
    for x in sorted(P_ix, key=lambda x: x["id"]):
        f.write(f"{x['id']}|{x['name'].replace('|', '/')}|{(x.get('city') or '').replace('|', '/')}|{x.get('country','')}\n")
print("PeeringDB fac", len(pfac), "in master table", sum(str(i) in pdb2dc for i in pfac))

# ------------------------------------------------------------------ CAIDA as2org
cai_org, asn_org = {}, {}
cp = [p for p in os.listdir(os.path.join(RAW, "caida")) if p.endswith(".gz")][0]
for line in gzip.open(os.path.join(RAW, "caida", cp), "rt", encoding="utf-8"):
    d = json.loads(line)
    if d.get("type") == "Organization": cai_org[d["organizationId"]] = (d.get("name", ""), d.get("country", ""))
    elif d.get("type") == "ASN": asn_org[int(d["asn"])] = d["organizationId"]
def caida_name(asn):
    o = asn_org.get(asn); return cai_org.get(o, ("", ""))[0] if o else ""

# ------------------------------------------------------------------ Wikidata 企业
WD = {}
for k in ("listed", "large"):
    p = os.path.join(RAW, "wikidata", f"companies_{k}.json")
    if not os.path.exists(p): continue
    for b in json.load(open(p, encoding="utf-8"))["results"]["bindings"]:
        q = b["c"]["value"].rsplit("/", 1)[1]
        e = WD.setdefault(q, dict(qid=q, name="", domains=set(), inds=set(), isic=set(), iso=set(), listed=False))
        e["name"] = e["name"] or b.get("name", {}).get("value", "")
        d = domain_of(b.get("web", {}).get("value"))
        if d: e["domains"].add(d)
        if b.get("indName"): e["inds"].add(b["indName"]["value"])
        if b.get("isic"): e["isic"].add(b["isic"]["value"])
        if b.get("iso"): e["iso"].add(b["iso"]["value"])
        if k == "listed": e["listed"] = True
wd_by_dom, wd_by_name = defaultdict(list), defaultdict(list)
for q, e in WD.items():
    for d in e["domains"]: wd_by_dom[reg_domain(d)].append(q)
    if e["name"]: wd_by_name[norm(e["name"])].append(q)
print("Wikidata companies", len(WD))

def wd_sector(e):
    """Wikidata 企业行业 → (isic, 依据, 置信度)。"""
    for c in sorted(e["isic"]):
        icio, _ = isic_to_icio(c)
        if icio: return c, f"Wikidata 行业 ISIC 代码 {c}", "高"
    hits = Counter()
    for lab in e["inds"]:
        i = classify_industry(lab)
        if i: hits[i] += 1
    if hits:
        i = hits.most_common(1)[0][0]
        return i, "Wikidata 行业(P452)：" + "; ".join(sorted(e["inds"])[:4]), ("中" if len(hits) == 1 else "低")
    i, note = classify_text(e["name"])
    if i: return i, "Wikidata 企业名称关键词：" + note, "低"
    return "", "", ""

# ------------------------------------------------------------------ 企业表
companies = {}       # company_id -> dict
def add_company(cid, **kw):
    c = companies.setdefault(cid, dict(company_id=cid))
    for k, v in kw.items():
        if v not in (None, "") and not c.get(k): c[k] = v
    return c
def set_sector(c, isic, basis, conf):
    if not isic or c.get("isic_rev4"): return
    icio, _ = isic_to_icio(isic)
    if not icio: return
    c.update(isic_rev4=isic, icio_sector=icio, sector_label=ICIO_LABEL.get(icio, ""), sector_basis=basis, sector_confidence=conf)

# PeeringDB 组织 → 企业（以 org 为企业单位）
org_nets = defaultdict(list)
for n in P_net: org_nets[n["org_id"]].append(n)
pdb_org_cid = {}
name_index = defaultdict(set)   # norm name -> company ids
for oid, ns in org_nets.items():
    o = org.get(oid, {})
    cid = f"PDBORG:{oid}"; pdb_org_cid[oid] = cid
    doms = {domain_of(o.get("website"))} | {domain_of(n.get("website")) for n in ns}
    doms = {d for d in doms if d}
    types = Counter(itype(n) for n in ns)
    c = add_company(cid, name=o.get("name") or ns[0]["name"], country_iso3=a3(o.get("country")), domain=";".join(sorted(doms)[:3]),
                    asns=";".join(str(n["asn"]) for n in ns[:20]), n_asn=len(ns), pdb_info_type=types.most_common(1)[0][0],
                    source="PeeringDB org/net")
    name_index[norm(c["name"])].add(cid)
    for n in ns: name_index[norm(n["name"])].add(cid)
    # 行业判定：Wikidata（按域名，其次名称）> PeeringDB 明确类型 > 名称关键词 > PeeringDB 缺省类型
    q = None
    for d in doms:
        if wd_by_dom.get(reg_domain(d)): q = wd_by_dom[reg_domain(d)][0]; how = f"域名 {reg_domain(d)} 与 Wikidata 企业官网一致"; break
    if not q and wd_by_name.get(norm(c["name"])) and len(norm(c["name"])) >= 4:
        q = wd_by_name[norm(c["name"])][0]; how = "组织名称与 Wikidata 企业名称一致"
    if q:
        e = WD[q]; c["wikidata_qid"] = q; c["wikidata_match"] = how; e["cid"] = cid
        isic, b, cf = wd_sector(e)
        if isic: set_sector(c, isic, b + "（" + how + "）", cf if "域名" in how else "低")
    t = c.get("pdb_info_type", "")
    isic_t, note_t, default_t = PDB_TYPE.get(t, (None, "", True))
    if isic_t and not default_t: set_sector(c, isic_t, note_t, "中")
    isic_k, note_k = classify_text(" ".join([c["name"]] + [n["name"] for n in ns[:3]] + [n.get("aka", "") for n in ns[:3]]))
    if isic_k: set_sector(c, isic_k, f"名称关键词：{note_k}（PeeringDB 类型 {t or '未填'}）", "低")
    if isic_t: set_sector(c, isic_t, note_t, "低")

# Wikidata 企业（未与 PeeringDB 合并的）→ 企业
for q, e in WD.items():
    if e.get("cid"): continue
    cid = f"WD:{q}"; e["cid"] = cid
    c = add_company(cid, name=e["name"] or q, country_iso3=";".join(sorted(e["iso"])), domain=";".join(sorted(e["domains"])[:3]),
                    wikidata_qid=q, source="Wikidata（上市或≥1000 员工）")
    isic, b, cf = wd_sector(e)
    if isic: set_sector(c, isic, b, cf)
    if c.get("name"): name_index[norm(c["name"])].add(cid)

def find_company(name):
    k = norm(name)
    if len(k) < 3: return None
    s = name_index.get(k)
    return sorted(s)[0] if s else None

# ------------------------------------------------------------------ 依赖边
DEP_COLS = ["company_id", "company_name", "dc_id", "facility_name", "country_iso3", "relation_type", "service", "via_company",
            "via_node", "weight", "criticality", "evidence", "evidence_source", "observed_date", "confidence",
            "isic_rev4", "icio_sector", "sector_confidence", "evidence_layer"]
# 依赖证据分层：实测=设施级直接观测/官方清单/公开披露；半实测=测得服务器所在城市+推断具体楼；推算=规则推定位置
LAYER = {"network_presence": "实测", "network_presence_dcwmap": "实测", "cloud_onramp_dcwmap": "实测", "cdn_node_dcwmap": "实测",
         "operator": "实测", "owner": "实测", "tenant": "实测", "cloud_onramp_official": "实测", "cloud_onramp_campus": "实测",
         "ai_campus_owner": "实测", "ai_campus_user": "实测", "cloud_customer": "推算", "hosting_customer": "推算",
         "cdn_customer": "推算", "saas_customer": "推算"}
deps, seen = [], set()
def dep(cid, dc, rtype, service, via="", node="", weight=1.0, crit="", ev="", src="", conf="", obs=None, layer=None):
    key = (cid, dc, rtype, via, node)
    if key in seen: return
    seen.add(key)
    c = companies[cid]; f = F.get(dc, {})
    deps.append(dict(company_id=cid, company_name=c.get("name", ""), dc_id=dc, facility_name=f.get("name", ""),
                     country_iso3=f.get("country_iso3", ""), relation_type=rtype, service=service, via_company=via, via_node=node,
                     weight=round(weight, 4), criticality=crit, evidence=ev, evidence_source=src, observed_date=obs or ASOF, confidence=conf,
                     isic_rev4=c.get("isic_rev4", ""), icio_sector=c.get("icio_sector", ""), sector_confidence=c.get("sector_confidence", ""),
                     evidence_layer=layer or LAYER.get(rtype, "推算")))

SERVICE = {"NSP": ("传输/转接（向下游网络和企业提供连接）", "core_network"), "Cable/DSL/ISP": ("接入网（向家庭和企业用户提供上网）", "core_network"),
           "Content": ("内容/云/托管服务的服务器或接入点", "core_service"), "Enterprise": ("企业自有网络接入/托管", "core_it"),
           "Educational/Research": ("教育科研网络接入", "core_it"), "Government": ("政府网络接入", "core_it"),
           "Non-Profit": ("非营利网络接入", "core_it"), "Network Services": ("网络服务（DNS/安全/监测）", "core_service"),
           "Route Server": ("交换中心路由服务器", "infrastructure"), "Route Collector": ("路由收集器", "infrastructure")}

# D1 PeeringDB 网络在场（直接）
miss_fac = Counter()
for x in P_nf:
    n = net.get(x["net_id"])
    if not n: continue
    dc = pdb2dc.get(str(x["fac_id"]))
    if not dc: miss_fac[x["fac_id"]] += 1; continue
    t = itype(n); sv, crit = SERVICE.get(t, ("网络接入", "core_network"))
    dep(pdb_org_cid[n["org_id"]], dc, "network_presence", sv, crit=crit,
        ev=f"AS{n['asn']} {n['name']} 在 PeeringDB 设施 {x['fac_id']} 有接入（类型 {t or '未填'}，服务地域 {n.get('info_scope') or '未填'}）",
        src=f"PeeringDB netfac {x['id']}（{ASOF}）", conf="高")
print("netfac rows whose fac not in master table:", sum(miss_fac.values()), "facilities", len(miss_fac))

# D2 DCWMap 列名网络/云/CDN（按名称匹配到企业）
dcw = json.load(open(os.path.join(ROOT, "raw", "datacenters_rs_2026-12-07", "world.json"), encoding="utf-8"))
dcw_unmatched = Counter()
for ft in dcw["features"]:
    p = ft["properties"]; dc = dcw2dc.get(p["id"])
    if not dc: continue
    for k, rtype, sv, crit in (("networks", "network_presence_dcwmap", "网络接入（DCWMap 列名）", "core_network"),
                               ("clouds", "cloud_onramp_dcwmap", "云接入点 on-ramp（DCWMap 列名）", "core_service"),
                               ("cdns", "cdn_node_dcwmap", "CDN 节点（DCWMap 列名）", "edge")):
        for nm in p.get(k) or []:
            cid = find_company(nm)
            if not cid:
                dcw_unmatched[nm] += 1
                cid = f"NAME:{norm(nm)}"
                c = add_company(cid, name=nm, source="DCWMap 名称（未匹配到 PeeringDB/Wikidata）")
                isic, note = classify_text(nm)
                if isic: set_sector(c, isic, "名称关键词：" + note, "低")
                elif k != "networks": set_sector(c, "J63", "DCWMap 列为云/CDN", "中")
                else: set_sector(c, "J61", "DCWMap 列为在场网络（缺省电信）", "低")
                name_index[norm(nm)].add(cid)
            dep(cid, dc, rtype, sv, crit=crit, ev=f"DCWMap 设施 {p['id']} 的 {k} 列表含 “{nm}”",
                src=f"map.datacente.rs /api/geo/world（{ASOF}）", conf="中")

# D3 运营主体关系表（运营商/房东/租户本身就是该设施的服务对象或提供者）
ROLE = {0: ("owner", "产权方（出租设施）", "infrastructure"), 1: ("operator", "运营设施并对外提供托管/云服务", "provider"),
        2: ("tenant", "在该设施租用空间/机柜（托管、云、电信 PoP）", "core_service")}
for r in rel:
    try: lv = int(r["level"])
    except Exception: continue
    cid = find_company(r["entity"])
    if not cid:
        cid = f"NAME:{norm(r['entity'])}"
        c = add_company(cid, name=r["entity"], source="设施运营主体关系表（名称未匹配到 PeeringDB/Wikidata）")
        isic, note = classify_text(r["entity"])
        if isic: set_sector(c, isic, "名称关键词：" + note, "低")
        elif lv <= 1: set_sector(c, "J63", "数据中心运营商（数据处理、托管 ISIC 6311）", "中")
        if norm(r["entity"]): name_index[norm(r["entity"])].add(cid)
    rt, sv, crit = ROLE.get(lv, ROLE[2])
    dep(cid, r["dc_id"], rt, sv + f"；角色={r['role']}", via=r.get("parent_entity", ""), crit=crit,
        ev=f"关系路径 {r['relation_path']}；{r['basis']}", src="output/facility_operator_relations.csv", conf=r["confidence"])

# D5 云厂商官方专线接入点（AWS Direct Connect / Azure ExpressRoute / Google Cloud Interconnect）→ 云厂商在该设施（直接）
# D6 Epoch AI 前沿 AI 园区的 Users / Owner → 设施（直接）
import cloud_onramps as CO
asn_org = {n["asn"]: n["org_id"] for n in P_net}
CLOUD_CID = {pv: pdb_org_cid.get(asn_org.get(a)) for pv, a in (("Amazon", 16509), ("Microsoft", 8075), ("Google", 15169), ("Oracle", 31898))}
onr = CO.match_onramps(ROOT, fac, pdb2dc, pfac)
CO.write(os.path.join(OUT, "cloud_onramp_facility.csv"), onr, CO.ONRAMP_COLS)
for r in onr:
    cid = CLOUD_CID.get(r["provider"])
    if not cid or not r["dc_id"]: continue
    camp = r["relation"] == "onramp_campus"
    dep(cid, r["dc_id"], "cloud_onramp_campus" if camp else "cloud_onramp_official",
        f"{r['service']} 专线接入点" + ("（同园区可接入的楼）" if camp else ""), node=f"ONRAMP:{r['provider']}:{r['location_name']}",
        weight=float(r["weight"] or 1), crit="core_service",
        ev=f"{r['service']} 官方清单列出 “{r['location_name']}”（{r['metro']}，关联区域 {r['cloud_region'] or '未注明'}）；匹配方式：{r['match_method']}",
        src=f"{r['source_url']}（{r['observed_date']}）", conf=r["confidence"], obs=CO.ASOF)
ai = CO.match_epoch(ROOT, fac)
CO.write(os.path.join(OUT, "ai_campus_facility.csv"), ai, CO.EPOCH_COLS)
AI_ALIAS = {"amazon": 16509, "microsoft": 8075, "google": 15169, "google deepmind": 15169, "meta": 32934, "oracle": 31898}
def ai_company(name, role):
    a = AI_ALIAS.get(name.lower())
    if a and pdb_org_cid.get(asn_org.get(a)): return pdb_org_cid[asn_org[a]]
    cid = find_company(name)
    if cid: return cid
    cid = f"NAME:{norm(name)}"
    c = add_company(cid, name=name, source="Epoch AI Frontier Data Centers（名称未匹配到 PeeringDB/Wikidata）")
    if role == "user": set_sector(c, "J62", "Epoch AI 列为前沿 AI 园区的使用者（AI 模型开发）", "中")
    else:
        isic, note = classify_text(name)
        set_sector(c, isic or "J63", ("名称关键词：" + note) if isic else "Epoch AI 列为 AI 园区所有者（数据处理/托管）", "低")
    name_index[norm(name)].add(cid)
    return cid
for r in ai:
    if not r["dc_id"]: continue
    for role, col in (("user", "users"), ("owner", "owner")):
        for nm, tag in CO.parse_tags(r[col]):
            if nm.lower() == "google deepmind": nm = "Google DeepMind"
            cid = ai_company(nm, role)
            ec = CO.EPOCH_CONF.get(tag, "中"); mc = r["match_confidence"]
            conf = "低" if "低" in (ec, mc) else ("中" if "中" in (ec, mc) else "高")
            dep(cid, r["dc_id"], "ai_campus_user" if role == "user" else "ai_campus_owner",
                "使用该 AI 园区的算力（训练/推理）" if role == "user" else "AI 园区所有者/承建方", node=f"AICAMPUS:{r['campus']}",
                weight=float(r["weight"] or 1), crit="core_service" if role == "user" else "provider",
                ev=f"Epoch AI 园区 “{r['campus']}” 的 {col} 含 “{nm}”（Epoch 标注 #{tag or '无'}）；与设施表匹配：{r['match_basis']}",
                src=f"Epoch AI Frontier Data Centers, CC BY 4.0（{r['observed_date']}）", conf=conf, obs=CO.ASOF)

# ------------------------------------------------------------------ 云区域 → 设施
CLOUD_ALIASES = {"Amazon": {"amazon", "aws", "amazon web services"}, "Microsoft": {"microsoft", "azure", "microsoft azure"},
                 "Google": {"google", "google cloud"}, "Oracle": {"oracle", "oracle cloud"}}
ent_at = defaultdict(set)
for r in rel: ent_at[r["dc_id"]].add(r["entity"].lower())
prov_fac = defaultdict(list)
for r in fac:
    ops = {r["operator"].lower()} | ent_at.get(r["dc_id"], set())
    for pv, al in CLOUD_ALIASES.items():
        if any(o in al or o.startswith(pv.lower()) for o in ops) and r["lat"]:
            prov_fac[pv].append(r)
crf_rows, region_dcs = [], {}
for (pv, code), (city, cc, la, lo) in sorted(CLOUD_REGIONS.items()):
    iso = a3(cc)
    cands = [(hav(la, lo, float(r["lat"]), float(r["lon"])), r) for r in prov_fac.get(pv, []) if r["country_iso3"] == iso]
    near = [(d, r) for d, r in cands if d <= 150]
    if near: chosen, basis, conf = near, f"{pv} 自有/租用设施，距区域城市 {city} ≤150 km", "中"
    elif cands: chosen, basis, conf = cands, f"{pv} 在 {iso} 的设施（无 150 km 内设施，取全国）", "低"
    else: chosen, basis, conf = [], "", ""
    node = f"CLOUD:{pv}:{code}"
    region_dcs[node] = [r["dc_id"] for _, r in chosen]
    for d, r in chosen:
        crf_rows.append(dict(node_id=node, provider=pv, region_code=code, region_city=city, country_iso3=iso, dc_id=r["dc_id"],
                             facility_name=r["name"], distance_km=round(d), weight=round(1 / len(chosen), 4), basis=basis, confidence=conf))
    if not chosen:
        crf_rows.append(dict(node_id=node, provider=pv, region_code=code, region_city=city, country_iso3=iso, dc_id="",
                             facility_name="", distance_km="", weight="", basis=f"数据集中没有 {pv} 在 {iso} 的设施", confidence=""))
wr("cloud_region_facility.csv", crf_rows, ["node_id", "provider", "region_code", "region_city", "country_iso3", "dc_id", "facility_name",
                                           "distance_km", "weight", "basis", "confidence"])

# 云 IP 段（带区域）
nets_v4 = []   # (start, end, provider, region)
def addnet(cidr, pv, region):
    try: n = ipaddress.ip_network(cidr, strict=False)
    except Exception: return
    if n.version == 4: nets_v4.append((int(n.network_address), int(n.broadcast_address), pv, region))
cl = os.path.join(RAW, "cloud")
aws = json.load(open(os.path.join(cl, "aws_ip_ranges.json")))
for p in aws["prefixes"]:
    pv = "Amazon CloudFront" if p["service"] == "CLOUDFRONT" else "Amazon"
    if p["service"] in ("AMAZON",) and any(q["ip_prefix"] == p["ip_prefix"] and q["service"] != "AMAZON" for q in []): pass
    addnet(p["ip_prefix"], pv, p["region"] if p["region"] != "GLOBAL" else "")
for p in json.load(open(os.path.join(cl, "google_cloud.json")))["prefixes"]:
    addnet(p.get("ipv4Prefix", ""), "Google", p.get("scope", ""))
for v in json.load(open(os.path.join(cl, "azure_service_tags.json")))["values"]:
    pr = v["properties"]; reg = pr.get("region") or ""
    if v["name"].startswith("AzureCloud.") and reg:
        for a in pr["addressPrefixes"]: addnet(a, "Microsoft", reg)
    elif v["name"] == "AzureFrontDoor.Frontend":
        for a in pr["addressPrefixes"]: addnet(a, "Azure Front Door", "")
for reg in json.load(open(os.path.join(cl, "oracle_public_ip_ranges.json")))["regions"]:
    for c in reg["cidrs"]: addnet(c["cidr"], "Oracle", reg["region"])
for l in open(os.path.join(cl, "cloudflare_ips_v4.txt")):
    if l.strip(): addnet(l.strip(), "Cloudflare", "")
nets_v4.sort(key=lambda t: (t[0], -t[1]))
def cloud_of(ip):
    """返回最具体（最长前缀）的匹配。"""
    try: v = int(ipaddress.ip_address(ip))
    except Exception: return None
    best = None
    i = bisect.bisect_right(nets_v4, (v, float("inf"))) - 1
    for j in range(i, max(i - 400, -1), -1):
        s, e, pv, rg = nets_v4[j]
        if s <= v <= e and (best is None or e - s < best[1] - best[0]): best = (s, e, pv, rg)
    return best
# ip2asn
ip_s, ip_e, ip_a = [], [], []
for l in gzip.open(os.path.join(RAW, "ip2asn", "ip2asn-v4.tsv.gz"), "rt", encoding="utf-8", errors="replace"):
    p = l.rstrip("\n").split("\t")
    if len(p) < 3 or p[2] == "0": continue
    ip_s.append(int(ipaddress.ip_address(p[0]))); ip_e.append(int(ipaddress.ip_address(p[1]))); ip_a.append(int(p[2]))
def asn_of(ip):
    try: v = int(ipaddress.ip_address(ip))
    except Exception: return None
    i = bisect.bisect_right(ip_s, v) - 1
    return ip_a[i] if i >= 0 and ip_e[i] >= v else None
asn_net = {n["asn"]: n for n in P_net}
CDN_ASN = {13335: "Cloudflare", 20940: "Akamai", 16625: "Akamai", 54113: "Fastly", 16509: "Amazon", 14618: "Amazon",
           8075: "Microsoft", 15169: "Google", 396982: "Google", 31898: "Oracle", 19551: "Imperva", 60068: "CDN77", 209242: "Cloudflare"}
CDN_CNAME = [("akamai", "Akamai"), ("edgekey", "Akamai"), ("edgesuite", "Akamai"), ("cloudfront.net", "Amazon CloudFront"),
             ("fastly", "Fastly"), ("cloudflare", "Cloudflare"), ("azurefd", "Azure Front Door"), ("azureedge", "Azure Front Door"),
             ("trafficmanager", "Microsoft"), ("cloudapp.azure", "Microsoft"), ("azurewebsites", "Microsoft"), ("elb.amazonaws", "Amazon"),
             ("googlehosted", "Google"), ("ghs.google", "Google"), ("incapdns", "Imperva"), ("cdn77", "CDN77"), ("myshopify", "Shopify"),
             ("wpengine", "WP Engine"), ("squarespace", "Squarespace"), ("wixdns", "Wix"), ("hubspot", "HubSpot")]
MX_SAAS = [("mail.protection.outlook.com", "Microsoft", "Microsoft 365 邮件"), ("google.com", "Google", "Google Workspace 邮件"),
           ("googlemail.com", "Google", "Google Workspace 邮件"), ("pphosted.com", "Proofpoint", "邮件安全网关"),
           ("mimecast", "Mimecast", "邮件安全网关"), ("messagelabs", "Broadcom", "邮件安全网关"), ("barracudanetworks", "Barracuda", "邮件安全网关"),
           ("iphmx.com", "Cisco", "邮件安全网关"), ("amazonaws.com", "Amazon", "Amazon SES/WorkMail"), ("zoho", "Zoho", "Zoho 邮件"),
           ("qq.com", "Tencent", "腾讯企业邮"), ("aliyun", "Alibaba Cloud", "阿里云邮"), ("yandex", "Yandex", "Yandex 邮件")]
# 区域代码别名（Google scope 用小写 region；Azure 用 region 名）
REG_NODE = {}
for (pv, code) in CLOUD_REGIONS: REG_NODE[(pv, code.lower())] = f"CLOUD:{pv}:{code}"
pv_country_dcs = defaultdict(list)
for pv, lst in prov_fac.items():
    for r in lst: pv_country_dcs[(pv, r["country_iso3"])].append(r["dc_id"])
# PeeringDB 组织 → 设施表中由它运营的设施（运营商名称标准化后一致）
op_index = defaultdict(list)
for r in fac:
    if r["operator"]: op_index[norm(r["operator"])].append(r["dc_id"])
own_fac = {}
for oid, o in org.items():
    k = norm(o.get("name"))
    if len(k) >= 4 and op_index.get(k): own_fac[oid] = op_index[k]
    elif k.split() and len(k.split()[0]) >= 5 and op_index.get(k.split()[0]): own_fac[oid] = op_index[k.split()[0]]
net_fac_by_asn = defaultdict(list)
for x in P_nf:
    n = net.get(x["net_id"]); dc = pdb2dc.get(str(x["fac_id"]))
    if n and dc: net_fac_by_asn[n["asn"]].append(dc)

# ------------------------------------------------------------------ 企业 → 地区 依赖（精确不到楼时记到城市/云区域/州/国家）
REGION_COLS = ["company_id", "company_name", "icio_sector", "region_level", "region_id", "region_name", "country_iso3", "lat", "lon",
               "provider", "n_facilities_in_region", "dc_ids_sample", "evidence_layer", "evidence", "evidence_source", "confidence"]
region_rows, region_seen = [], {}
LEVEL_RANK = {"楼": 0, "城市": 1, "云区域": 2, "州/省": 3, "国家": 4}
def reg(cid, level, rid, name, iso, lat, lon, prov, dcs, layer, ev, src, conf):
    key = (cid, rid, prov)
    if key in region_seen: return
    dcs = sorted(set(d for d in dcs if d))
    row = dict(company_id=cid, region_level=level, region_id=rid, region_name=name, country_iso3=iso,
               lat=round(lat, 4) if lat not in (None, "") else "", lon=round(lon, 4) if lon not in (None, "") else "", provider=prov,
               n_facilities_in_region=len(dcs), dc_ids_sample=";".join(dcs[:10]), evidence_layer=layer, evidence=ev, evidence_source=src, confidence=conf)
    region_seen[key] = row; region_rows.append(row)
def reg_cloud(cid, pv, rg, ev, src, layer="实测", conf="中"):
    if not rg or rg.lower() == "global": return    # 全球任播/无区域的段不算地区
    node = REG_NODE.get((pv, rg.lower()), f"CLOUD:{pv}:{rg}")
    info = next((v for (p_, c_), v in CLOUD_REGIONS.items() if p_ == pv and c_.lower() == rg.lower()), None)
    city, cc, la, lo = info if info else ("", "", None, None)
    reg(cid, "云区域", node, f"{pv} {rg}" + (f"（{city}）" if city else ""), a3(cc) if cc else "", la, lo, pv, region_dcs.get(node, []), layer,
        ev + f"；IP 在 {pv} 官方公布的 {rg} 区域 IP 段内（区域级实测，具体机房不公开）", src, conf)
def reg_country(cid, iso, prov, dcs, ev, src, conf="低"):
    """托管商/SaaS 在本国的设施若都在同一都市圈（距质心 ≤50 km），记到该城市（推算，中）；否则记到国家（推算，低）。"""
    if not iso: return
    pts = [(float(F[d]["lat"]), float(F[d]["lon"]), F[d]["city"]) for d in set(dcs) if d in F and F[d]["lat"]]
    if pts and len(pts) == len(set(dcs)):
        la = sum(p[0] for p in pts) / len(pts); lo = sum(p[1] for p in pts) / len(pts)
        if all(hav(la, lo, p[0], p[1]) <= 50 for p in pts):
            near_reg = min(((hav(la, lo, v[2], v[3]), v[0]) for v in CLOUD_REGIONS.values()), default=(999, ""))
            city = Counter(p[2] for p in pts if p[2]).most_common(1)
            # 用最近云区域城市命名（主表 city 字段有截断，如 “Paulo”），100 km 内没有则用主表最常见城市名
            city = re.sub(r"\s*\(.*\)", "", near_reg[1]) if near_reg[0] <= 100 else (city[0][0] if city else f"{la:.2f},{lo:.2f}")
            reg(cid, "城市", f"METRO:{iso}:{city}", f"{city}（{iso}，都市圈）", iso, la, lo, prov, dcs, "推算",
                ev + f"；该服务商在本国的 {len(pts)} 个设施都在 {city} 周边 50 km 内", src, "中")
            return
    reg(cid, "国家", f"COUNTRY:{iso}:{prov}", iso, iso, None, None, prov, dcs, "推算", ev, src, conf)

# D4 企业域名 DNS → 云区域 / 托管商 / CDN / SaaS（间接）
dns_p = os.path.join(RAW, "dns", "company_dns.jsonl.gz")
dns_stats = Counter()
dom2cid = {}
for q, e in WD.items():
    for d in e["domains"]: dom2cid.setdefault(d, e["cid"])
def spread(cid, dcs, rtype, sv, via, node, crit, ev, src, conf, cap=30):
    dcs = sorted(set(dcs))[:cap]
    if not dcs:
        dep(cid, "", rtype, sv, via, node, 1.0, crit, ev + "（未能定位到具体设施）", src, conf); return
    for dc in dcs: dep(cid, dc, rtype, sv, via, node, 1 / len(dcs), crit, ev, src, conf)
if os.path.exists(dns_p):
    for line in gzip.open(dns_p, "rt", encoding="utf-8"):
        r = json.loads(line); d = r["domain"]; cid = dom2cid.get(d)
        if not cid: continue
        dns_stats["domains"] += 1
        c = companies[cid]; home = (c.get("country_iso3") or "").split(";")[0]
        for key in ("www", "apex"):
            h = r.get(key) or {}
            ips = h.get("ips") or []
            if not ips: continue
            dns_stats[key + "_resolved"] += 1
            names = " ".join([h.get("canonical", "")] + h.get("aliases", [])).lower()
            cdn = next((v for k, v in CDN_CNAME if k in names), None)
            hit = cloud_of(ips[0]); asn = asn_of(ips[0])
            ev0 = f"{'www.' if key == 'www' else ''}{d} → {h.get('canonical','')} {ips[0]}"
            if hit and hit[2] in ("Amazon", "Google", "Microsoft", "Oracle") and hit[3]:
                pv, rg = hit[2], hit[3]; node = REG_NODE.get((pv, rg.lower()), f"CLOUD:{pv}:{rg}")
                dns_stats["cloud_region"] += 1
                spread(cid, region_dcs.get(node, []), "cloud_customer", "网站/应用托管在公有云区域", pv, node, "core_service",
                       ev0 + f"，IP 属于 {pv} 公布的 {rg} 区域 IP 段", f"DNS A（{ASOF}）+ {pv} 官方 IP 段", "低")
                reg_cloud(cid, pv, rg, "官网 " + ev0, f"DNS A（{ASOF}）+ {pv} 官方 IP 段")
            elif cdn or (hit and hit[2] in ("Cloudflare", "Amazon CloudFront", "Azure Front Door")) or (asn in CDN_ASN and not hit):
                prov = cdn or (hit[2] if hit else CDN_ASN[asn]); dns_stats["cdn"] += 1
                local = [dc for dc in net_fac_by_asn.get(asn, []) if F[dc]["country_iso3"] == home] if asn else []
                spread(cid, local, "cdn_customer", "网站经 CDN/边缘网络分发（源站位置未知）", prov, f"CDN:{prov}", "edge",
                       ev0 + f"，CNAME/IP 指向 {prov}" + (f"；取 AS{asn} 在 {home} 的 PeeringDB 设施" if local else ""),
                       f"DNS（{ASOF}）+ CNAME 规则/IP 段 + PeeringDB netfac", "低", cap=15)
            elif asn and asn in asn_net:
                n = asn_net[asn]; dns_stats["hosting_asn"] += 1
                own = own_fac.get(n["org_id"], [])   # 该托管商自己运营的设施（机房），优先于其网络 PoP
                all_dc = own or net_fac_by_asn.get(asn, [])
                local = [dc for dc in all_dc if F[dc]["country_iso3"] == home]
                reg_country(cid, home if local else "", org.get(n["org_id"], {}).get("name", n["name"]), local,
                            "官网 " + ev0 + f"，IP 属于 AS{asn} {n['name']}，该网络在 {home} 有设施（城市未测）", f"DNS A（{ASOF}）+ iptoasn + PeeringDB netfac")
                spread(cid, local or all_dc, "hosting_customer", "网站/应用由托管商或自有网络承载", org.get(n["org_id"], {}).get("name", n["name"]),
                       f"ASN:{asn}", "core_service", ev0 + f"，IP 属于 AS{asn} {n['name']}（iptoasn）；设施=" +
                       ("（自有机房）" if own else "（网络在场设施）") + ("，限本国" if local else "，全部"), f"DNS A（{ASOF}）+ iptoasn + PeeringDB netfac", "低", cap=15)
            elif asn:
                dns_stats["asn_not_in_pdb"] += 1
            break   # www 解析成功就不再看根域
        for mx in (r.get("mx") or [])[:1]:
            hit = next(((pv, sv) for k, pv, sv in MX_SAAS if k in mx), None)
            if not hit: continue
            pv, sv = hit; dns_stats["mx_saas"] += 1
            dcs = pv_country_dcs.get((pv, home), []) if pv in CLOUD_ALIASES else []
            if dcs: reg_country(cid, home, pv, dcs, f"MX {mx}（{sv}），{pv} 在 {home} 有设施，按数据驻留推定在本国", f"DNS MX（{ASOF}）")
            spread(cid, dcs, "saas_customer", sv, pv, f"SAAS:{pv}", "core_saas", f"MX {mx}" + (f"；取 {pv} 在 {home} 的设施（数据驻留推定）" if dcs else ""),
                   f"DNS MX（{ASOF}）", "低", cap=15)
print("dns stats", dict(dns_stats))

# D7–D9 第一层补充（子域名 DNS + RIPE IPmap、SEC 10-K、公开披露），见 layer1_measured.py
def wd_dom_cid(d):
    q = wd_by_dom.get(reg_domain(d or ""))
    return WD[q[0]].get("cid") if q else None
import layer1_measured
layer1_stats = layer1_measured.apply(globals())

# ------------------------------------------------------------------ 输出
for c in companies.values():
    c.setdefault("isic_rev4", ""); c.setdefault("icio_sector", ""); c.setdefault("sector_label", "未识别"); c.setdefault("sector_confidence", "")
for d in deps:
    c = companies[d["company_id"]]; d.update(isic_rev4=c["isic_rev4"], icio_sector=c["icio_sector"], sector_confidence=c["sector_confidence"])
used = {d["company_id"] for d in deps}
CC = ["company_id", "name", "country_iso3", "domain", "asns", "n_asn", "pdb_info_type", "wikidata_qid", "wikidata_match",
      "isic_rev4", "icio_sector", "sector_label", "sector_basis", "sector_confidence", "source"]
wr("company.csv", [c for c in companies.values() if c["company_id"] in used or c["company_id"].startswith("WD:")], CC)
wr("network_entity.csv", [dict(asn=n["asn"], net_id=n["id"], net_name=n["name"], info_type=itype(n), info_scope=n.get("info_scope", ""),
                               org_id=n["org_id"], org_name=org.get(n["org_id"], {}).get("name", ""), org_country=org.get(n["org_id"], {}).get("country", ""),
                               caida_org_name=caida_name(n["asn"]), company_id=pdb_org_cid[n["org_id"]],
                               icio_sector=companies[pdb_org_cid[n["org_id"]]]["icio_sector"], n_facilities=len(nets_at and [1 for x in []]) or len(set(net_fac_by_asn.get(n["asn"], []))))
                          for n in P_net],
   ["asn", "net_id", "net_name", "info_type", "info_scope", "org_id", "org_name", "org_country", "caida_org_name", "company_id", "icio_sector", "n_facilities"])
deps.sort(key=lambda d: (d["dc_id"] or "~", d["relation_type"], d["company_id"]))
wr("dc_dependency.csv", deps, DEP_COLS)

# 企业 → 地区：楼级（实测/半实测且只指向 1–3 栋楼的边）汇总进来，再写出
for d in deps:
    if not d["dc_id"] or d["relation_type"] in ("operator", "owner", "ai_campus_owner"): continue
    if d["evidence_layer"] == "实测" or (d["evidence_layer"] == "半实测" and float(d["weight"] or 0) >= 0.34):
        f = F[d["dc_id"]]
        reg(d["company_id"], "楼", d["dc_id"], f"{f['name']}（{f['city']}）", f["country_iso3"], float(f["lat"]) if f["lat"] else None,
            float(f["lon"]) if f["lon"] else None, d["via_company"], [d["dc_id"]], d["evidence_layer"], d["evidence"], d["evidence_source"], d["confidence"])
for r in region_rows:
    c = companies.get(r["company_id"], {}); r["company_name"] = c.get("name", ""); r["icio_sector"] = c.get("icio_sector", "")
region_rows.sort(key=lambda r: (r["company_id"], LEVEL_RANK.get(r["region_level"], 9), r["region_id"]))
wr("company_region_dependency.csv", region_rows, REGION_COLS)
best = {}
for r in region_rows:
    k = r["company_id"]; best[k] = min(best.get(k, 9), LEVEL_RANK[r["region_level"]])
NONTEL = lambda cid: companies.get(cid, {}).get("icio_sector", "") not in ("J61", "J62_63", "")
region_stats = {"企业-地区行数": len(region_rows), "按粒度行数": dict(Counter(r["region_level"] for r in region_rows)),
                "按证据分层行数": dict(Counter(r["evidence_layer"] for r in region_rows)),
                "企业数（按最细粒度）": {lv: sum(1 for v in best.values() if v == rk) for lv, rk in LEVEL_RANK.items()},
                "非电信/IT 企业数（按最细粒度）": {lv: sum(1 for c, v in best.items() if v == rk and NONTEL(c)) for lv, rk in LEVEL_RANK.items()}}
print("region", json.dumps(region_stats, ensure_ascii=False))

# 每设施汇总 & 行业暴露
DIRECT = {"network_presence", "network_presence_dcwmap", "cloud_onramp_dcwmap", "cdn_node_dcwmap", "tenant", "operator", "owner",
          "cloud_onramp_official", "cloud_onramp_campus", "ai_campus_user", "ai_campus_owner", "disclosed_tenant"}
PROVIDER = ("operator", "owner", "ai_campus_owner")
INDIRECT = {"cloud_customer", "hosting_customer", "cdn_customer", "saas_customer", "cloud_customer_subdomain", "hosting_customer_located",
            "hosting_customer_subdomain", "located_city_candidate", "cloud_customer_disclosed", "colo_customer_disclosed"}
by_dc = defaultdict(list)
for d in deps:
    if d["dc_id"]: by_dc[d["dc_id"]].append(d)
summ, expo = [], []
for r in fac:
    L = by_dc.get(r["dc_id"], [])
    dc_comp = {d["company_id"] for d in L if d["relation_type"] in DIRECT and d["relation_type"] not in PROVIDER}
    ic_comp = {d["company_id"] for d in L if d["relation_type"] in INDIRECT}
    sec = Counter(); secw = Counter()
    for d in L:
        if d["relation_type"] in PROVIDER: continue
        sec[(d["icio_sector"] or "未识别", d["relation_type"] in INDIRECT)] += 1
        secw[d["icio_sector"] or "未识别"] += float(d["weight"] or 0)
    known = {companies[c]["icio_sector"] for c in dc_comp | ic_comp if companies[c]["icio_sector"]}
    summ.append(dict(dc_id=r["dc_id"], facility_name=r["name"], operator=r["operator"], country_iso3=r["country_iso3"], city=r["city"],
                     n_companies_direct=len(dc_comp), n_companies_indirect=len(ic_comp), n_icio_sectors=len(known),
                     n_non_telecom_it_companies=len({c for c in dc_comp | ic_comp if companies[c]["icio_sector"] not in ("J61", "J62_63", "")}),
                     top_sectors="; ".join(f"{k}:{v:.1f}" for k, v in secw.most_common(5)),
                     has_direct=int(bool(dc_comp)), has_indirect=int(bool(ic_comp)),
                     relation_types=";".join(sorted({d["relation_type"] for d in L})),
                     n_companies_measured=len({d["company_id"] for d in L if d["relation_type"] not in PROVIDER and d["evidence_layer"] == "实测"}),
                     n_companies_semi_measured=len({d["company_id"] for d in L if d["relation_type"] not in PROVIDER and d["evidence_layer"] == "半实测"}),
                     n_companies_inferred=len({d["company_id"] for d in L if d["relation_type"] not in PROVIDER and d["evidence_layer"] == "推算"})))
    for (s, ind), v in sorted(sec.items()):
        expo.append(dict(dc_id=r["dc_id"], icio_sector=s, sector_label=ICIO_LABEL.get(s, "未识别"), dependency="间接" if ind else "直接",
                         n_edges=v, weighted=round(sum(float(d["weight"] or 0) for d in L if (d["icio_sector"] or "未识别") == s and
                                                       (d["relation_type"] in INDIRECT) == ind and d["relation_type"] not in PROVIDER), 3)))
wr("facility_service_summary.csv", summ, list(summ[0].keys()))
wr("facility_sector_exposure.csv", expo, ["dc_id", "icio_sector", "sector_label", "dependency", "n_edges", "weighted"])

# 覆盖率报告
N = len(fac)
def pct(k): return f"{k}（{k / N:.1%}）"
rep = {
 "设施总数": N,
 "有任意企业依赖（不含仅运营商/房东）": pct(sum(1 for s in summ if s["has_direct"] or s["has_indirect"])),
 "有直接依赖（PeeringDB/DCWMap 在场或租户）": pct(sum(s["has_direct"] for s in summ)),
 "有间接依赖（云/托管/CDN/SaaS 推定）": pct(sum(s["has_indirect"] for s in summ)),
 "有至少一个非电信/IT 行业的企业": pct(sum(1 for s in summ if s["n_non_telecom_it_companies"])),
 "仅有运营商/房东关系": pct(sum(1 for s in summ if not (s["has_direct"] or s["has_indirect"]) and s["relation_types"])),
 "依赖边总数": len(deps), "按关系类型": dict(Counter(d["relation_type"] for d in deps)),
 "按置信度": dict(Counter(d["confidence"] for d in deps)),
 "按证据分层（边数）": dict(Counter(d["evidence_layer"] for d in deps)),
 "有实测或半实测企业依赖的设施": pct(sum(1 for s in summ if s["n_companies_measured"] or s["n_companies_semi_measured"])),
 "第一层补充（2026-12-09）": layer1_stats,
 "企业→地区依赖（2026-12-09）": region_stats,
 "涉及企业数": len(used),
 "企业行业已识别": f"{sum(1 for c in used if companies[c]['icio_sector'])}/{len(used)}",
 "企业行业置信度": dict(Counter(companies[c]["sector_confidence"] or "未识别" for c in used)),
 "按 ICIO 部门的企业数": dict(Counter(companies[c]["icio_sector"] or "未识别" for c in used).most_common()),
 "PeeringDB 设施数 / 能对应到设施表": f"{len(pfac)} / {sum(str(i) in pdb2dc for i in pfac)}",
 "PeeringDB netfac 未对应到设施表的设施数": len(miss_fac),
 "Wikidata 企业数": len(WD), "DNS 统计": dict(dns_stats),
 "DCWMap 未匹配名称数": len(dcw_unmatched),
 "云官方专线接入点（2026-12-08）": {
   "清单站点数": dict(Counter(r["provider"] for r in {(r["provider"], r["location_name"], r["location_code"], r["metro"]): r for r in onr}.values())),
   "已匹配站点数": dict(Counter(k[0] for k in {(r["provider"], r["location_name"], r["location_code"], r["metro"]) for r in onr if r["dc_id"] and r["relation"] == "onramp"})),
   "涉及设施数": len({r["dc_id"] for r in onr if r["dc_id"]}),
   "按匹配置信度的设施数": {k: len({r["dc_id"] for r in onr if r["dc_id"] and r["confidence"] == k}) for k in ("高", "中", "低")},
   "新增有云接入关系的设施（此前没有 cloud_onramp_dcwmap）": len({r["dc_id"] for r in onr if r["dc_id"]} - {d["dc_id"] for d in deps if d["relation_type"] == "cloud_onramp_dcwmap"}),
   "Oracle FastConnect": "官网只公开“合作伙伴→区域”，不公开楼级清单，未纳入"},
 "Epoch AI 园区（2026-12-08）": {
   "园区数": len({r["campus"] for r in ai}), "匹配到设施表": len({r["campus"] for r in ai if r["dc_id"]}),
   "涉及设施数": len({r["dc_id"] for r in ai if r["dc_id"]}),
   "未匹配园区": sorted({r["campus"] for r in ai if not r["dc_id"]})},
 "按国家（有企业依赖的设施数前 20）": dict(Counter(s["country_iso3"] for s in summ if s["has_direct"] or s["has_indirect"]).most_common(20)),
}
json.dump(rep, open(os.path.join(OUT, "service_coverage_report.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(rep, ensure_ascii=False, indent=1))
