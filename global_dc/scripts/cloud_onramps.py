"""云专线接入点（官方清单）与 AI 园区使用者 → 设施表匹配。

用法: python -I cloud_onramps.py <global_dc 目录>      （单独运行时只写两张匹配表）
      service_relations.py 会 import 本模块，把结果并入 dc_dependency（D5、D6）。
输入: raw/cloud_onramps_2026-12-08/
      google_interconnect_colo.csv        Google Cloud Interconnect 托管设施（官方文档表格，含 PeeringDB 设施编号）
      aws_directconnect_locations.csv     AWS Direct Connect 站点（官网站点页）
      azure_expressroute_locations_providers.md  Azure ExpressRoute 对等位置（MicrosoftDocs/azure-docs 仓库原文）
      epoch_ai_data_centers_subset.psv    Epoch AI Frontier Data Centers（CC BY 4.0）中的名称/功率/Owner/Users/地址
      output/global_dc_facilities.csv、raw/service_2026-12-07/peeringdb/fac.json
输出: output/service/cloud_onramp_facility.csv、output/service/ai_campus_facility.csv
匹配每次按当前设施表重算，build.py 重跑导致 dc_id 变化后再跑一次即可。
"""
import csv, json, os, re, sys
from collections import Counter, defaultdict

SRC_DIR = "cloud_onramps_2026-12-08"
ASOF = "2026-12-08"
URL = {"Google": "https://docs.cloud.google.com/network-connectivity/docs/interconnect/concepts/choosing-colocation-facilities",
       "Amazon": "https://aws.amazon.com/directconnect/locations/",
       "Microsoft": "https://learn.microsoft.com/azure/expressroute/expressroute-locations-providers",
       "Epoch": "https://epoch.ai/data/data-centers"}
SERVICE = {"Google": "Google Cloud Interconnect", "Amazon": "AWS Direct Connect", "Microsoft": "Azure ExpressRoute"}

