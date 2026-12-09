"""第一层（实测为主）补充依赖边：由 service_relations.py 在 D6 之后调用 apply(globals())。

D7 重点企业子域名 DNS（api/app/pay/login/ebanking …）+ RIPE IPmap 城市级定位 → 托管商/云区域 → 设施
D8 SEC EDGAR 10-K 全文检索：申报公司提到的云厂商/托管商 → 设施（位置推算）
D9 人工整理的公开披露（交易所撮合机房等）→ 设施
原始数据：raw/service_2026-12-09/（fetch_layer1_layer2.py 在用户电脑下载）、raw/disclosures_2026-12-09/public_disclosures.csv
所有新增边带 evidence_layer：实测 / 半实测 / 推算（定义见 README「依赖证据分层」）。
"""
import csv, gzip, json, os, re
from collections import Counter, defaultdict

ASOF2 = "2026-12-09"

def _ipmap_point(v):
    """IPmap 返回值 → (lat, lon, city, cc, score)；兼容几种格式。"""
    if not v: return None
    if isinstance(v, list): v = v[0] if v else None
    if not isinstance(v, dict): return None
    if "locations" in v and v["locations"]: v = v["locations"][0]
    lat = v.get("latitude", v.get("lat")); lon = v.get("longitude", v.get("lon"))
    if lat is None or lon is None: return None
    city = v.get("cityName") or v.get("city") or ""
    if not city or v.get("type", "city") != "city": return None            # 只用城市级结果
    eng = sorted(k for k, c in (v.get("contributions") or {}).items() if (c or {}).get("score", 0) > 0 and k != "worlds")
    strong = bool({"latency", "crowdsourced", "ixp", "simple-anycast"} & set(eng))   # 实测时延/人工众包
    if not strong: return None   # 只有反向 DNS 命名匹配的结果不用：会把 mobile./eu./central. 这类主机名误认成城市 Mobile、Central 等
    return float(lat), float(lon), city, v.get("countryCodeAlpha2") or v.get("countryCode") or "", "+".join(eng) or "?", strong

# SIC 两位大类 → ISIC Rev.4 代码（粗略，用于 EDGAR 申报公司行业）
SIC2ISIC = [((1, 9), "A01"), ((10, 14), "B07"), ((13, 13), "B06"), ((15, 17), "F41"), ((20, 21), "C10"), ((22, 23), "C13"),
            ((24, 25), "C16"), ((26, 27), "C17"), ((28, 28), "C20"), ((29, 29), "C19"), ((30, 32), "C22"), ((33, 34), "C24"),
            ((35, 35), "C28"), ((36, 36), "C26"), ((37, 37), "C29"), ((38, 39), "C26"), ((40, 40), "H49"), ((41, 42), "H49"),
            ((44, 44), "H50"), ((45, 45), "H51"), ((46, 47), "H52"), ((48, 48), "J61"), ((49, 49), "D35"), ((50, 51), "G46"),
            ((52, 59), "G47"), ((60, 62), "K64"), ((63, 64), "K65"), ((65, 65), "L68"), ((67, 67), "K64"), ((70, 70), "I55"),
            ((72, 72), "S96"), ((73, 73), "N82"), ((75, 76), "S95"), ((78, 79), "R90"), ((80, 80), "Q86"), ((81, 81), "M69"),
            ((82, 82), "P85"), ((83, 83), "Q88"), ((87, 87), "M71"), ((91, 97), "O84")]
def sic_isic(sic):
    try: s = int(str(sic)[:4])
    except Exception: return ""
    if s in (2834, 2835, 2836): return "C21"
    if 7370 <= s <= 7379: return "J62"
    if s == 6798: return "L68"
    s2 = s // 100
    hit = ""
    for (a, b), i in SIC2ISIC:
        if a <= s2 <= b: hit = i
    return hit