# 运营商名称别名（清单写法 → 在设施表 operator/name/operator_raw 中要找的关键词）
OP_ALIAS = {
    "digital realty": ["digital realty", "interxion", "telx", "dupont fabros"], "interxion": ["interxion", "digital realty"],
    "equinix": ["equinix", "telecity", "itconic", "switch and data", "verizon"], "nextdc": ["nextdc"],
    "stt": ["stt", "st telemedia", "sttelemedia"], "sttglobal": ["stt", "st telemedia"], "coresite": ["coresite"],
    "cologix": ["cologix"], "teraco": ["teraco"], "global switch": ["global switch"], "telehouse": ["telehouse", "kddi"],
    "cirion": ["cirion", "lumen", "level 3", "level(3)"], "kio": ["kio"], "edgeconnex": ["edgeconnex"], "cyrusone": ["cyrusone"],
    "ntt": ["ntt", "e shelter", "e-shelter", "raging wire", "netmagic"], "at tokyo": ["at tokyo"], "chief telecom": ["chief"],
    "iadvantage": ["iadvantage"], "kinx": ["kinx"], "switch": ["switch"], "sabey": ["sabey"], "green mountain": ["green mountain"],
    "digiplex": ["digiplex", "stack"], "vantage": ["vantage"], "ascenty": ["ascenty"], "cdc": ["cdc", "canberra data centres"],
    "spark": ["spark"], "vocus": ["vocus"], "tata": ["tata"], "airtel": ["airtel", "nxtra"], "sify": ["sify"],
    "africa data centres": ["africa data centres", "africa data centers"], "rack centre": ["rack centre"], "rackcentre": ["rack centre"],
    "markley": ["markley"], "qts": ["qts"], "databank": ["databank", "zcolo"], "netrality": ["netrality"], "phoenixnap": ["phoenixnap", "phoenix nap"],
    "tivit": ["tivit"], "medone": ["medone", "med one"], "etisalat": ["etisalat", "e&"], "eircom": ["eircom", "eir"],
    "servecentric": ["servecentric"], "atlas edge": ["atlas edge", "atlasedge"], "ipb": ["ipb"], "iphh": ["iphh"],
    "ce colo": ["ce colo"], "cdlan": ["cdlan"], "crown castle": ["crown castle"], "tierpoint": ["tierpoint"], "serverfarm": ["serverfarm"],
    "alohanap": ["alohanap"], "pittock": ["pittock"], "nec": ["nec"], "datacom": ["datacom"], "sonda": ["sonda"], "estruxture": ["estruxture"],
    "menara aims": ["aims"], "aims": ["aims"], "csf": ["csf"], "dci": ["dci"], "cmc": ["cmc"], "tcc": ["tcc"], "lg u+": ["lg u", "lg uplus", "lg"],
    "lg uplus": ["lg u", "lg uplus", "lg"], "sinnet": ["sinnet"], "gds": ["gds"], "cids": ["cids"], "chunghwa": ["chunghwa", "cht"],
    "cht": ["chunghwa", "cht"], "epldt": ["epldt", "pldt"], "east africa data centres": ["east africa data centres", "africa data centres", "icolo"],
    "ebrc": ["ebrc", "deep"], "next generation data": ["next generation data", "ngd", "vantage"], "telekom malaysia": ["telekom malaysia", "tm "],
    "time dotcom": ["aims", "time dotcom"], "1623 farnham": ["1623 farnam"], "meeza": ["meeza"], "ooredoo": ["ooredoo"], "pccs": ["pacific controls"],
    "du": ["du "], "center3": ["center3", "stc"], "mis": ["mis "], "lcl": ["lcl"], "globalconnect": ["globalconnect"], "lg cns": ["lg cns"],
    "kt": ["kt "], "ais": ["ais "], "neutradc": ["neutradc"], "bezeq": ["bezeq"], "sds": ["sds"], "data4": ["data4"], "irideos": ["irideos", "retelit"],
    "level(3)": ["level 3", "level(3)", "lumen", "centurylink"], "centurylink": ["centurylink", "level 3", "lumen"],
    "keppel": ["keppel"], "e shelter": ["e shelter", "e-shelter", "ntt"], "telia": ["telia"], "telepoint": ["telepoint"],
    "nxdata": ["nxdata"], "atman": ["atman"], "greendatacenter": ["green"], "telecom italia": ["telecom italia", "tim ", "sparkle"],
    "telefonica": ["telefonica", "telefónica", "nabiax"], "quantum switch": ["quantum switch"], "tis": ["tis "], "sds1": ["sds"],
    "true idc": ["true idc", "true"], "cs loxinfo": ["loxinfo"], "mega i": ["iadvantage", "mega i"], "china mobile": ["china mobile"],
    "aligned": ["aligned"], "odata": ["odata"], "gtd": ["gtd"], "triara": ["triara", "telmex"], "kio networks": ["kio"], "bulk": ["bulk"],
    "nebraska data centers": ["1623 farnam", "nebraska"], "zcolo": ["zcolo", "databank"], "comspace": ["comspace", "kddi"],
    "sejong": ["sejong"], "globe": ["globe"], "vitro": ["vitro", "pldt"], "ntt com": ["ntt"], "netmagic": ["netmagic", "ntt"],
}
TOKEN_STOP = {"data", "center", "centre", "centres", "centers", "datacenter", "datacentre", "idc", "dc", "the", "and", "group", "global",
              "inc", "ltd", "llc", "co", "srl", "gmbh", "bhd", "communications", "telecom", "networks", "campus", "building", "operated",
              "by", "no", "formerly", "was", "of", "de", "mega"}
GENERIC_CODE = re.compile(r"^(DC|IDC|Q|B|BLDG|DH|CC|M|S|P|C)-?\d+[A-Za-z]?$", re.I)
CODE_RX = re.compile(r"^(?=.*\d)[A-Za-z]{1,5}-?\d{1,3}[A-Za-z]?$")   # FR5、PHX01、ATL14、CH1、SV10、PA9x


def _n(s):
    s = (s or "").lower().replace("&", " and ")
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _code_variants(code):
    c = code.upper().replace("-", "")
    m = re.match(r"([A-Z]+)0*(\d+)([A-Z]?)$", c)
    if not m: return {c}
    a, d, x = m.groups()
    return {f"{a}{d}{x}", f"{a}{d.zfill(2)}{x}", f"{a}{d.zfill(3)}{x}", f"{a} {d}{x}", f"{a}-{d}{x}"}