EDGAR_PROV = {"AWS": ("cloud", "Amazon"), "Azure": ("cloud", "Microsoft"), "GoogleCloud": ("cloud", "Google"),
              "OracleCloud": ("cloud", "Oracle"), "Equinix": ("colo", "Equinix"), "DigitalRealty": ("colo", "Digital Realty"),
              "CyrusOne": ("colo", "CyrusOne"), "QTS": ("colo", "QTS"), "Switch": ("colo", "Switch"), "Iron Mountain": ("colo", "Iron Mountain")}
US_STATE = {"AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado", "CT": "Connecticut",
            "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois",
            "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
            "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana",
            "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
            "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
            "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
            "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming"}


def apply(g):
    ROOT, F, fac, dep, companies = g["ROOT"], g["F"], g["fac"], g["dep"], g["companies"]
    hav, norm, find_company, add_company, set_sector = g["hav"], g["norm"], g["find_company"], g["add_company"], g["set_sector"]
    cloud_of, asn_of, asn_net, own_fac, net_fac_by_asn = g["cloud_of"], g["asn_of"], g["asn_net"], g["own_fac"], g["net_fac_by_asn"]
    region_dcs, REG_NODE, CDN_CNAME, org, name_index = g["region_dcs"], g["REG_NODE"], g["CDN_CNAME"], g["org"], g["name_index"]
    prov_fac = g["prov_fac"]; reg, reg_cloud, reg_country, a3 = g["reg"], g["reg_cloud"], g["reg_country"], g["a3"]
    R2 = os.path.join(ROOT, "raw", "service_2026-12-09")
    stats = {}

    def spread(cid, dcs, rtype, sv, via, node, crit, ev, src, conf, layer, cap=15):
        dcs = sorted(set(dcs))[:cap]
        for dc in dcs: dep(cid, dc, rtype, sv, via, node, 1 / len(dcs), crit, ev, src, conf, obs=ASOF2, layer=layer)
        return len(dcs)

    # ------------------------------------------------ D7 子域名 DNS + IPmap
    kd = os.path.join(R2, "key_domains.csv"); sd = os.path.join(R2, "dns", "subdomain_dns.jsonl.gz")
    if os.path.exists(kd) and os.path.exists(sd):
        dom_cid = {r["domain"]: r["company_id"] for r in csv.DictReader(open(kd, encoding="utf-8"))}
        loc = {}
        ip_p = os.path.join(R2, "ipmap", "ipmap_locate.jsonl.gz")
        if os.path.exists(ip_p):
            for l in gzip.open(ip_p, "rt", encoding="utf-8"):
                o = json.loads(l); pt = _ipmap_point(o.get("loc"))
                if pt: loc[o["ip"]] = pt
        fac_xy = [(float(r["lat"]), float(r["lon"]), r["dc_id"]) for r in fac if r["lat"]]
        st = Counter(); st["ipmap_city_located_ips"] = len(loc)
        for l in gzip.open(sd, "rt", encoding="utf-8"):
            o = json.loads(l); cid = dom_cid.get(o["domain"])
            if not cid or cid not in companies: continue
            st["domains"] += 1
            wc = set(o.get("wildcard") or [])
            if o["subs"]: st["domains_with_subs"] += 1
            home = (companies[cid].get("country_iso3") or "").split(";")[0]
            groups = defaultdict(list)    # (kind, key) -> [(label, host-info, ip, point)]
            for lab, h in sorted(o["subs"].items()):
                if wc and set(h["ips"]) <= wc: st["wildcard_skipped"] += 1; continue
                names = " ".join([h["canonical"]] + h["aliases"]).lower()
                ip = h["ips"][0]; pt = loc.get(ip)
                cdn = next((v for k, v in CDN_CNAME if k in names), None)
                hit = cloud_of(ip); asn = asn_of(ip)
                if cdn or (hit and hit[2] in ("Cloudflare", "Amazon CloudFront", "Azure Front Door")):
                    st["sub_cdn"] += 1; continue           # CDN 任播，源站位置未知（www 已在 D4 记录）
                if hit and hit[2] in ("Amazon", "Google", "Microsoft", "Oracle") and hit[3]:
                    groups[("cloud", REG_NODE.get((hit[2], hit[3].lower()), f"CLOUD:{hit[2]}:{hit[3]}"))].append((lab, h, ip, pt, hit[2]))
                elif asn and asn in asn_net:
                    groups[("asn", asn)].append((lab, h, ip, pt, None))
                elif pt:
                    groups[("city", f"{pt[2]}|{pt[3]}")].append((lab, h, ip, pt, asn))
                else:
                    st["sub_unplaced"] += 1
            for (kind, key), items in groups.items():
                labs = ",".join(sorted({i[0] for i in items}))
                ev0 = f"{labs} 子域名 .{o['domain']} → {items[0][2]}"
                pts = [i[3] for i in items if i[3]]
                # 地区粒度：IPmap 城市（半实测）；云区域（IP 段，区域级实测）
                if pts:
                    p = pts[0]
                    near_c = [dc for a, b, dc in fac_xy if abs(a - p[0]) < 0.5 and hav(p[0], p[1], a, b) <= 25]
                    prov_name = (items[0][4] if kind == "cloud" else (asn_net[key]["name"] if kind == "asn" else f"AS{items[0][4] or '?'}"))
                    reg(cid, "城市", f"CITY:{p[2]}|{p[3]}", f"{p[2]}（{p[3]}）", a3(p[3]) if p[3] else "", p[0], p[1], prov_name, near_c, "半实测",
                        ev0 + f"；RIPE IPmap 定位 {p[2]}（依据 {p[4]}）", f"DNS A（{ASOF2}）+ RIPE IPmap", "中")
                    st["region_city_rows"] += 1
                if kind == "cloud":
                    reg_cloud(cid, items[0][4], key.split(":")[-1], ev0, f"DNS A（{ASOF2}）+ {items[0][4]} 官方 IP 段")
                    st["region_cloud_rows"] += 1
                if kind == "cloud":
                    pv = items[0][4]; dcs = region_dcs.get(key, [])
                    if pts:
                        near = [dc for dc in dcs if F[dc]["lat"] and hav(pts[0][0], pts[0][1], float(F[dc]["lat"]), float(F[dc]["lon"])) <= 150]
                        dcs = near or dcs
                    n = spread(cid, dcs, "cloud_customer_subdomain", "应用/API 托管在公有云区域（子域名观测）", pv, key, "core_service",
                               ev0 + f"，IP 属于 {pv} 公布的 {key.split(':')[-1]} 区域 IP 段" + (f"；IPmap 定位 {pts[0][2]}" if pts else ""),
                               f"DNS A（{ASOF2}）+ {pv} 官方 IP 段" + (" + RIPE IPmap" if pts else ""), "低", "推算")
                    st["cloud_groups"] += 1; st["cloud_edges"] += n
                elif kind == "asn":
                    n_ = asn_net[key]
                    cand = own_fac.get(n_["org_id"]) or net_fac_by_asn.get(key, [])
                    oname = org.get(n_["org_id"], {}).get("name", n_["name"])
                    if pts:
                        p = pts[0]
                        near = [dc for dc in set(cand) if F[dc]["lat"] and hav(p[0], p[1], float(F[dc]["lat"]), float(F[dc]["lon"])) <= 50]
                        if near:
                            n = spread(cid, near, "hosting_customer_located", "应用/API 由托管商承载（子域名 + IPmap 城市级定位）", oname,
                                       f"ASN:{key}", "core_service",
                                       ev0 + f"，IP 属于 AS{key} {n_['name']}；RIPE IPmap 定位 {p[2]}（{p[3]}，依据 {p[4]}）；取该 AS 在 50 km 内的设施",
                                       f"DNS A（{ASOF2}）+ iptoasn + RIPE IPmap + PeeringDB netfac", "中" if len(near) <= 3 else "低", "半实测")
                            st["asn_located_strong" if p[5] else "asn_located_rdns"] += 1
                            st["asn_located_groups"] += 1; st["asn_located_edges"] += n; continue
                        st["asn_located_no_fac"] += 1
                    local = [dc for dc in cand if F[dc]["country_iso3"] == home]
                    if local and not pts:
                        reg_country(cid, home, oname, local, ev0 + f"，IP 属于 AS{key} {n_['name']}，该网络在 {home} 有设施（城市未测）",
                                    f"DNS A（{ASOF2}）+ iptoasn + PeeringDB netfac")
                    n = spread(cid, local or cand, "hosting_customer_subdomain", "应用/API 由托管商承载（子域名观测，位置未定）", oname,
                               f"ASN:{key}", "core_service", ev0 + f"，IP 属于 AS{key} {n_['name']}" + ("，限本国" if local else ""),
                               f"DNS A（{ASOF2}）+ iptoasn + PeeringDB netfac", "低", "推算")
                    st["asn_unlocated_groups"] += 1; st["asn_unlocated_edges"] += n
                else:   # ASN 不在 PeeringDB，但 IPmap 定位到城市：只记城市内候选设施（同城全部设施平分，低）
                    p = pts[0]
                    near = sorted((hav(p[0], p[1], a, b), dc) for a, b, dc in fac_xy if abs(a - p[0]) < 0.5 and hav(p[0], p[1], a, b) <= 25)
                    if near and len(near) <= 30:
                        n = spread(cid, [dc for _, dc in near], "located_city_candidate", "应用/API 服务器位于该城市（IPmap），具体机房未知",
                                   f"AS{items[0][4] or '?'}", f"CITY:{key}", "core_service",
                                   ev0 + f"；RIPE IPmap 定位 {p[2]}（{p[3]}，依据 {p[4]}）；网络不在 PeeringDB，取 25 km 内全部设施平分",
                                   f"DNS A（{ASOF2}）+ RIPE IPmap", "低", "推算", cap=30)
                        st["city_groups"] += 1; st["city_edges"] += n
                    else: st["city_too_many_or_none"] += 1
        stats["D7 子域名 DNS + IPmap"] = dict(st)

    # ------------------------------------------------ D8 SEC EDGAR 10-K
    ed = os.path.join(R2, "edgar")
    if os.path.isdir(ed):
        st = Counter(); seen_f = set()
        op_state = defaultdict(list)
        for r in fac:
            if r["country_iso3"] == "USA": op_state[(norm(r["operator"]).split(" ")[0] if r["operator"] else "", r["admin1"])].append(r["dc_id"])
        for key, (kind, prov) in EDGAR_PROV.items():
            p = os.path.join(ed, f"fts_{key}.jsonl")
            if not os.path.exists(p): continue
            for l in open(p, encoding="utf-8"):
                h = json.loads(l)
                nm_raw = (h.get("display_names") or [""])[0]
                nm = re.sub(r"\s*\(.*$", "", nm_raw).strip()
                cik = (h.get("ciks") or [""])[0]; sic = (h.get("sics") or [""])[0]
                if not nm or (cik, key) in seen_f: continue
                seen_f.add((cik, key)); st[key + "_filers"] += 1
                isic = sic_isic(sic)
                if str(sic).startswith("6189") or re.search(r"\b(trust|mortgage|securities)\b.*\d{4}|\d{4}-[A-Z0-9]+", nm, re.I):
                    st["skip_abs_trust"] += 1; continue      # 商业抵押贷款证券化信托（贷款担保物是数据中心，不是用户）
                if isic.startswith("J62") or isic.startswith("J61") or norm(prov) in norm(nm): st["skip_it_or_self"] += 1; continue
                cid = find_company(nm)
                if not cid:
                    cid = f"SEC:{cik}"
                    c = add_company(cid, name=nm, country_iso3="USA", source=f"SEC EDGAR 10-K 申报公司（CIK {cik}）")
                    if isic: set_sector(c, isic, f"SEC SIC {sic} → ISIC {isic}（粗映射）", "中")
                    name_index[norm(nm)].add(cid)
                else: st["matched_existing"] += 1
                state = US_STATE.get((h.get("biz_states") or [""])[0], "")
                src = f"SEC EDGAR 全文检索 10-K {h.get('adsh','')}（{h.get('file_date','')}）"
                if kind == "cloud":
                    dcs = [r["dc_id"] for r in prov_fac.get(prov, []) if r["country_iso3"] == "USA"]
                    reg_country(cid, "USA", prov, dcs, f"{nm} 10-K 正文出现 “{prov} 云”（可能是使用、合作或竞争）；区域未披露，记到美国", src)
                    n = spread(cid, dcs, "cloud_customer_disclosed", f"10-K 提到使用/依赖 {prov} 云（区域未披露）", prov, f"CLOUD:{prov}:USA",
                               "core_service", f"{nm} 2026 年度 10-K 正文出现 “{prov} 云”关键词（可能是使用、合作或竞争关系）；设施=该云厂商在美设施平分",
                               src, "低", "推算", cap=30)
                else:
                    dcs = op_state.get((norm(prov).split(" ")[0], state), [])
                    if not dcs: st["colo_no_state_fac"] += 1; continue
                    reg(cid, "州/省", f"STATE:USA:{state}:{prov}", f"{state}（USA）", "USA", None, None, prov, dcs, "推算",
                        f"{nm} 10-K 正文出现 “{prov}”；记到公司总部所在州 {state} 的该运营商设施", src, "低")
                    n = spread(cid, dcs, "colo_customer_disclosed", f"10-K 提到租用 {prov} 数据中心（具体楼未披露）", prov, f"COLO:{prov}:{state}",
                               "core_it", f"{nm} 2026 年度 10-K 正文出现 “{prov}”；设施=该运营商在公司总部所在州 {state} 的设施平分",
                               src, "低", "推算")
                st[key + "_edges"] += n
        stats["D8 SEC EDGAR 10-K"] = dict(st)

    # ------------------------------------------------ D9 公开披露（人工核对）
    dp = os.path.join(ROOT, "raw", "disclosures_2026-12-09", "public_disclosures.csv")
    if os.path.exists(dp):
        st = Counter()
        for r in csv.DictReader(open(dp, encoding="utf-8")):
            cid = g["wd_dom_cid"](r["company_domain"]) or find_company(r["company_name"])
            if not cid:
                cid = f"NAME:{norm(r['company_name'])}"
                add_company(cid, name=r["company_name"], domain=r["company_domain"], country_iso3=r["country_iso3"], source="公开披露（人工整理）")
                name_index[norm(r["company_name"])].add(cid)
            set_sector(companies[cid], r["isic_rev4"], "公开披露：金融市场管理（ISIC 6611）", "高")
            ids = [x for x in r["dc_ids"].split(";") if x in F]
            for dc in ids:
                dep(cid, dc, "disclosed_tenant", r["service"], r["facility_operator"], f"DISCLOSED:{r['facility_hint']}", 1 / len(ids), "core_service",
                    f"{r['facility_hint']}：“{r['quote']}”" + ("（主表中同楼重复记录，权重平分）" if len(ids) > 1 else ""),
                    f"{r['source_url']}（{r['source_date']}）", r["confidence"], obs=ASOF2, layer="实测")
                st["edges"] += 1
            st["companies"] += 1
        stats["D9 公开披露"] = dict(st)
    print("layer1", json.dumps(stats, ensure_ascii=False))
    return stats