def _expand(also, op_default):
    """'Equinix DC1 - DC6 和 DC10 - DC12' → [(op, code), ...]"""
    out = []
    for part in re.split(r",|;| and |&|、|和", also or ""):
        part = part.strip()
        if not part: continue
        m = re.match(r"(.*?)([A-Za-z]{1,4})(\d{1,3})\s*-\s*([A-Za-z]{1,4})?(\d{1,3})$", part)
        words = part.split()
        op = op_default
        if words and not CODE_RX.match(words[0]): op = " ".join(w for w in words if not CODE_RX.match(w) and not re.match(r"^\d+$", w)) or op_default
        if m:
            a, lo, hi = m.group(2), int(m.group(3)), int(m.group(5))
            if hi - lo <= 12:
                out += [(op, f"{a}{i}") for i in range(lo, hi + 1)]
                continue
        for w in words:
            for c in w.split("/"):
                if CODE_RX.match(c): out.append((op, c))
    return out


class Matcher:
    def __init__(self, fac, pfac_names):
        self.fac = fac
        self.text = {}
        for r in fac:
            self.text[r["dc_id"]] = dict(
                op=_n(" ".join([r["operator"], r.get("operator_raw", ""), r["name"]] + pfac_names.get(r["dc_id"], []))),
                name=" " + _n(" ".join([r["name"]] + pfac_names.get(r["dc_id"], []))) + " ",
                place=" " + _n(" ".join([r["city"], r["address"], r["name"], r.get("admin1", "")])) + " ",
                iso=r["country_iso3"])

    def op_keys(self, op):
        k = _n(op)
        for key in sorted(OP_ALIAS, key=len, reverse=True):
            if k.startswith(key) or (" " + key + " ") in (" " + k + " "): return OP_ALIAS[key]
        return [k.split()[0]] if k else []

    def find(self, op, code, city="", iso=None, full=""):
        """返回 (dc_ids, 方法, 置信度)。full=清单上的完整名称，用来取楼名关键词（如 Ulven、Gasan、Tai Seng）。"""
        keys = self.op_keys(op)
        cityk = " " + _n(city) + " " if city else ""
        def op_ok(t): return any((" " + k.strip() + " ") in (" " + t["op"] + " ") or (len(k.strip()) >= 6 and k.strip() in t["op"]) for k in keys)
        cands = [d for d, t in self.text.items() if (iso is None or t["iso"] == iso) and op_ok(t)]
        if code:
            vs = [" " + _n(v) + " " for v in _code_variants(code)]
            hit = [d for d in cands if any(v in self.text[d]["name"] for v in vs)]
            if hit and cityk:
                in_city = [d for d in hit if cityk in self.text[d]["place"]]
                if in_city: hit = in_city
                elif GENERIC_CODE.match(code) or len({self.text[d]["iso"] for d in hit}) > 1: hit = []   # DC1、Q1 这类通用楼号必须城市也对上
            if hit: return hit[:6], "运营商+楼号", "高"
        stop = set(_n(city).split()) | {k for kk in keys for k in _n(kk).split()} | TOKEN_STOP
        toks = [w for w in _n(full).split() if w not in stop and len(w) >= 2 and not CODE_RX.match(w)]
        if toks:
            hit = [d for d in cands if all((" " + w + " ") in self.text[d]["name"] for w in toks)]
            if cityk and len(hit) > 1: hit = [d for d in hit if cityk in self.text[d]["place"]] or hit
            if 1 <= len(hit) <= 4: return hit, "运营商+楼名关键词（" + " ".join(toks) + "）", "中"
        if cityk:
            hit = [d for d in cands if cityk in self.text[d]["place"]]
            if 1 <= len(hit) <= 3: return hit, "运营商+城市（清单无楼号或楼号未对上）", "中"
            if 4 <= len(hit) <= 12: return hit, f"运营商+城市，{len(hit)} 栋候选待定（权重均分）", "低"
        return [], "", ""


def split_name(s):
    """'Equinix FR5' → ('Equinix', 'FR5')；'Digital Realty(Interxion) AMS8' → ('Digital Realty Interxion', 'AMS8')"""
    s = re.sub(r"[()（）]", " ", s or "").replace("|", " ")
    words = [w for w in re.split(r"[\s,]+", s) if w]
    codes = [w for w in words if CODE_RX.match(w.split("/")[0]) and not re.match(r"^(DC|IDC)$", w)]
    code = codes[-1].split("/")[0] if codes else ""
    op = " ".join(w for w in words if w not in codes) or s
    return op, code


def load_onramps(raw):
    rows = []
    for r in csv.DictReader(open(os.path.join(raw, "google_interconnect_colo.csv"), encoding="utf-8")):
        rows.append(dict(provider="Google", location=r["facility_name"], metro=r["metro"], iso2="", region=r["low_latency_region"],
                         pdb=r["peeringdb_fac_id"], also="", loc_code=r["location_code"]))
    for r in csv.DictReader(open(os.path.join(raw, "aws_directconnect_locations.csv"), encoding="utf-8")):
        rows.append(dict(provider="Amazon", location=r["location_name"], metro=r["city"], iso2=r["country_iso2"], region=r["aws_region"],
                         pdb="", also=r["also_accessible"], loc_code=""))
    md = open(os.path.join(raw, "azure_expressroute_locations_providers.md"), encoding="utf-8").read().split("\n")
    cloud = "commercial"
    for l in md:
        if l.startswith("### US Government"): cloud = "usgov"
        elif l.startswith("### China"): cloud = "china"
        elif l.startswith("## <a name=\"c1partners"): break
        m = re.match(r"\|\s*\*\*(.+?)\*\*\s*\|\s*(.*?)\s*\|\s*(.*?)\s*\|\s*(.*?)\s*\|", l)
        if not m: continue
        loc, addr, _, local = m.groups()
        names = re.findall(r"\[([^\]]+)\]\(", addr) or [a.strip() for a in re.split(r"<br/>| and ", addr) if a.strip()]
        for nm in names:
            rows.append(dict(provider="Microsoft", location=nm.strip(), metro=re.sub(r"\d+$", "", loc).replace(" SAR", "").replace("(Wales)", "").strip(),
                             iso2="", region=("" if "&cross" in local else local), pdb="", also="", loc_code=f"{cloud}:{loc}"))
    return rows


def match_onramps(root, fac, pdb2dc, pfac):
    raw = os.path.join(root, "raw", SRC_DIR)
    import pycountry
    def a3(a2):
        try: return pycountry.countries.get(alpha_2=a2).alpha_3
        except Exception: return None
    pfac_names = defaultdict(list)
    for i, f in pfac.items():
        if str(i) in pdb2dc: pfac_names[pdb2dc[str(i)]].append(f["name"])
    M = Matcher(fac, pfac_names)
    # 城市 → 国家（取设施表/PeeringDB 中最常见者），给 Google/Azure 用
    city_iso = defaultdict(Counter)
    for f in pfac.values(): city_iso[_n(f.get("city"))][a3(f.get("country"))] += 1
    for r in fac:
        if r["city"]: city_iso[_n(r["city"])][r["country_iso3"]] += 1
    out = []
    for o in load_onramps(raw):
        iso = a3(o["iso2"]) if o["iso2"] else None
        dcs, how, conf = [], "", ""
        if o["pdb"] and o["pdb"] in pdb2dc:
            dcs, how, conf = [pdb2dc[o["pdb"]]], f"PeeringDB 设施编号 {o['pdb']}", "高"
        if not dcs:
            if not iso and o["pdb"] and int(o["pdb"]) in pfac: iso = a3(pfac[int(o["pdb"])]["country"])
            if not iso and city_iso.get(_n(o["metro"])): iso = city_iso[_n(o["metro"])].most_common(1)[0][0]
            op, code = split_name(o["location"])
            dcs, how, conf = M.find(op, code, o["metro"], iso, o["location"])
        base = dict(provider=o["provider"], service=SERVICE[o["provider"]], location_name=o["location"], location_code=o["loc_code"],
                    metro=o["metro"], cloud_region=o["region"], peeringdb_fac_id=o["pdb"], source_url=URL[o["provider"]], observed_date=ASOF)
        if dcs:
            for d in dcs:
                out.append(dict(base, dc_id=d, facility_name=M.fac_by[d]["name"] if hasattr(M, "fac_by") else "", country_iso3=M.text[d]["iso"],
                                relation="onramp", match_method=how, confidence=conf, weight=round(1 / len(dcs), 4)))
        else:
            out.append(dict(base, dc_id="", facility_name="", country_iso3=iso or "", relation="onramp", match_method="未匹配", confidence="", weight=""))
        # 同园区可接入的其他楼（AWS “也可以从以下位置访问”）
        if o["also"]:
            op0, _ = split_name(o["location"])
            got = set(dcs)
            for op, code in _expand(o["also"], op0):
                d2, h2, c2 = M.find(op, code, o["metro"], iso, f"{op} {code}")
                if c2 != "高": continue
                for d in d2:
                    if d in got: continue
                    got.add(d)
                    out.append(dict(base, dc_id=d, facility_name="", country_iso3=M.text[d]["iso"], relation="onramp_campus",
                                    match_method=f"同园区可接入（{op} {code}）：{h2}", confidence="中", weight=round(1 / len(d2), 4)))
    F = {r["dc_id"]: r for r in fac}
    for r in out:
        if r["dc_id"]: r["facility_name"] = F[r["dc_id"]]["name"]
    return out


# ------------------------------------------------------------------ Epoch AI 园区
EPOCH_CONF = {"confident": "高", "likely": "中", "speculative": "低", "": "中"}
US_STATES = {"TN", "TX", "IN", "OH", "GA", "OK", "WI", "NY", "IA", "VA", "MN", "AZ", "NE", "OR", "AL", "ID", "WY", "MS", "UT", "SC",
             "NM", "ND", "PA", "NC", "NJ", "LA", "MI", "CA", "WA", "IL", "MO", "KS", "NV", "FL", "KY", "CO"}
COUNTRY = {"United States": "USA", "Malaysia": "MYS", "United Arab Emirates": "ARE", "United Kingdom": "GBR", "China": "CHN",
           "Indonesia": "IDN", "Norway": "NOR", "Finland": "FIN", "Australia": "AUS", "France": "FRA", "Portugal": "PRT",
           "Iceland": "ISL", "Sweden": "SWE"}
NAME_STOP = {"data", "center", "centre", "centres", "campus", "the", "and", "of", "inc", "llc", "site", "expansion", "dc", "ai", "project",
             "north", "south", "east", "west", "new", "city", "county", "mega", "greenfield", "infrastructure", "china"}


def parse_tags(s):
    """'OpenAI #likely, Microsoft #likely' → [('OpenAI','likely'), ...]"""
    out = []
    for p in (s or "").split(","):
        p = p.strip()
        if not p: continue
        m = re.match(r"(.*?)\s*#(\w+)$", p)
        out.append((m.group(1).strip(), m.group(2)) if m else (p, ""))
    return out


def load_epoch(raw):
    rows = []
    with open(os.path.join(raw, "epoch_ai_data_centers_subset.psv"), encoding="utf-8") as f:
        h = f.readline().rstrip("\n").split("|")
        for l in f:
            v = l.rstrip("\n").split("|")
            if len(v) == len(h): rows.append(dict(zip(h, v)))
    return rows


def _addr_parts(addr):
    a = addr or ""
    zipc = re.findall(r"\b(\d{5})\b", a)
    num = re.match(r"\s*(\d{2,6})\s+(\w+)", a)
    m = re.search(r",\s*([^,]+?),?\s+(?:[A-Z]{2})\b\s*\d{0,5}", a)
    city = m.group(1).strip() if m else ""
    if not city:
        parts = [p.strip() for p in a.split(",") if p.strip()]
        city = parts[-2] if len(parts) >= 2 and not re.search(r"\d", parts[-2]) else (parts[0] if len(parts) == 1 else "")
    return dict(zip=zipc[-1] if zipc else "", street=(num.group(1), num.group(2).lower()) if num else None, city=city)


def match_epoch(root, fac):
    raw = os.path.join(root, "raw", SRC_DIR)
    by_iso = defaultdict(list)
    for r in fac: by_iso[r["country_iso3"]].append(r)
    out = []
    for e in load_epoch(raw):
        iso = COUNTRY.get(e["country"], "")
        ap = _addr_parts(e["address"])
        owners = [o for o, _ in parse_tags(e["owner"])]
        citys = set(_n(ap["city"]).split())
        otoks = {w for w in _n(" ".join(owners)).split() if len(w) >= 3 and w not in NAME_STOP}
        alias = {"spacexai": {"xai", "spacexai"}, "amazon": {"amazon", "aws"}, "meta": {"meta", "facebook"}, "google": {"google"}}
        for k, v in alias.items():
            if k in otoks: otoks |= v
        utoks = {w for u, _ in parse_tags(e["users"]) for w in _n(u).split()} | {"openai", "anthropic", "stargate", "fairwater"} - {"fairwater"}
        ntoks = {w for w in _n(e["name"]).split() if len(w) >= 3 and w not in NAME_STOP and w not in citys and w not in otoks and w not in utoks}
        if "colossus" in ntoks or "xai" in _n(e["name"]): otoks |= {"xai"}
        best = []
        for r in by_iso.get(iso, []):
            addr = _n(r["address"]); place = " " + _n(r["city"] + " " + r["address"] + " " + r["name"]) + " "
            ftoks = set(_n(r["name"] + " " + r["operator"] + " " + r.get("operator_raw", "")).split())
            nt, ot = ntoks & ftoks, otoks & ftoks
            score, why = 0, []
            street = bool(ap["street"] and re.search(rf"\b{ap['street'][0]}\s+{re.escape(ap['street'][1])}", addr))
            exact = _n(e["name"]) == _n(r["name"])
            if street: score += 4; why.append("门牌号一致")
            if ap["zip"] and ap["zip"] in (r.get("postcode", "") + " " + r["address"]): score += 2; why.append("邮编一致")
            cityok = bool(ap["city"] and (" " + _n(ap["city"]) + " ") in place)
            if cityok: score += 2; why.append("城市一致")
            if nt: score += 2 * min(len(nt), 2); why.append("园区名词：" + "、".join(sorted(nt)))
            if ot: score += 2; why.append("所有者词：" + "、".join(sorted(ot)))
            if exact: score += 5; why.append("名称完全一致")
            else:
                en = {w for w in _n(e["name"]).split() if w not in NAME_STOP}; fn = {w for w in _n(r["name"]).split() if w not in NAME_STOP}
                if len(fn) >= 2 and len(en) >= 2 and (fn <= en or en <= fn):
                    score += 3; exact = True; why.append("名称包含")
            zipok = "邮编一致" in why
            if (score >= 5 and (exact or street or nt)) or (score >= 4 and ot and (cityok or zipok)):
                conf = "高" if (exact or street or (nt and ot)) else "中"
                best.append((score, r["dc_id"], "；".join(why), conf))
        best.sort(reverse=True)
        top = [x for x in best if x[0] == best[0][0]][:5] if best else []
        base = dict(campus=e["name"], epoch_power_mw=e["current_power_mw"], owner=e["owner"], users=e["users"], project=e["project"],
                    country_iso3=iso, address=e["address"], source_url=URL["Epoch"], observed_date=ASOF)
        if top:
            for sc, d, why, conf in top:
                out.append(dict(base, dc_id=d, match_score=sc, match_basis=why, match_confidence=conf, weight=round(1 / len(top), 4)))
        else:
            out.append(dict(base, dc_id="", match_score="", match_basis="设施表中未找到（多为在建或新园区）", match_confidence="", weight=""))
    return out


ONRAMP_COLS = ["provider", "service", "location_name", "location_code", "metro", "country_iso3", "cloud_region", "peeringdb_fac_id",
               "dc_id", "facility_name", "relation", "match_method", "confidence", "weight", "source_url", "observed_date"]
EPOCH_COLS = ["campus", "dc_id", "match_score", "match_basis", "match_confidence", "weight", "owner", "users", "project",
              "epoch_power_mw", "country_iso3", "address", "source_url", "observed_date"]


def write(path, rows, cols):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore"); w.writeheader(); w.writerows(rows)
    print("wrote", os.path.basename(path), len(rows))


if __name__ == "__main__":
    root = sys.argv[1]
    fac = list(csv.DictReader(open(os.path.join(root, "output", "global_dc_facilities.csv"), encoding="utf-8-sig")))
    pdb2dc = {}
    for r in fac:
        for s in r["source_ids"].split(";"):
            if s.startswith("PeeringDB:"): pdb2dc[s.split(":", 1)[1]] = r["dc_id"]
    pf = json.load(open(os.path.join(root, "raw", "service_2026-12-07", "peeringdb", "fac.json"), encoding="utf-8"))["data"]
    pfac = {f["id"]: f for f in pf}
    on = match_onramps(root, fac, pdb2dc, pfac); ep = match_epoch(root, fac)
    od = os.path.join(root, "output", "service")
    write(os.path.join(od, "cloud_onramp_facility.csv"), on, ONRAMP_COLS)
    write(os.path.join(od, "ai_campus_facility.csv"), ep, EPOCH_COLS)
