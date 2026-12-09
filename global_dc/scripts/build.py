"""构建全球数据中心设施级数据集（目标字段：运营商、坐标、IT 容量、建筑面积、用地面积、
设施类型、运营状态、冷却方式、PUE）。

用法: python -I build.py <raw_dir> <out_dir> [人工审核结果.csv]
（审核结果默认读取 <out_dir>/../review/dedup_decisions.csv，不存在则跳过）
底表 = ATLAS（主文件 + 原始文件补回）；其余来源按“匹配补字段，匹配不到则新增”合并。
每个字段都保留 *_source 列说明来源。
"""
import csv, json, math, os, re, sys, unicodedata
from collections import Counter, defaultdict

import pycountry
from pyproj import Geod
from rapidfuzz import fuzz
from shapely.geometry import Point, Polygon, shape
from shapely.strtree import STRtree

RAW, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)
GEOD = Geod(ellps="WGS84")
J = lambda f: json.load(open(os.path.join(RAW, f), encoding="utf-8"))

# ---------------------------------------------------------------- 国家标准化
MANUAL_COUNTRY = {
    "usa": "USA", "us": "USA", "united states of america": "USA", "u.s.a.": "USA", "estados unidos": "USA",
    "uk": "GBR", "england": "GBR", "scotland": "GBR", "wales": "GBR", "great britain": "GBR", "northern ireland": "GBR",
    "russia": "RUS", "россия": "RUS", "south korea": "KOR", "korea": "KOR", "korea, republic of": "KOR",
    "taiwan": "TWN", "hong kong": "HKG", "macau": "MAC", "vietnam": "VNM", "viet nam": "VNM", "iran": "IRN",
    "turkey": "TUR", "türkiye": "TUR", "czech republic": "CZE", "czechia": "CZE", "uae": "ARE",
    "united arab emirates": "ARE", "the netherlands": "NLD", "holland": "NLD", "nederland": "NLD",
    "deutschland": "DEU", "allemagne": "DEU", "alemania": "DEU", "españa": "ESP", "espana": "ESP",
    "méxico": "MEX", "brasil": "BRA", "belgië": "BEL", "belgique": "BEL", "sverige": "SWE", "svizzera": "CHE",
    "schweiz": "CHE", "suisse": "CHE", "österreich": "AUT", "italia": "ITA", "polska": "POL", "rumanía": "ROU",
    "romania": "ROU", "sudáfrica": "ZAF", "finlandia": "FIN", "suomi": "FIN", "norge": "NOR", "danmark": "DNK",
    "francia": "FRA", "japón": "JPN", "china": "CHN", "中国": "CHN", "people's republic of china": "CHN",
    "bolivia": "BOL", "venezuela": "VEN", "tanzania": "TZA", "moldova": "MDA", "laos": "LAO", "syria": "SYR",
    "palestine": "PSE", "kosovo": "XKX", "ivory coast": "CIV", "cote d'ivoire": "CIV", "côte d'ivoire": "CIV",
    "democratic republic of the congo": "COD", "republic of the congo": "COG", "congo": "COG",
    "netherlands antilles": "CUW", "curacao": "CUW", "curaçao": "CUW", "macedonia": "MKD", "north macedonia": "MKD",
    "brunei": "BRN", "cape verde": "CPV", "swaziland": "SWZ", "eswatini": "SWZ", "micronesia": "FSM",
}


def norm_txt(s):
    s = unicodedata.normalize("NFKC", str(s or "")).strip()
    return re.sub(r"\s+", " ", s)


_country_cache = {}


def iso3(raw):
    s = norm_txt(raw)
    if not s:
        return ""
    key = s.lower()
    if key in _country_cache:
        return _country_cache[key]
    res = ""
    base = re.sub(r"[\d\-]+", "", key).strip(" ,.")
    if base in MANUAL_COUNTRY:
        res = MANUAL_COUNTRY[base]
    else:
        for name in (s, base):
            try:
                c = pycountry.countries.lookup(name)
                res = c.alpha_3
                break
            except LookupError:
                pass
        if not res:
            for tok in (base.split(",")[-1].strip(), base.split(" ")[0]):
                try:
                    res = pycountry.countries.lookup(tok).alpha_3
                    break
                except LookupError:
                    pass
        if not res:
            try:
                res = pycountry.countries.search_fuzzy(base)[0].alpha_3
            except Exception:
                res = ""
    _country_cache[key] = res
    return res


# 坐标反查国家（countries.geojson）
_cg = J("countries.geojson")
_cpolys, _ciso = [], []
for f in _cg["features"]:
    p = f["properties"]
    code = p.get("ISO_A3") or p.get("iso_a3") or p.get("ADM0_A3") or p.get("iso3") or ""
    if not code or code == "-99":
        code = iso3(p.get("ADMIN") or p.get("name") or p.get("NAME") or "")
    try:
        _cpolys.append(shape(f["geometry"]))
        _ciso.append(code)
    except Exception:
        pass
_ctree = STRtree(_cpolys)


def iso3_from_point(lat, lon):
    pt = Point(lon, lat)
    for i in _ctree.query(pt):
        if _cpolys[i].contains(pt):
            return _ciso[i]
    return ""


# ---------------------------------------------------------------- 运营商标准化
SUFFIX = r"\b(inc|llc|l\.l\.c|ltd|limited|plc|corp|corporation|co|company|gmbh|ag|sa|s\.a|sas|bv|b\.v|nv|ab|oy|as|spa|s\.p\.a|kk|pte|pty|trust|holdings?|group|international|global services)\b"
ALIAS = {
    "amazon": "Amazon", "amazon aws": "Amazon", "aws": "Amazon", "amazon web services": "Amazon", "amazon data services": "Amazon",
    "microsoft": "Microsoft", "microsoft azure": "Microsoft", "azure": "Microsoft",
    "google": "Google", "google cloud": "Google", "google cloud platform": "Google",
    "meta": "Meta", "facebook": "Meta", "meta platforms": "Meta",
    "digital realty": "Digital Realty", "interxion": "Digital Realty", "digital realty interxion": "Digital Realty",
    "equinix": "Equinix", "lumen": "Lumen", "centurylink": "Lumen", "level 3": "Lumen", "level 3 communications": "Lumen",
    "ntt": "NTT", "ntt global data centers": "NTT", "ntt data": "NTT", "ntt communications": "NTT",
    "china telecom": "China Telecom", "china unicom": "China Unicom", "china mobile": "China Mobile",
    "gds": "GDS", "21vianet": "VNET", "vnet": "VNET", "alibaba": "Alibaba Cloud", "alibaba cloud": "Alibaba Cloud", "aliyun": "Alibaba Cloud",
    "tencent": "Tencent", "tencent cloud": "Tencent", "huawei": "Huawei", "huawei cloud": "Huawei",
    "oracle": "Oracle", "oracle cloud": "Oracle", "ibm": "IBM", "ibm cloud": "IBM", "softlayer": "IBM",
    "cyrusone": "CyrusOne", "qts": "QTS", "qts realty": "QTS", "vantage": "Vantage", "vantage data centers": "Vantage",
    "coresite": "CoreSite", "databank": "DataBank", "switch": "Switch", "aligned": "Aligned", "stack infrastructure": "STACK",
    "ovh": "OVHcloud", "ovhcloud": "OVHcloud", "hetzner": "Hetzner", "hetzner online": "Hetzner",
    "coreweave": "CoreWeave", "crusoe": "Crusoe", "xai": "xAI", "openai": "OpenAI", "cologix": "Cologix",
    "telehouse": "Telehouse", "global switch": "Global Switch", "iron mountain": "Iron Mountain", "flexential": "Flexential",
    "zenlayer": "Zenlayer", "cyxtera": "Cyxtera", "csquare": "Centersquare", "centersquare": "Centersquare",
    "chindata": "Chindata", "bridge data centres": "Bridge DC", "st telemedia global data centres": "STT GDC",
    "stt gdc": "STT GDC", "sify": "Sify", "yondr": "Yondr", "edgeconnex": "EdgeConneX", "nlighten": "nLighten",
}


def op_key(s):
    s = norm_txt(s).lower()
    m = re.search(r"\(([^)]+)\)\s*$", s)  # "DC 11 DE LLC (Amazon)" -> amazon
    if m and m.group(1).strip() in ALIAS:
        s = m.group(1)
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.sub(r"[.,&/]", " ", s)
    s = re.sub(SUFFIX, " ", s)
    s = re.sub(r"\b(data ?cent(er|re)s?|datacent(er|re)s?)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def op_norm(s):
    k = op_key(s)
    if k in ALIAS:
        return ALIAS[k]
    for a, v in ALIAS.items():
        if k.startswith(a + " ") and len(a) > 3:
            return v
    return norm_txt(s)


# ---------------------------------------------------------------- 工具
def hav(lat1, lon1, lat2, lon2):
    p = math.pi / 180
    a = 0.5 - math.cos((lat2 - lat1) * p) / 2 + math.cos(lat1 * p) * math.cos(lat2 * p) * (1 - math.cos((lon2 - lon1) * p)) / 2
    return 12742 * math.asin(math.sqrt(a))


def fnum(x):
    try:
        v = float(str(x).replace(",", ""))
        return v if v > 0 else None
    except Exception:
        return None


US_STATES = {"AL","AK","AZ","AR","CA","CO","CT","DE","FL","GA","HI","ID","IL","IN","IA","KS","KY","LA","ME","MD","MA","MI","MN","MS",
             "MO","MT","NE","NV","NH","NJ","NM","NY","NC","ND","OH","OK","OR","PA","RI","SC","SD","TN","TX","UT","VT","VA","WA","WV","WI","WY","DC"}


def addr_country(a):
    parts = [p.strip() for p in norm_txt(a).split(",") if p.strip()]
    for p in reversed(parts[-2:]):
        p2 = re.sub(r"[\d\-]+", "", p).strip()
        if p2.upper() in US_STATES:
            return "USA"
        c = iso3(p2) if len(p2) > 1 else ""
        if c:
            return c
    return ""


def to_f(x):
    try:
        return float(x) if x not in (None, "") else None
    except Exception:
        return None


def addr_key(s):
    s = norm_txt(s).lower()
    s = re.sub(r"[^\w\s]", " ", s)
    return " ".join(sorted(set(s.split())))


COOL_RULES = [
    ("液冷", r"liquid|direct[- ]to[- ]chip|immersion|dlc|液冷|浸没|冷板"),
    ("混合冷却", r"hybrid|adiabatic|economi[sz]er.*(water|evap)|混合"),
    ("水冷", r"evaporat|chilled water|water[- ]cool|cooling tower|seawater|greywater|lake|canal|closed[_ -]loop|水冷"),
    ("风冷", r"\bair\b|air[- ]cool|dry cool|free cool|风冷|间接蒸发"),
]


def cooling_class(text):
    t = (text or "").lower()
    if not t or t == "unknown":
        return ""
    for lab, pat in COOL_RULES:
        if re.search(pat, t):
            return lab
    return ""


STATUS_MAP = {
    "operating": "运营中", "operational": "运营中", "partially_operational": "部分运营", "ok": "运营中",
    "planned": "规划中", "proposed": "规划中", "permitted": "规划中", "announced": "规划中",
    "under_construction": "在建", "under construction": "在建", "in construction": "在建",
    "canceled": "已取消", "cancelled": "已取消",
}

CLOUD_OPS = {"Amazon", "Microsoft", "Google", "Alibaba Cloud", "Tencent", "Huawei", "Oracle", "IBM", "OVHcloud",
             "Baidu", "DigitalOcean", "Linode", "Hetzner", "Scaleway", "Yandex", "Naver Cloud", "Kakao"}
AI_OPS = {"xAI", "OpenAI", "CoreWeave", "Crusoe", "Lambda", "Nebius", "Anthropic", "Fluidstack", "Nscale", "IREN"}
AI_NAME = re.compile(r"\b(ai|gpu|h100|gb200|supercomput\w*|colossus|stargate|hpc)\b|智算|超算|人工智能", re.I)


# ---------------------------------------------------------------- 记录结构
FIELDS = ["dc_id", "name", "operator", "operator_raw", "address", "city", "admin1", "country_iso3",
          "lat", "lon", "coord_precision", "coord_source",
          "it_capacity_mw", "capacity_type", "capacity_source",
          "capacity_basis", "capacity_scope", "capacity_year", "capacity_confidence",
          "building_area_m2", "building_area_type", "building_area_source",
          "land_area_m2", "land_area_source",
          "facility_type", "facility_type_basis",
          "status", "status_source",
          "cooling_type", "cooling_raw", "cooling_source",
          "pue", "pue_source",
          "operator_category", "postcode",
          "climate_temp_c", "climate_precip_mm", "elevation_m", "climate_zone", "climate_source",
          "dedup_note", "sources", "source_ids",
          "building_levels", "height_m", "osm_start_date", "osm_facility_kind", "operator_wikidata"]
recs = []


def new(**kw):
    r = {f: "" for f in FIELDS}
    r.update({k: v for k, v in kw.items() if v not in (None,)})
    r["dc_id"] = f"DC{len(recs) + 1:06d}"
    r["sources"] = set(kw.get("sources", []))
    r["source_ids"] = set(kw.get("source_ids", []))
    recs.append(r)
    return r


# 字段 -> 溯源列（2026-12-09 修正：此前容量/面积/用地的来源列名不一致，导致 capacity_source 等一直为空）
SRC_COL = {"it_capacity_mw": "capacity_source", "building_area_m2": "building_area_source", "land_area_m2": "land_area_source"}


def setf(r, field, val, src, extra=None):
    """只在字段为空时写入（来源优先级 = 调用顺序）。"""
    if val in (None, "") or r.get(field) not in ("", None):
        return False
    r[field] = val
    sc = SRC_COL.get(field, field + "_source")
    if sc in r:
        r[sc] = src
    if extra:
        for k, v in extra.items():
            if r.get(k) in ("", None):
                r[k] = v
    r["sources"].add(src.split(":")[0])
    return True


# ---------------------------------------------------------------- 容量口径（2026-12-09）
# capacity_type 保留各来源的原始口径描述；capacity_basis 归一为 6 类，便于筛选：
#   IT 负载 / 总电力 / 电网接入容量 / 规划容量 / 未区分 / 估算
# capacity_scope：单栋/单站、园区合计（同一园区多条记录会重复同一数值，汇总时需去重）
# capacity_confidence：高=官方登记或运营商财报/官网逐站数值；中=第三方数据库或官网市场级/旧快照；低=估算
CAP_FIELDS = ["it_capacity_mw", "capacity_type", "capacity_source", "capacity_basis", "capacity_scope", "capacity_year",
              "capacity_confidence"]
BASIS_RANK = {"IT 负载": 5, "总电力": 4, "电网接入容量": 3, "未区分": 3, "规划容量": 2, "估算": 1, "": 0}
CONF_RANK = {"高": 3, "中": 2, "低": 1, "": 0}


def cap_basis(ctype):
    t = (ctype or "").lower()
    if not t:
        return ""
    if "估算" in t:
        return "估算"
    if "规划" in t or "planned" in t or "设计" in t:
        return "规划容量"
    if "非 it" in t or "gross" in t:
        return "总电力"
    if "电网" in t or "utility" in t or "grid" in t:
        return "电网接入容量"
    if "it 负载" in t or "白空间" in t or t == "it_load":
        return "IT 负载"
    if "总电力" in t and "未区分" not in t:
        return "总电力"
    return "未区分"


def cap_defaults(src):
    """已有来源的默认年份与置信度（来源 id 前缀 -> 年份, 置信度）。"""
    p = (src or "").split(":")[0].split("(")[0]
    return {"ATLAS": ("", "中"), "ComputeAtlas": ("2025", "中"), "tedngai": ("2025", "中"), "philippemiron": ("", "中"),
            "JapanDCWatch": ("2025", "中"), "ORNAQ": ("2026", "中"), "Epoch": ("2026", "中"), "DCWMap": ("2026", "中"),
            "DCM": ("2026", "中")}.get(p, ("", "中"))


def put_cap(r, mw, ctype, basis, scope, year, conf, src):
    """官方来源写容量：字段为空，或新值口径/置信度更好时覆盖（覆盖前的值记入 dedup_note 之外的 capacity_type 说明）。"""
    if not mw or mw <= 0:
        return False
    if r["it_capacity_mw"] not in ("", None):
        ob = r.get("capacity_basis") or cap_basis(r["capacity_type"])
        oc = r.get("capacity_confidence") or cap_defaults(r["capacity_source"])[1]
        if (BASIS_RANK.get(basis, 0), CONF_RANK.get(conf, 0)) <= (BASIS_RANK.get(ob, 0), CONF_RANK.get(oc, 0)):
            return False
        stats["容量：官方值覆盖原值"] += 1
    r.update(it_capacity_mw=round(mw, 3), capacity_type=ctype, capacity_source=src, capacity_basis=basis,
             capacity_scope=scope, capacity_year=year, capacity_confidence=conf)
    return True   # 来源名在去重之后（8j）才加进 sources，避免影响去重打分中的“同源”判断


# ---------------------------------------------------------------- 1. ATLAS 底表
atlas = J("atlas_datacenters.json")
atlas_raw = J("atlas_datacenters_raw.json")
coord_count = Counter(tuple(x["city_coords"]) for x in atlas if x.get("city_coords"))


def atlas_coords(x):
    c = x.get("city_coords") or []
    if len(c) == 2:
        try:
            lat, lon = float(c[0]), float(c[1])
        except Exception:
            return None
        # ATLAS 新加坡城市中心点纬度符号写反（-1.3521 应为 1.3521）
        if lat < 0 and norm_txt(x.get("country")).lower() == "singapore":
            lat = -lat
        return lat, lon
    if x.get("latitude") and x.get("longitude"):
        return float(x["latitude"]), float(x["longitude"])
    return None


seen_ak = set()


def add_atlas(x, src):
    name = re.sub(r"<!--.*?-->", "", norm_txt(x.get("name")))
    addr = norm_txt(x.get("address"))
    if addr.lower().startswith("tbc"):
        addr = ""
    op = norm_txt(x.get("company"))
    ak = (op_norm(op).lower(), addr_key(addr) or name.lower())
    if ak in seen_ak:
        return None
    seen_ak.add(ak)
    r = new(name=name, operator=op_norm(op), operator_raw=op, address=addr, city=norm_txt(x.get("city")),
            admin1=norm_txt(x.get("state")), country_iso3=iso3(x.get("country")) or addr_country(addr), sources=[src],
            postcode=norm_txt(x.get("zip")), source_ids=[f"{src}#{x.get('_i', '')}"])
    c = atlas_coords(x)
    if c:
        prec = "城市中心点" if coord_count.get(tuple(x.get("city_coords") or []), 0) >= 3 else "未知精度"
        setf(r, "lat", round(c[0], 6), src, {"lon": round(c[1], 6), "coord_precision": prec})
        r["coord_source"] = src
    if x.get("capacity_mw"):
        setf(r, "it_capacity_mw", fnum(x["capacity_mw"]), src, {"capacity_type": "未区分（可能为总电力）"})
    if x.get("status"):
        setf(r, "status", STATUS_MAP.get(x["status"].lower(), x["status"]), src)
    return r


for _i, x in enumerate(atlas):
    x["_i"] = _i
    add_atlas(x, "ATLAS")
n_main = len(recs)
# 原始文件：补回被误删的设施（需有地址或坐标），并为已有记录补坐标
by_opname = defaultdict(list)
for r in recs:
    by_opname[(r["operator"].lower(), r["name"].lower())].append(r)
for _i, x in enumerate(atlas_raw):
    x["_i"] = _i
    c = atlas_coords(x)
    op = op_norm(x.get("company")).lower()
    nm = re.sub(r"<!--.*?-->", "", norm_txt(x.get("name"))).lower()
    hits = by_opname.get((op, nm), [])
    if len(hits) == 1 and c and not hits[0]["lat"]:
        h = hits[0]
        h["lat"], h["lon"], h["coord_source"], h["coord_precision"] = round(c[0], 6), round(c[1], 6), "ATLAS_raw", "未知精度"
        continue
    if not hits and (x.get("address") or c):
        add_atlas(x, "ATLAS_raw")
print("ATLAS main", n_main, "after raw", len(recs))

# ---------------------------------------------------------------- 匹配索引
def precise(r):
    return r["lat"] not in ("", None) and r["coord_precision"] not in ("城市中心点",)


def build_index():
    grid = defaultdict(list)
    byop = defaultdict(list)
    for r in recs:
        if precise(r):
            grid[(int(float(r["lat"]) * 20), int(float(r["lon"]) * 20))].append(r)
        byop[(r["country_iso3"], r["operator"].lower())].append(r)
    return grid, byop


def nearby(grid, lat, lon, km):
    gi, gj = int(lat * 20), int(lon * 20)
    out = []
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            for r in grid.get((gi + di, gj + dj), []):
                d = hav(lat, lon, float(r["lat"]), float(r["lon"]))
                if d <= km:
                    out.append((d, r))
    return sorted(out, key=lambda t: t[0])


def match(grid, byop, name, op, addr, iso, lat=None, lon=None):
    opn = op_norm(op).lower() if op else ""
    if lat is not None:
        for d, r in nearby(grid, lat, lon, 1.0):
            same_op = opn and r["operator"].lower() == opn
            nm = fuzz.token_set_ratio(name.lower(), r["name"].lower()) if name else 0
            if d < 0.15 or (same_op and d < 1.0) or (nm >= 85 and d < 0.5):
                return r
    if opn and iso:
        best, bs = None, 0
        for r in byop.get((iso, opn), []):
            s = max(fuzz.token_set_ratio(addr_key(addr), addr_key(r["address"])) if addr and r["address"] else 0,
                    fuzz.token_set_ratio(name.lower(), r["name"].lower()) if name and len(r["name"]) > 6 else 0)
            if s > bs:
                best, bs = r, s
        if bs >= 88:
            return best
    return None


stats = Counter()


def merge_source(items, src, to_fields, add_unmatched=True):
    grid, byop = build_index()
    for it in items:
        r = match(grid, byop, it.get("name", ""), it.get("operator", ""), it.get("address", ""), it.get("iso", ""),
                  it.get("lat"), it.get("lon"))
        if r is None:
            if not add_unmatched:
                stats[src + " 未匹配(未新增)"] += 1
                continue
            r = new(name=it.get("name", ""), operator=op_norm(it.get("operator", "")), operator_raw=it.get("operator", ""),
                    address=it.get("address", ""), city=it.get("city", ""), admin1=it.get("admin1", ""),
                    country_iso3=it.get("iso", ""), sources=[src])
            stats[src + " 新增"] += 1
        else:
            stats[src + " 匹配"] += 1
        sid = it.get("osm") or it.get("pid") or it.get("sid") or it.get("name") or ""
        r["source_ids"].add(f"{src}:{sid}")
        if it.get("postcode") and not r["postcode"]:
            r["postcode"] = norm_txt(it["postcode"])
        to_fields(r, it)


def put_coords(r, it, src, prec):
    if it.get("lat") is None:
        return
    if r["lat"] in ("", None) or r["coord_precision"] == "城市中心点" or (r["coord_precision"] == "未知精度" and prec in ("建筑轮廓", "建筑级")):
        r["lat"], r["lon"], r["coord_source"], r["coord_precision"] = round(it["lat"], 6), round(it["lon"], 6), src, prec
        r["sources"].add(src)


# ---------------------------------------------------------------- 2. OpenStreetMap 轮廓（精确坐标 + 面积）
osm_items = []
seen = set()
for reg in ["north_america", "europe_africa", "asia", "oceania", "south_america"]:
    for e in J(f"osm_{reg}.json")["elements"]:
        if (e["type"], e["id"]) in seen:
            continue
        seen.add((e["type"], e["id"]))
        tags = e.get("tags", {})
        try:
            if e["type"] == "way":
                poly = Polygon([(p["lon"], p["lat"]) for p in e["geometry"]])
            else:
                outers = [m for m in e.get("members", []) if m.get("role") == "outer" and m.get("geometry")]
                poly = max((Polygon([(p["lon"], p["lat"]) for p in m["geometry"]]) for m in outers), key=lambda p: p.area)
            area = abs(GEOD.geometry_area_perimeter(poly)[0])
            c = poly.representative_point()
        except Exception:
            b = e.get("bounds")
            if not b:
                continue
            area, c = None, Point((b["minlon"] + b["maxlon"]) / 2, (b["minlat"] + b["maxlat"]) / 2)
        is_bld = "building" in tags
        osm_items.append(dict(name=tags.get("name") or tags.get("name:en") or "", operator=tags.get("operator") or tags.get("owner") or "",
                              address=" ".join(filter(None, [tags.get("addr:housenumber"), tags.get("addr:street")])),
                              city=tags.get("addr:city", ""), postcode=tags.get("addr:postcode", ""), lat=c.y, lon=c.x, area=area, is_building=is_bld,
                              iso=iso3_from_point(c.y, c.x), osm=f"{e['type']}/{e['id']}"))


def osm_fields(r, it):
    put_coords(r, it, "OSM", "建筑轮廓")
    if not r["country_iso3"]:
        r["country_iso3"] = it["iso"]
    if it["area"]:
        if it["is_building"]:
            setf(r, "building_area_m2", round(it["area"]), "OSM:" + it["osm"], {"building_area_type": "建筑占地（轮廓）"})
        else:
            setf(r, "land_area_m2", round(it["area"]), "OSM:" + it["osm"])
    setf(r, "status", "运营中", "OSM（已建成并被测绘，推定）")


merge_source(osm_items, "OSM", osm_fields)

# ---------------------------------------------------------------- 2b. OSM 2026-09 导出（用户提供的“世界数据中心数据集2.zip”，ODbL）
# 先由 scripts/osm_extract_clean.py 清洗（keep 列）。旧快照已有的编号只补字段；新编号按“匹配补字段，匹配不到则新增”。
# 补充字段：楼层数、高度、建成日期、OSM 设施类别（hyperscale 等）、运营商 Wikidata 编号。
OSMX = os.path.join(RAW, "osm_extract_2026-09", "data_centers_clean.csv")
if os.path.exists(OSMX):
    by_osm = {}
    for r in recs:
        for t in r["source_ids"]:
            if t.startswith("OSM:"):
                by_osm[t[4:]] = r

    def osmx_extra(r, x):
        for f, v in (("building_levels", x["building_levels"]), ("height_m", x["height_m"]),
                     ("osm_start_date", x["start_date"]), ("operator_wikidata", x["operator_wikidata"]),
                     ("osm_facility_kind", "" if x["facility_kind"] == "unclassified" else x["facility_kind"])):
            if v and not r[f]:
                r[f] = v
        if not r["city"] and x["city"]:
            r["city"] = x["city"]
        if not r["postcode"] and x["postcode"]:
            r["postcode"] = x["postcode"]
        if not r["admin1"] and x["state"]:
            r["admin1"] = x["state"]

    osmx_items = []
    for x in csv.DictReader(open(OSMX, encoding="utf-8")):
        if x["keep"] != "1":
            stats["OSM2026 清洗剔除"] += 1
            continue
        key = f"{x['osm_type']}/{x['osm_id']}"
        if x["is_new_id"] == "0":
            if key in by_osm:
                osmx_extra(by_osm[key], x)
                stats["OSM2026 旧编号补字段"] += 1
            continue
        lat, lon = to_f(x["latitude"]), to_f(x["longitude"])
        approx = "approximate" in (x["name"] or "").lower()
        osmx_items.append(dict(name=x["name"] or x["name_en"], operator=x["operator"] or x["owner"],
                               address=" ".join(filter(None, [x["street"]])), city=x["city"], admin1=x["state"],
                               postcode=x["postcode"], lat=lat, lon=lon, iso=x["country_iso3"] or iso3_from_point(lat, lon),
                               osm=key, x=x, area=to_f(x["footprint_area_m2"]),
                               prec="近似" if approx else ("建筑轮廓" if x["osm_type"] != "node" else "建筑级")))

    def osmx_fields(r, it):
        put_coords(r, it, "OSM", it["prec"])
        if not r["country_iso3"]:
            r["country_iso3"] = it["iso"]
        if it["area"] and "building" in it["x"]["tagging_scheme"]:
            setf(r, "building_area_m2", round(it["area"]), "OSM:" + it["osm"], {"building_area_type": "建筑占地（轮廓）"})
        setf(r, "status", "运营中", "OSM（已建成并被测绘，推定）")
        osmx_extra(r, it["x"])

    merge_source(osmx_items, "OSM", osmx_fields)

# ---------------------------------------------------------------- 3. PeeringDB 设施
pdb = J("peeringdb_fac.json")
pdb = pdb.get("data", pdb)
pdb_items = [dict(name=x["name"], operator=x["org_name"], address=x.get("address1", ""), city=x.get("city", ""),
                  admin1=x.get("state", ""), iso=iso3(x.get("country")), lat=to_f(x.get("latitude")),
                  lon=to_f(x.get("longitude")), pid=x["id"], postcode=x.get("zipcode", "")) for x in pdb]
for it in pdb_items:
    if it["lat"] is None or it["lon"] is None:
        it["lat"] = it["lon"] = None


def pdb_fields(r, it):
    put_coords(r, it, "PeeringDB", "建筑级")
    setf(r, "status", "运营中", f"PeeringDB:fac/{it['pid']}（登记在册，推定）")


merge_source(pdb_items, "PeeringDB", pdb_fields)

# ---------------------------------------------------------------- 4. Compute Atlas（美国）
ca = J("compute_atlas.json")
ca = ca if isinstance(ca, list) else ca.get("facilities", ca.get("data", []))
ca_items = []
for x in ca:
    if x.get("facilityType") == "power_generation":
        continue
    loc = x.get("location") or {}
    cap = x.get("capacityMw") or {}
    if isinstance(cap, dict):
        capv = cap.get("operational") or cap.get("current") or cap.get("it") or cap.get("planned") or cap.get("total")
        capt = "运营容量" if (cap.get("operational") or cap.get("current")) else ("规划容量" if cap.get("planned") else "未区分")
    else:
        capv, capt = cap, "未区分"
    w = x.get("water") or {}
    ca_items.append(dict(name=x["name"], operator=x.get("operator", ""), city=loc.get("city", ""), admin1=loc.get("state", ""),
                         iso="USA", lat=loc.get("lat"), lon=loc.get("lon"), prec=loc.get("precision", ""),
                         cap=fnum(capv), capt=capt, acres=fnum(x.get("landAcres")), status=x.get("status", ""),
                         ai=x.get("aiClassification"), crypto=x.get("facilityType") == "crypto_mining",
                         cool=(w.get("coolingType") if isinstance(w, dict) else "") or "", cid=x["id"]))


def ca_fields(r, it):
    if it["lat"] is not None:
        put_coords(r, it, "ComputeAtlas", "建筑级" if it["prec"] in ("exact", "site", "parcel") else "近似")
    setf(r, "it_capacity_mw", it["cap"], "ComputeAtlas:" + it["cid"], {"capacity_type": it["capt"] + "（未区分 IT/总电力）"})
    if it["acres"]:
        setf(r, "land_area_m2", round(it["acres"] * 4046.86), "ComputeAtlas:" + it["cid"])
    st = STATUS_MAP.get(it["status"].lower())
    if st:
        r["status"], r["status_source"] = st, "ComputeAtlas"
    c = cooling_class(it["cool"])
    if c:
        setf(r, "cooling_type", c, "ComputeAtlas:" + it["cid"], {"cooling_raw": it["cool"]})
    if it["ai"] in ("confirmed", "likely"):
        if not r["facility_type"]:
            r["facility_type"], r["facility_type_basis"] = "AI相关", f"ComputeAtlas aiClassification={it['ai']}"


merge_source(ca_items, "ComputeAtlas", ca_fields)

# ---------------------------------------------------------------- 5. AI/超大规模园区（tedngai）
td = list(csv.DictReader(open(os.path.join(RAW, "tedngai_ai_campuses.csv"), encoding="utf-8")))
td_items = [dict(name=x["name"], operator=x["operator"], city=x["city"], admin1=x["state_province"], iso=iso3(x["country"]),
                 lat=to_f(x["latitude"]), lon=to_f(x["longitude"]), it=fnum(x["it_load_mw"]), pw=fnum(x["power_capacity_mw"]),
                 status=x["status"], url=x["source_url"]) for x in td]


def td_fields(r, it):
    put_coords(r, it, "tedngai", "近似")
    if it["it"]:
        if r["capacity_type"] and "IT" not in r["capacity_type"]:
            r["it_capacity_mw"] = ""
            r["capacity_type"] = ""
        setf(r, "it_capacity_mw", it["it"], "tedngai:" + it["url"], {"capacity_type": "IT 负载"})
    else:
        setf(r, "it_capacity_mw", it["pw"], "tedngai:" + it["url"], {"capacity_type": "总电力容量"})
    st = STATUS_MAP.get(it["status"].lower())
    if st:
        r["status"], r["status_source"] = st, "tedngai"
    r["facility_type"], r["facility_type_basis"] = "AI相关", "tedngai AI/超大规模园区清单"


merge_source(td_items, "tedngai", td_fields)

# ---------------------------------------------------------------- 6. philippemiron（冷却、面积）
pm = J("philippemiron.json")
pm = pm if isinstance(pm, list) else list(pm.values())[0]
pm_items = [dict(name=x["name"], operator=x["operator"], city=x["city"], admin1=x["state"], iso=iso3(x["country"]),
                 lat=float(x["lat"]), lon=float(x["lng"]), mw=fnum(x["powerCapacityMW"]), sqft=fnum(x["sqft"]),
                 cool=x.get("cooling", ""), status=x.get("status", ""), url=x.get("sourceUrl", "")) for x in pm]


def pm_fields(r, it):
    put_coords(r, it, "philippemiron", "近似")
    setf(r, "it_capacity_mw", it["mw"], "philippemiron:" + it["url"], {"capacity_type": "总电力容量（未区分）"})
    if it["sqft"]:
        setf(r, "building_area_m2", round(it["sqft"] * 0.092903), "philippemiron:" + it["url"], {"building_area_type": "总建筑面积"})
    c = cooling_class(it["cool"])
    if c:
        setf(r, "cooling_type", c, "philippemiron:" + it["url"], {"cooling_raw": it["cool"]})
    st = STATUS_MAP.get(it["status"].lower())
    if st and not r["status_source"].startswith(("ComputeAtlas", "tedngai")):
        r["status"], r["status_source"] = st, "philippemiron"


merge_source(pm_items, "philippemiron", pm_fields)

# ---------------------------------------------------------------- 7. Japan Data Center Watch
jp = J("japan_dc_watch.json")
jp = jp if isinstance(jp, list) else jp.get("data", jp.get("facilities", []))
jp_items = []
for x in jp:
    f = x["facility"]
    ops = x.get("operators") or []
    opn = ""
    if ops:
        o = ops[0]
        opn = (o.get("name_en") or o.get("name") or o.get("operator", {}).get("name_en", "")) if isinstance(o, dict) else str(o)
    if not opn:
        m = re.search(r"\(([^)]+)\)\s*$", f.get("canonical_name_en") or "")
        opn = m.group(1) if m else ""
    jp_items.append(dict(name=f.get("canonical_name_en") or f.get("canonical_name"), operator=opn, iso="JPN",
                         city=f.get("municipality", ""), admin1=f.get("prefecture", ""),
                         lat=f.get("latitude_public"), lon=f.get("longitude_public"), prec=f.get("coordinate_precision"),
                         mw=fnum(f.get("power_capacity_mw")), mwt=f.get("power_capacity_type") or "", floor=fnum(f.get("floor_area_m2")),
                         site=fnum(f.get("site_area_m2")), cool=f.get("cooling_type") or "", pue=fnum(f.get("pue")),
                         status=f.get("status") or "", slug=f.get("slug")))


def jp_fields(r, it):
    if it["lat"] is not None:
        put_coords(r, it, "JapanDCWatch", "建筑级" if it["prec"] in ("exact", "building", "parcel") else "近似")
    setf(r, "it_capacity_mw", it["mw"], "JapanDCWatch:" + it["slug"], {"capacity_type": "IT 负载" if it["mwt"] == "it_load" else (it["mwt"] or "未区分")})
    setf(r, "building_area_m2", it["floor"] and round(it["floor"]), "JapanDCWatch:" + it["slug"], {"building_area_type": "总建筑面积"})
    setf(r, "land_area_m2", it["site"] and round(it["site"]), "JapanDCWatch:" + it["slug"])
    c = cooling_class(it["cool"])
    if c:
        setf(r, "cooling_type", c, "JapanDCWatch:" + it["slug"], {"cooling_raw": it["cool"]})
    setf(r, "pue", it["pue"], "JapanDCWatch:" + it["slug"])
    st = STATUS_MAP.get(it["status"].lower())
    if st:
        r["status"], r["status_source"] = st, "JapanDCWatch"


merge_source(jp_items, "JapanDCWatch", jp_fields)

# ---------------------------------------------------------------- 8. Zer0 云区域/类型（只补类型，不新增 OSM 重复点；新增云区域）
z = J("zer0_datacenters.json")
z_items = [dict(name=x["name"], operator=x.get("operator") or "", iso=iso3(x.get("country") or ""), lat=x["lat"], lon=x["lng"],
                kind=x.get("record_kind"), typ=x.get("type"), st=x.get("status")) for x in z]


def z_fields(r, it):
    if it["typ"] in ("ai training", "hpc/supercomputer"):
        if not r["facility_type"]:
            r["facility_type"], r["facility_type_basis"] = "AI相关", f"Zer0 type={it['typ']}"
    elif it["kind"] == "cloud region" and not r["facility_type"]:
        r["facility_type"], r["facility_type_basis"] = "云计算相关", "Zer0 cloud region"
    st = STATUS_MAP.get((it["st"] or "").lower())
    if st and not r["status"]:
        r["status"], r["status_source"] = st, "Zer0"


merge_source([i for i in z_items if i["kind"] != "cloud region"], "Zer0", z_fields, add_unmatched=False)
merge_source([i for i in z_items if i["kind"] == "cloud region"], "Zer0_cloud_region", lambda r, it: (z_fields(r, it), put_coords(r, it, "Zer0", "近似（区域）")))



# ---------------------------------------------------------------- 8c. Google 园区级 PUE（2026Q2，官网）
gp = list(csv.DictReader(open(os.path.join(RAW, "google_pue_2026Q2.csv"), encoding="utf-8")))
GK = lambda s: re.sub(r"\(.*?\)|county|central|ohio", " ", (s or "").lower()).strip()
for row in gp:
    pue = fnum(row["ttm_pue"]) or fnum(row["quarterly_pue"])
    keys = {k for k in {GK(row["campus"]), row["city_or_county"].lower()} if k}
    hit = 0
    for r in recs:
        if r["operator"] != "Google" or r["country_iso3"] != row["country"]:
            continue
        hay = " ".join([r["name"], r["address"], r["city"]]).lower()
        if any(k in hay for k in keys):
            if setf(r, "pue", pue, "Google:" + row["period"] + (" TTM" if row["ttm_pue"] else " 季度") + "（园区级）"):
                hit += 1
    stats["Google PUE 匹配记录"] += hit
    if hit == 0:
        stats["Google PUE 未匹配园区"] += 1


# ---------------------------------------------------------------- 8d. 中国 2024 大型数据中心 POI（Science Data Bank, CC BY 4.0）
# Yang, Zhou, Niu (2026) doi:10.57760/sciencedb.32970 V4；1,005 点，无名称/运营商，有精确坐标 + 运营主体类型
CN_TYPE = {"Internet enterprise": "互联网企业", "Third-party IDC service provider": "第三方 IDC 服务商",
           "Telecom operator": "电信运营商", "Other types": "其他", "Government/State-owned enterprise dedicated": "政府/国企专用",
           "Technology attribute-specific": "技术属性专用（算力/超算等）", "Vertical industry-specific": "垂直行业专用",
           "Enterprise self-use (non-internet)": "企业自用（非互联网）", "Regional/Park supporting": "区域/园区配套"}
cn_path = os.path.join(RAW, "china_scidata_poi_2024.csv")
if os.path.exists(cn_path):
    grid, _ = build_index()
    seen_cn = set()
    for row in csv.DictReader(open(cn_path, encoding="utf-8")):
        if row["object_id"] in seen_cn:
            stats["SciData 中国 重复ID"] += 1
            continue
        seen_cn.add(row["object_id"])
        lat, lon = float(row["latitude"]), float(row["longitude"])
        cands = [(d, r) for d, r in nearby(grid, lat, lon, 0.3) if r["country_iso3"] in ("CHN", "")]
        if cands:
            r = cands[0][1]
            stats["SciData 中国 匹配"] += 1
            if r["coord_precision"] not in ("建筑轮廓",):
                r["lat"], r["lon"], r["coord_source"], r["coord_precision"] = lat, lon, "SciData_CN2024", "建筑级"
        else:
            r = new(city=row["city"], admin1=row["province"], country_iso3="CHN", sources=["SciData_CN2024"])
            r["lat"], r["lon"], r["coord_source"], r["coord_precision"] = lat, lon, "SciData_CN2024", "建筑级"
            stats["SciData 中国 新增"] += 1
        r["sources"].add("SciData_CN2024")
        r["source_ids"].add("SciData_CN2024:" + row["object_id"])
        cat = CN_TYPE.get(row["type"], row["type"])
        if not r["operator_category"]:
            r["operator_category"] = cat
        if not r["admin1"]:
            r["admin1"] = row["province"]
        if not r["status"]:
            r["status"], r["status_source"] = "运营中", "SciData_CN2024（2024 年 POI，推定）"
        if row["type"] == "Internet enterprise" and not r["facility_type"]:
            r["facility_type"], r["facility_type_basis"] = "云计算相关", "SciData 运营主体=互联网企业"

# 8d-2. 同一 SciData POI 的完整版（2026-12-08 用户提供，同 1,004 个 Object-ID、坐标一致），多出气候/海拔字段：
#   temp_C（年均气温 ℃）、precip_mm（降水，原文单位 mm，数值量级为日均）、elevation_m（海拔）、climate_zone_CN（气候区）。
#   只给含 SciData 来源 id 的记录补这几个字段；多个 POI 合到同一记录时取 id 排序第一个。
cl_path = os.path.join(RAW, "china_scidata_poi_2024_climate.csv")
if os.path.exists(cl_path):
    CL = {row["Object-ID"]: row for row in csv.DictReader(open(cl_path, encoding="utf-8-sig"))}
    for r in recs:
        ids = sorted(x.split(":", 1)[1] for x in r["source_ids"] if x.startswith("SciData_CN2024:"))
        row = next((CL[x] for x in ids if x in CL), None)
        if row is None:
            continue
        r["climate_temp_c"] = round(float(row["temp_C"]), 2) if row["temp_C"] else ""
        r["climate_precip_mm"] = round(float(row["precip_mm"]), 3) if row["precip_mm"] else ""
        r["elevation_m"] = row["elevation_m"]
        z = row["climate_zone_CN"].strip().replace("鈥揟", "–T").lower()  # 原文件有一处 GBK 乱码与大小写不统一
        r["climate_zone"] = {"subtropical monsoon": "subtropical monsoon climate"}.get(z, z)
        r["climate_source"] = "SciData_CN2024:" + row["Object-ID"]
        stats["SciData 中国 气候字段补充"] += 1

# ---------------------------------------------------------------- 8h. OpenGridWorks 数据中心图层（2026-12-09，用户持书面许可）
# 由内置浏览器读取 opengridworks.com 地图已加载的图层要素导出（scripts/ogw_export_snippet.js 同法）。三个图层：
#   ORNAQ 欧洲数据中心（1,093：运营商、状态、IT/总电力 MW、PUE、面积、用地、类型）
#   Epoch AI 园区（96，CC BY 4.0：当前/规划 IT MW、owner、users）
#   OpenGridWorks Megaprojects（349，只有坐标）
# 放在 DCWMap 之前，使 ORNAQ 的 IT 负载 MW 优先于 DCWMap 的总电力。
OGW = os.path.join(RAW, "opengridworks_2026-12-09")
if os.path.isdir(OGW):
    def _rows(f):
        return list(csv.DictReader(open(os.path.join(OGW, f), encoding="utf-8-sig")))

    ORNAQ_TYPE = {"hyperscaler": "云计算相关", "ai_neocloud": "AI相关"}
    ORNAQ_BASIS = {"it": "IT 负载", "white": "白空间电力（ORNAQ 口径）", "gross": "总电力（ORNAQ 口径）",
                   "gross_derived": "总电力推算（ORNAQ 口径）", "grid": "电网接入容量（ORNAQ 口径）",
                   "buildings": "建筑合计（ORNAQ 口径）", "design": "设计容量（ORNAQ 口径）",
                   "design_floor": "设计容量（ORNAQ 口径）", "unknown": "口径未注明（ORNAQ）"}
    orn_items = []
    for x in _rows("ogw_ornaq_europe_2026-11-25.csv"):
        lat, lon = to_f(x["_lat"]), to_f(x["_lon"])
        orn_items.append(dict(name=x["name"], operator=x["reported_operator"] or x["operator"], address=x["address"],
                              iso=iso3(x["country"]) or (iso3_from_point(lat, lon) if lat is not None else ""),
                              lat=lat, lon=lon, sid=x["id"], x=x,
                              prec="建筑级" if x["coordinate_precision"] in ("address", "exact", "building") else "近似"))

    def orn_fields(r, x_it):
        x, src = x_it["x"], f"ORNAQ(OGW):{x_it['sid']}"
        put_coords(r, x_it, "ORNAQ", x_it["prec"])
        if fnum(x["published_mw"]):
            setf(r, "it_capacity_mw", fnum(x["published_mw"]), src, {"capacity_type": ORNAQ_BASIS.get(x["display_basis"], "口径未注明（ORNAQ）")})
        elif fnum(x["it_design_mw"]):
            setf(r, "it_capacity_mw", fnum(x["it_design_mw"]), src, {"capacity_type": "IT 负载"})
        elif fnum(x["estimated_capacity_mw"]):
            setf(r, "it_capacity_mw", fnum(x["estimated_capacity_mw"]), src, {"capacity_type": "估算（ORNAQ：" + (x["estimate_method"] or "") + "）"})
        if fnum(x["pue"]):
            setf(r, "pue", fnum(x["pue"]), src)
        if fnum(x["space_m2"]):
            setf(r, "building_area_m2", fnum(x["space_m2"]), src, {"building_area_type": "设施面积（ORNAQ）"})
        elif fnum(x["it_space_m2"]):
            setf(r, "building_area_m2", fnum(x["it_space_m2"]), src, {"building_area_type": "白空间（IT 面积，ORNAQ）"})
        if fnum(x["land_ha"]):
            setf(r, "land_area_m2", round(fnum(x["land_ha"]) * 10000), src)
        st = {"operational": "运营中", "partially_operational": "部分运营"}.get(x["status"])
        if st:
            setf(r, "status", st, src)
        ft = ORNAQ_TYPE.get(x["facility_type"]) or ("AI相关" if x["ai_facility"] == "true" else "")
        if ft and not r["facility_type"]:
            r["facility_type"], r["facility_type_basis"] = ft, f"ORNAQ facility_type={x['facility_type']}"
        r["sources"].add("ORNAQ")

    merge_source(orn_items, "ORNAQ", orn_fields)

    ep_items = []
    for x in _rows("ogw_epoch_2026-11-25.csv"):
        lat, lon = to_f(x["_lat"]), to_f(x["_lon"])
        ep_items.append(dict(name=x["title"] or x["epoch_handle"], operator=x["owner"], address=x["address"], city=x["city"],
                             admin1=x["state_province"], iso=iso3(x["country"]) or (iso3_from_point(lat, lon) if lat is not None else ""),
                             lat=lat, lon=lon, sid=x["epoch_handle"], x=x))

    def ep_fields(r, it):
        x, src = it["x"], f"Epoch(OGW):{it['sid']}"
        put_coords(r, it, "Epoch", "建筑级")
        cur, plan = fnum(x["current_power_mw"]), fnum(x["planned_power_mw"])
        if cur:
            setf(r, "it_capacity_mw", cur, src, {"capacity_type": "IT 负载"})
        elif plan:
            setf(r, "it_capacity_mw", plan, src, {"capacity_type": "规划 IT 负载（Epoch）"})
        setf(r, "status", "运营中" if cur else "在建/规划中", src + "（当前 IT 电力推定）")
        if not r["facility_type"] or r["facility_type_basis"].startswith("默认"):
            r["facility_type"], r["facility_type_basis"] = "AI相关", "Epoch AI Data Centers"
        r["sources"].add("Epoch")

    merge_source(ep_items, "Epoch", ep_fields)

    mg_items = []
    for x in _rows("ogw_megaprojects_2026-05-04.csv"):
        lat, lon = to_f(x["_lat"]), to_f(x["_lon"])
        if lat is None:
            continue
        mg_items.append(dict(name="", operator="", iso=iso3_from_point(lat, lon), lat=lat, lon=lon, sid=x["entry_id"]))

    def mg_fields(r, it):
        put_coords(r, it, "OGW_Mega", "近似")
        if not r["name"]:
            r["name"] = "Datacenter Megaproject (OpenGridWorks)"
        r["sources"].add("OGW_Mega")

    merge_source(mg_items, "OGW_Mega", mg_fields)

# ---------------------------------------------------------------- 8e. Data Centers World Map（map.datacente.rs，DCWMap/ColoResearch）
# 2026-12-07 经用户电脑从地图公开接口 /api/geo/world 下载一次（用户决定采集并自担风险；站点条款链接失效，无法核实）。
# 字段：名称、公司、国家、坐标、gross_max_power（kW，总电力）、m2（白空间）、投产时间、IXP/网络/云/CDN/光纤列表、认证。
dcw_path = os.path.join(RAW, "datacenters_rs_2026-12-07", "world.json")
if os.path.exists(dcw_path):
    import datetime as _dt
    _dcw = json.load(open(dcw_path, encoding="utf-8"))["features"]
    _ck = Counter((round(float(f["geometry"]["coordinates"][0]), 4), round(float(f["geometry"]["coordinates"][1]), 4)) for f in _dcw)
    now_ms = _dt.datetime(2026, 12, 7).timestamp() * 1000
    dcw_items = []
    for f in _dcw:
        p = f["properties"]
        lon, lat = float(f["geometry"]["coordinates"][0]), float(f["geometry"]["coordinates"][1])
        if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
            lat = lon = None
        shared = lat is not None and _ck[(round(lon, 4), round(lat, 4))] >= 2
        iso = iso3(p.get("country") or "") or (iso3_from_point(lat, lon) if lat is not None else "")
        dcw_items.append(dict(name=norm_txt(p.get("name")), operator=norm_txt(p.get("company_name")), iso=iso,
                              lat=lat, lon=lon, sid=p["id"], prec="城市中心点" if shared else "建筑级",
                              power=fnum(p.get("gross_max_power")), m2=fnum(p.get("m2")),
                              rfs=fnum(p.get("readyForService")) or fnum(p.get("construction_date"))))

    def dcw_fields(r, it):
        src = f"DCWMap:{it['sid']}"
        put_coords(r, it, "DCWMap", it["prec"])
        if it["power"] and it["power"] > 0:
            setf(r, "it_capacity_mw", round(it["power"] / 1000, 3), src, {"capacity_type": "总电力（gross max power，非 IT 负载）"})
        if it["m2"] and it["m2"] > 0:
            setf(r, "building_area_m2", it["m2"], src, {"building_area_type": "白空间（机房面积）"})
        if it["rfs"]:
            setf(r, "status", "运营中" if it["rfs"] <= now_ms else "在建/规划中", src + "（投产日期推定）")
        r["sources"].add("DCWMap")

    merge_source(dcw_items, "DCWMap", dcw_fields)

# ---------------------------------------------------------------- 8f. Data Center Map（datacentermap.com 公开设施页）
# 用户在自己电脑上用 scripts/dcm_scraper.py 低频抓取（用户自担条款风险），把 dcm_facilities.csv 放到
# raw/datacentermap_<日期>/ 下即可；有多份时取日期最新的一份。没有文件时本步跳过。
# 园区（Campus）且有子楼的记录只是楼的汇总，跳过，避免与子楼重复；园区子楼关系见 dcm_relations.csv。
import glob as _glob
_dcm_files = sorted(_glob.glob(os.path.join(RAW, "datacentermap_*", "dcm_facilities.csv")))
if _dcm_files:
    dcm_items = []
    for row in csv.DictReader(open(_dcm_files[-1], encoding="utf-8-sig")):
        if row["listing_type"] == "Campus" and int(float(row["n_children"] or 0)) > 0:
            stats["DCM 园区汇总记录（跳过）"] += 1
            continue
        lat, lon = to_f(row["lat"]), to_f(row["lon"])
        if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
            lat = lon = None
        addr = ", ".join(x for x in (row["address"], row["address_details"]) if x)
        dcm_items.append(dict(name=norm_txt(row["name"]), operator=norm_txt(row["operator"]), address=norm_txt(addr),
                              city=row["city"], admin1=row["admin1"], postcode=row["postcode"],
                              iso=iso3(row["country"]) or (iso3_from_point(lat, lon) if lat is not None else ""),
                              lat=lat, lon=lon, sid=row["dcm_id"], row=row))

    def dcm_fields(r, it):
        row, src = it["row"], f"DCM:{it['sid']}"
        put_coords(r, it, "DCM", "建筑级")
        if fnum(row["it_capacity_mw"]):
            if setf(r, "it_capacity_mw", fnum(row["it_capacity_mw"]), src, {"capacity_type": row["capacity_type"]}):
                r["capacity_source"] = src
        if fnum(row["building_area_m2"]):
            if setf(r, "building_area_m2", fnum(row["building_area_m2"]), src, {"building_area_type": row["building_area_type"]}):
                r["building_area_source"] = src
        if row["status"]:
            setf(r, "status", row["status"], src + "（stage 推定）")
        if fnum(row["pue"]):
            setf(r, "pue", fnum(row["pue"]), src)
        if row["cooling_raw"]:
            c = cooling_class(row["cooling_raw"])
            if c:
                setf(r, "cooling_type", c, src, {"cooling_raw": row["cooling_raw"]})
        if row["facility_type"] and row["facility_type"] != "普通" and not r["facility_type"]:
            r["facility_type"], r["facility_type_basis"] = row["facility_type"], row["facility_type_basis"]
        r["sources"].add("DCM")

    merge_source(dcm_items, "DCM", dcm_fields)
    print("DCM 文件:", os.path.relpath(_dcm_files[-1], RAW))

# ---------------------------------------------------------------- 8i. 官方容量来源（2026-12-09）
# (1) 德国联邦《数据中心能效登记》公开年报（rechenzentrumsregister.bund.de，EnEfG §13/§14，最新一期，推定 2025 报告年）：
#     323 座 ≥300 kW 数据中心的 NAL-IT（IT 额定接入功率，非冗余）、NAL-RZ（数据中心总额定接入功率）、PUE、年耗电。
#     经内置浏览器翻页读取表格（Allgemein + Energieverbrauch 两页签），存 raw/rzreg_de_<日期>/rzreg_annual_reports.csv。
#     匹配：同邮编的德国记录中，名称/编号相近者优先；否则同邮编且运营商相近。多座登记设施落到同一条园区记录时，NAL-IT 求和，口径标“园区合计”。
#     匹配不到的作为新记录加入（地址=邮编，坐标由 8g 地理编码补）。
# (2) 运营商官方披露 raw/capacity_disclosures_<日期>/capacity_disclosures.csv（人工整理：季度报告、官网设施页）：
#     运营商正则（匹配 operator 或 name）+ 站点正则（匹配 name/address/city）+ 国家。园区级数值复制到园区内每条记录。
# 官方值在“口径更好或置信度更高”时覆盖已有值（put_cap）。放在所有来源之后、地理编码和去重之前，新增记录排在最后，不打乱已有 dc_id。
def _latest(pattern):
    fs = sorted(_glob.glob(os.path.join(RAW, pattern)))
    return fs[-1] if fs else None


def _pc(r):
    if r["postcode"]:
        return re.sub(r"\s", "", r["postcode"])[:5]
    m = re.search(r"\b(\d{5})\b", r["address"] or "")
    return m.group(1) if m else ""


def _opkey(s):
    s = norm_txt(s or "").lower()
    s = re.sub(r"\b(gmbh|ag|se|kg|co|ohg|mbh|e\.?v\.?|ggmbh|b\.?v\.?|ltd|inc|group|holding|deutschland|germany|data ?cent(er|re)s?|technology|services?|&)\b", " ", s)
    return re.sub(r"[^a-z0-9äöüß ]", " ", s).split()


for r in recs:
    r["_cap0"] = (r["it_capacity_mw"], r["capacity_type"], r["pue"], r["pue_source"])
_rz = _latest("rzreg_de_*/rzreg_annual_reports.csv")
if _rz:
    rz_year = "2025（推定，登记网站最新一期）"
    by_pc = defaultdict(list)
    de_recs = [r for r in recs if r["country_iso3"] == "DEU"]
    for r in recs:
        if r["country_iso3"] == "DEU":
            pc = _pc(r)
            if pc:
                by_pc[pc].append(r)
    assign = defaultdict(list)   # id(rec) -> [(rz_row, specific)]
    rec_of = {}
    rz_new = []
    for x in csv.DictReader(open(_rz, encoding="utf-8")):
        cands = by_pc.get(x["plz"], [])
        nm = x["name"].lower()
        code = re.findall(r"\b[A-Za-z]{2,4}\d{1,2}(?:-DC\d+)?\b", x["name"])
        spec = []
        for r in cands:
            rn = (r["name"] or "").lower()
            s = fuzz.token_set_ratio(nm, rn) if rn else 0
            if s >= 90 or (code and any(re.search(rf"\b{re.escape(c.lower())}\b", rn) for c in code)):
                spec.append(r)
        if not spec and code:
            ok0 = set(_opkey(x["betreiber"])) | set(_opkey(x["eigentuemer"]))
            spec = [r for r in de_recs if ok0 & set(_opkey(r["operator"]) + _opkey(r["name"]))
                    and any(re.search(rf"\b{re.escape(c.lower())}\b", ((r["name"] or "") + " " + (r["address"] or "")).lower()) for c in code)]
        if spec:
            for r in spec:
                assign[id(r)].append((x, True)); rec_of[id(r)] = r
            continue
        ok = set(_opkey(x["betreiber"])) | set(_opkey(x["eigentuemer"]))
        opm = [r for r in cands if ok & set(_opkey(r["operator"]) + _opkey(r["operator_raw"]) + _opkey(r["name"]))]
        if opm:
            r = opm[0]
            assign[id(r)].append((x, False)); rec_of[id(r)] = r
        else:
            rz_new.append(x)

    def rz_apply(r, rows):
        spec = [x for x, sp in rows if sp]
        use = spec if spec else [x for x, _ in rows]
        it = [fnum(x["nal_it_kw"]) for x in use if fnum(x["nal_it_kw"]) and fnum(x["nal_it_kw"]) >= 10]
        tot = [fnum(x["nal_rz_kw"]) for x in use if fnum(x["nal_rz_kw"]) and fnum(x["nal_rz_kw"]) >= 10]
        ids = ";".join(f"{x['betreiber']}/{x['name']}" for x in use)
        n = len(use)
        scope = "单栋/单站" if n == 1 else f"园区合计（登记 {n} 座求和）"
        src = f"RZReg:{use[0]['plz']}:{use[0]['name']}" + (f" 等{n}座" if n > 1 else "")
        if it and len(it) == n:
            put_cap(r, sum(it) / 1000, "IT 额定接入功率（NAL-IT，德国数据中心登记）", "IT 负载", scope, rz_year, "高", src)
        elif tot and len(tot) == n:
            put_cap(r, sum(tot) / 1000, "数据中心总额定接入功率（NAL-RZ，德国数据中心登记）", "总电力", scope, rz_year, "高", src)
        p = [fnum(x["pue"]) for x in use if fnum(x["pue"]) and 1.0 <= fnum(x["pue"]) <= 3.0]
        if len(p) == 1 and r["pue"] in ("", None):
            r["pue"], r["pue_source"] = p[0], src
        # 不写 sources/source_ids：去重打分和复核键依赖它们；sources 在 8j 补

    for k, rows in assign.items():
        rz_apply(rec_of[k], rows)
    stats["RZReg 匹配到已有记录"] = len(assign)
    for x in rz_new:
        r = new(name=x["name"], operator=op_norm(x["betreiber"]), operator_raw=x["betreiber"], address=f"{x['plz']}, Germany",
                postcode=x["plz"], country_iso3="DEU", sources=["RZReg"], source_ids=[f"RZReg:{x['plz']}:{x['name']}"])
        rz_apply(r, [(x, True)])
        stats["RZReg 新增"] += 1

_cd = _latest("capacity_disclosures_*/capacity_disclosures.csv")
if _cd:
    for x in csv.DictReader(open(_cd, encoding="utf-8")):
        opre, sre = re.compile(x["operator_regex"], re.I), re.compile(x["site_regex"], re.I)
        hit = [r for r in recs if r["country_iso3"] == x["country_iso3"]
               and (opre.search(r["operator"] or "") or opre.search(r["operator_raw"] or "") or opre.search(r["name"] or ""))
               and (sre.search(r["name"] or "") or sre.search(r["address"] or "") or
                    (x["capacity_scope"] == "园区合计" and sre.search(r["city"] or "")))]
        stats["官方披露条目 " + ("匹配" if hit else "未匹配")] += 1
        for r in hit:
            put_cap(r, fnum(x["mw"]), x["capacity_type_detail"], x["capacity_basis"], x["capacity_scope"], x["year"],
                    x["confidence"], f"OperatorDisclosure:{x['disclosure_id']} {x['operator']} {x['site_label']}")
        stats["官方披露写入记录"] += len(hit)

# ---------------------------------------------------------------- 8g. 地址地理编码（补无坐标记录）
# 对“无坐标但有地址/城市”的记录，以及只有城市中心点坐标但地址含门牌号的记录生成查询串，
# 写出 output/geocode_candidates.csv；scripts/geocode.py 在能联网的电脑上用 US Census（美国）
# 和 Nominatim（其他国家，1 次/秒）编码，结果存 raw/geocode_<日期>/geocode_results.csv（可有多份，按日期先后叠加）。
# 本步按查询串回填坐标：门牌级 → “建筑级（地址编码）”；街道级 → “近似（地址编码）”；区域/城市级只用于无坐标记录。
# 编码点落在别的国家时丢弃。
GEO_BLD, GEO_APPROX = "建筑级（地址编码）", "近似（地址编码）"
GEO_LEVEL_PREC = {"building": GEO_BLD, "street": GEO_APPROX, "area": "近似（区域）", "city": "城市中心点"}


def geo_query(r):
    addr = norm_txt(r["address"])
    parts = [addr] if addr else []
    low = addr.lower()
    for w in (r["city"], r["admin1"], r["postcode"]):
        w = norm_txt(w)
        if w and w.lower() not in low:
            parts.append(w)
            low += " " + w.lower()
    try:
        cname = pycountry.countries.get(alpha_3=r["country_iso3"]).name
    except Exception:
        cname = ""
    if cname and cname.lower() not in low:
        parts.append(cname)
    q = ", ".join(parts)
    return q, (r["country_iso3"] + "|" + re.sub(r"\s+", " ", q.lower())).strip()


geo_cand = []
for r in recs:
    if not r["country_iso3"] or not (r["address"] or r["city"]):
        continue
    if r["lat"] in ("", None):
        why = "无坐标"
    elif r["coord_precision"] == "城市中心点" and re.search(r"\d", r["address"] or ""):
        why = "城市中心点→门牌"
    else:
        continue
    q, k = geo_query(r)
    geo_cand.append((r, k, q, why))
geo_res = {}
for d in sorted(x for x in os.listdir(RAW) if x.startswith("geocode_")):
    f = os.path.join(RAW, d, "geocode_results.csv")
    if os.path.exists(f):
        with open(f, encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                if row.get("lat") not in ("", None) and row.get("level") in GEO_LEVEL_PREC:
                    geo_res[row["key"]] = row
with open(os.path.join(OUT, "geocode_candidates.csv"), "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh)
    w.writerow(["key", "query", "country_iso3", "country_iso2", "address", "city", "admin1", "postcode", "reason", "dc_count"])
    kc = Counter(k for _, k, _, _ in geo_cand)
    seen_k = set()
    for r, k, q, why in geo_cand:
        if k in seen_k:
            continue
        seen_k.add(k)
        try:
            iso2 = pycountry.countries.get(alpha_3=r["country_iso3"]).alpha_2
        except Exception:
            iso2 = ""
        w.writerow([k, q, r["country_iso3"], iso2, r["address"], r["city"], r["admin1"], r["postcode"], why, kc[k]])
stats["地理编码候选（记录）"] = len(geo_cand)
for r, k, q, why in geo_cand:
    g = geo_res.get(k)
    if not g:
        stats["地理编码：无结果"] += 1
        continue
    lat, lon = float(g["lat"]), float(g["lon"])
    if iso3_from_point(lat, lon) not in ("", None, r["country_iso3"]):
        stats["地理编码：落在他国，丢弃"] += 1
        continue
    prec = GEO_LEVEL_PREC[g["level"]]
    if why != "无坐标" and prec not in (GEO_BLD, GEO_APPROX):
        stats["地理编码：未优于城市中心点"] += 1
        continue
    src = "Geocode:" + g["provider"]
    r["lat"], r["lon"], r["coord_precision"], r["coord_source"] = round(lat, 6), round(lon, 6), prec, src
    r["sources"].add(src)
    stats[f"地理编码：{why}→{prec}"] += 1

# ---------------------------------------------------------------- 8f-2. Data Center Map 导出表（用户 2026-12-09 提供，美国 4,949 栋）
# 用户提供 datacentermap.com 导出表 data_centers_full.csv（亚特兰大 30 行 + 美国 5,003 行，用户自担条款风险）。
# 由 scripts/dcm_upload_convert.py 转为 raw/datacentermap_upload_<日期>/dcm_upload_facilities.csv（原始数据不进公开仓库）。
# 放在 8g 地理编码之后，这样主表已有尽量多的坐标，可按位置判断“分拆”。
# 合并规则（2026-12-09 用户：“特别近的视为主表的分拆，主表信息较全就以主表为准；分拆能让数据更有效就按分拆”）：
#   1) 同一设施：距离 < 100 m，或门牌+街道相同且 < 1 km，或名称相似（≥85）且 < 500 m → 补主表空字段（主表优先）。
#   2) 分拆楼：距离 < 300 m，或 < 1 km 且名称相似（≥60）/ 名称含主表运营商 → 视为主表园区的一栋，并入主表补空字段。
#      例外（按分拆单独成行）：
#      a. 两边运营商都已知且明显不同（不同公司，对服务对象分析是不同的主体）；
#      b. 该楼自带 MW，而主表这条已经从同园区的另一栋 DCM 楼拿到 MW（再并入会丢掉这栋的容量）。
#         主表自身已有 MW（来自其他来源）时不分拆，以主表为准。
#   3) 其余 → 新增设施。
#   坐标：主表为城市中心点/近似/未知精度时，用 DCM 楼坐标替换（“建筑级”）。
#   园区汇总行（有子楼）跳过。容量口径见 capacity_type；简介文本抽出的 MW 置信度“低”。
_dcmu_files = sorted(_glob.glob(os.path.join(RAW, "datacentermap_upload_*", "dcm_upload_facilities.csv")))
if _dcmu_files:
    COARSE = ("", None, "城市中心点", "近似", "近似（地址编码）", "近似（区域）", "未知精度")
    ugrid = defaultdict(list)
    uaddr = defaultdict(list)

    def _ukey(a):
        t = re.sub(r"[^a-z0-9 ]", " ", norm_txt(a).lower()).split()
        ab = {"street": "st", "drive": "dr", "parkway": "pkwy", "avenue": "ave", "road": "rd", "boulevard": "blvd",
              "lane": "ln", "north": "n", "south": "s", "east": "e", "west": "w", "highway": "hwy", "court": "ct", "place": "pl"}
        t = [ab.get(w, w) for w in t]
        return (t[0] + " " + t[1]) if len(t) > 1 and t[0].isdigit() else ""

    def _uadd(r):
        if r["lat"] not in ("", None):
            ugrid[(int(float(r["lat"]) * 50), int(float(r["lon"]) * 50))].append(r)
        k = _ukey(r["address"])
        if k:
            uaddr[(r["country_iso3"], k)].append(r)

    for r in recs:
        _uadd(r)

    def _unear(lat, lon, km):
        gi, gj = int(lat * 50), int(lon * 50)
        res = []
        for di in range(-1, 2):
            for dj in range(-2, 3):
                for r in ugrid.get((gi + di, gj + dj), []):
                    d = hav(lat, lon, float(r["lat"]), float(r["lon"]))
                    if d <= km:
                        res.append((d, r))
        return sorted(res, key=lambda t: t[0])

    def _op_in_name(op, name):
        k = op_key(op)
        return len(k) >= 3 and re.search(r"\b" + re.escape(k) + r"\b", op_key(name)) is not None

    def _ops_differ(dop, r):
        if not dop or not r["operator"]:
            return False
        a, b = op_norm(dop).lower(), r["operator"].lower()
        return a != b and fuzz.token_set_ratio(op_key(a), op_key(b)) < 80 and not _op_in_name(r["operator"], dop)

    dcm_mw_from = {}   # dc_id -> DCM id 已给这条主表记录提供 MW
    n_new = Counter()
    for row in csv.DictReader(open(_dcmu_files[-1], encoding="utf-8")):
        if row["listing_type"] == "Campus" and int(float(row["n_children"] or 0)) > 0:
            stats["DCM导出：园区汇总行（跳过）"] += 1
            continue
        lat, lon = to_f(row["lat"]), to_f(row["lon"])
        if lat is None or lon is None or (lat == 0 and lon == 0):
            lat = lon = None
        iso = iso3(row["country"]) or ""
        name, dop = norm_txt(row["name"]), norm_txt(row["operator"])
        near = _unear(lat, lon, 1.0) if lat is not None else []
        ak = _ukey(row["address"])
        hit, kind = None, ""
        for d, r in near:
            nm = fuzz.token_set_ratio(name.lower(), r["name"].lower()) if name and r["name"] else 0
            if d < 0.1 or (ak and ak == _ukey(r["address"])) or (nm >= 85 and d < 0.5):
                hit, kind = r, "同一设施"
                break
        if hit is None and ak:
            for r in uaddr.get((iso, ak), []):
                if r["lat"] in ("", None) or r["coord_precision"] in COARSE:
                    if not r["city"] or not row["city"] or r["city"].lower() == row["city"].lower():
                        hit, kind = r, "同一设施"
                        break
        if hit is None:
            for d, r in near:
                nm = fuzz.token_set_ratio(name.lower(), r["name"].lower()) if name and r["name"] else 0
                if d < 0.3 or nm >= 60 or (r["operator"] and _op_in_name(r["operator"], name)) or \
                        (dop and r["operator"] and op_norm(dop).lower() == r["operator"].lower()):
                    hit, kind = r, "分拆楼"
                    break
        mw = fnum(row["it_capacity_mw"])
        if hit is not None and _ops_differ(dop, hit):
            hit, why_new = None, "运营商不同，按分拆单独成行"
        elif hit is not None and mw and hit["dc_id"] in dcm_mw_from and dcm_mw_from[hit["dc_id"]] != row["dcm_id"]:
            parent_id, hit, why_new = hit["dc_id"], None, "自带 MW，按分拆单独成行"
        else:
            why_new = "附近 1 km 无主表记录" if not near else "附近有主表记录但不像同一园区"
        src = f"DCM:{row['dcm_id']}"
        if hit is None:
            r = new(name=name, operator=op_norm(dop) if dop else "", operator_raw=dop, address=norm_txt(row["address"]),
                    city=row["city"], admin1=row["admin1"], country_iso3=iso, sources=["DCM"])
            r["dedup_note"] = "DCM 导出：" + why_new + (f"（同园区主表记录 {parent_id}）" if why_new.startswith("自带") else "")
            n_new[why_new] += 1
            stats["DCM导出：新增（" + why_new + "）"] += 1
            _uadd_later = True
        else:
            r = hit
            stats["DCM导出：并入主表（" + kind + "）"] += 1
            _uadd_later = False
        r["source_ids"].add(src)
        if lat is not None and r["coord_precision"] in COARSE:
            if r["lat"] not in ("", None) and hit is not None:
                stats["DCM导出：粗坐标替换为楼坐标"] += 1
            r["lat"], r["lon"], r["coord_source"], r["coord_precision"] = round(lat, 6), round(lon, 6), "DCM", "建筑级"
            r["sources"].add("DCM")
        if row["postcode"] and not r["postcode"]:
            r["postcode"] = norm_txt(row["postcode"])
        if name and (not r["name"] or r["name"] == "Datacenter Megaproject (OpenGridWorks)"):
            r["name"] = name
        for f in ("city", "admin1"):
            if row[f] and not r[f]:
                r[f] = row[f]
        if dop and not r["operator"]:
            r["operator"], r["operator_raw"] = op_norm(dop), dop
        if mw and r["it_capacity_mw"] in ("", None):
            r.update(it_capacity_mw=round(mw, 3), capacity_type=row["capacity_type"], capacity_source=src,
                     capacity_year="2026", capacity_confidence=row["capacity_confidence"] or "中",
                     capacity_scope="来源未注明（可能为园区合计）" if row["capacity_confidence"] == "低" else "单栋/单站（来源未注明）")
            r["sources"].add("DCM")
            dcm_mw_from[r["dc_id"]] = row["dcm_id"]
            stats["DCM导出：补 MW" + ("（文本抽取）" if row["capacity_confidence"] == "低" else "")] += 1
        if fnum(row["building_area_m2"]):
            setf(r, "building_area_m2", fnum(row["building_area_m2"]), src, {"building_area_type": row["building_area_type"]})
        if row["status"]:
            if setf(r, "status", row["status"], src + "（stage 推定）"):
                stats["DCM导出：补状态"] += 1
        if row["facility_type"] and row["facility_type"] != "普通" and not r["facility_type"]:
            r["facility_type"], r["facility_type_basis"] = row["facility_type"], row["facility_type_basis"]
            stats["DCM导出：补类型"] += 1
        if _uadd_later:
            _uadd(r)
    print("DCM 导出文件:", os.path.relpath(_dcmu_files[-1], RAW))

# ---------------------------------------------------------------- 8b. 全局去重：跨来源实体匹配（综合打分）
# 对同一国家内的候选记录对计算综合得分：
#   坐标距离（仅两条都是建筑级/轮廓坐标时）、地址（街道 + 门牌号）、邮编、城市、运营商、名称核心词、站点代码、
#   同源独立记录惩罚。得分 >= ER_AUTO 自动合并；ER_REVIEW <= 得分 < ER_AUTO 写入待人工复核清单。
# 合并时保留全部 source_ids 与各字段 *_source 溯源。
ER_AUTO, ER_REVIEW = 5.0, 3.0
PRECISE = ("建筑轮廓", "建筑级")
CURATED = {"OSM", "SciData_CN2024", "PeeringDB", "ComputeAtlas", "DCWMap", "DCM", "ORNAQ", "OGW_Mega"}  # 这些来源内部各条记录本身就是不同设施
STREET_WORDS = {"street", "st", "road", "rd", "avenue", "ave", "av", "drive", "dr", "lane", "ln", "way", "boulevard", "blvd",
                "place", "pl", "court", "ct", "parkway", "pkwy", "highway", "hwy", "close", "strasse", "straße", "str",
                "weg", "allee", "platz", "ring", "rue", "via", "calle", "avenida", "rua", "chemin", "boulevard", "unit",
                "suite", "ste", "floor", "fl", "building", "bldg", "estate", "trading", "park", "industrial", "business",
                "centre", "center", "house", "the", "of", "and", "de", "la", "le", "der", "des", "del", "n", "s", "e", "w",
                "north", "south", "east", "west", "ne", "nw", "se", "sw", "gnd", "ground"}
NAME_GENERIC = {"data", "center", "centre", "centers", "centres", "datacenter", "datacentre", "datacenters", "dc", "campus",
                "facility", "site", "colocation", "colo", "building", "the", "of", "and", "ltd", "limited", "inc", "llc",
                "gmbh", "ag", "sa", "plc", "group", "technologies", "technology", "solutions", "services", "network",
                "networks", "internet", "telecom", "cloud", "hosting", "edge", "rechenzentrum", "rz", "phase", "hall"}
CODE_RE = re.compile(r"\b([A-Z]{2,5}-?\d{1,3}(?:-?[A-Z])?)\b")
PC_RE = {
    "GBR": re.compile(r"\b([A-Z]{1,2}\d[A-Z\d]?)\s*(\d[A-Z]{2})\b", re.I),
    "NLD": re.compile(r"\b(\d{4})\s?([A-Z]{2})\b"),
    "CAN": re.compile(r"\b([A-Z]\d[A-Z])\s?(\d[A-Z]\d)\b", re.I),
}
PC5 = {"DEU", "FRA", "USA", "ESP", "ITA", "MEX", "FIN", "MYS", "IDN", "THA", "TUR", "KOR", "UKR", "HRV", "EST", "SAU"}
PC4 = {"AUS", "AUT", "BEL", "CHE", "DNK", "NOR", "ZAF", "HUN", "NZL", "PHL", "BGR", "LUX", "SVN"}


def norm_pc(r):
    iso, pc, addr = r["country_iso3"], norm_txt(r["postcode"]).upper(), norm_txt(r["address"]).upper()
    if iso in PC_RE:
        m = PC_RE[iso].search(pc) or PC_RE[iso].search(addr)
        return (m.group(1) + m.group(2)).upper().replace(" ", "") if m else ""
    n = 5 if iso in PC5 else 4 if iso in PC4 else 0
    if not n:
        return re.sub(r"\s", "", pc)
    m = re.search(r"(?<!\d)(\d{%d})(?!\d)" % n, pc) or (re.search(r"(?<!\d)(\d{%d})(?!\d)" % n, addr) if iso != "USA" else
                                                         re.search(r"(?<!\d)(\d{5})(?:-\d{4})?\s*(?:,?\s*(?:USA|UNITED STATES|US))?\s*$", addr))
    return m.group(1) if m else ""


def strip_acc(t):
    return "".join(ch for ch in unicodedata.normalize("NFKD", t) if not unicodedata.combining(ch))


def addr_parts(r, pc):
    a = strip_acc(norm_txt(r["address"]).lower())
    if pc:
        a = a.replace(pc.lower(), " ")
        if len(pc) > 4:
            a = a.replace((pc[:-3] + " " + pc[-3:]).lower(), " ")
    for w in [r["city"], r["admin1"]]:
        if w:
            a = a.replace(strip_acc(w.lower()), " ")
    a = re.sub(r"\b(united kingdom|uk|great britain|northern ireland|germany|deutschland|usa|united states?( of america)?|"
               r"france|netherlands|nederland|spain|espana|italy|italia|australia|singapore|belgium|poland|japan|canada|"
               r"brazil|brasil|india|china|ireland|sweden|switzerland|austria|denmark|norway|finland)\b", " ", a)
    nums = set()
    for lo, hi in re.findall(r"\b(\d{1,5})\s*[-–]\s*(\d{1,5})\b", a):
        lo, hi = int(lo), int(hi)
        if 0 < hi - lo <= 20:
            nums |= {str(k) for k in range(lo, hi + 1)}
    nums |= set(re.findall(r"\b(\d{1,5})[a-z]?\b", a))
    if pc and pc.isdigit():
        nums.discard(pc)
    a = re.sub(r"(stra(ss|ß)e|str\.)", " strasse ", a)
    toks = re.findall(r"[a-z0-9ß]*[a-zß][a-z0-9ß]*", a)
    toks = [t for t in toks if not re.fullmatch(r"\d+[a-z]", t)]  # 门牌号后缀如 31b
    street = " ".join(t for t in toks if t not in STREET_WORDS and (len(t) > 2 or t[0].isdigit()))
    return nums, street


def name_core(r):
    stop = NAME_GENERIC | set(re.findall(r"[a-z]+", strip_acc((r["city"] or "").lower()))) | \
        set(re.findall(r"[a-z]+", strip_acc((r["operator"] or "").lower())))
    toks = [t for t in re.findall(r"[a-z0-9]+", strip_acc((r["name"] or "").lower())) if t not in stop]
    return " ".join(toks)


def city_key(c):
    c = strip_acc(norm_txt(c).lower())
    c = re.sub(r"\b(city|am main|an der|stadt|greater|metro)\b", " ", c)
    return re.sub(r"[^a-z]", "", c)


F = []
for r in recs:
    pc = norm_pc(r)
    nums, street = addr_parts(r, pc)
    F.append(dict(pc=pc, nums=nums, street=street, core=name_core(r), city=city_key(r["city"]),
                  op=op_key(r["operator"]) if r["operator"] else "",
                  codes={c.replace("-", "") for c in CODE_RE.findall(r["name"] or "")},
                  prec=r["coord_precision"] in PRECISE and r["lat"] not in ("", None),
                  geo=r["coord_precision"] == GEO_BLD and r["lat"] not in ("", None),
                  lat=float(r["lat"]) if r["lat"] not in ("", None) else None,
                  lon=float(r["lon"]) if r["lon"] not in ("", None) else None,
                  src=frozenset(s.split("（")[0] for s in r["sources"])))


def pair_score(i, j):
    a, b, fa, fb = recs[i], recs[j], F[i], F[j]
    s, ev = 0.0, []
    # 坐标：仅两边都是建筑级
    d = None
    if fa["prec"] and fb["prec"]:
        d = hav(fa["lat"], fa["lon"], fb["lat"], fb["lon"])
        if d < 0.06:
            s += 3.5; ev.append(f"距离{d * 1000:.0f}m")
        elif d < 0.2:
            s += 2; ev.append(f"距离{d * 1000:.0f}m")
        elif d < 0.5:
            s += 0.5; ev.append(f"距离{d * 1000:.0f}m")
        elif d > 3:
            s -= 6; ev.append(f"距离{d:.1f}km")
        elif d > 1:
            s -= 3; ev.append(f"距离{d:.1f}km")
    elif (fa["prec"] or fa["geo"]) and (fb["prec"] or fb["geo"]):
        # 一方为地址编码坐标（误差常达几十米到上百米）：只给弱证据；
        # 两方都是编码坐标时，距离只是地址的重复证据，不加分
        d = hav(fa["lat"], fa["lon"], fb["lat"], fb["lon"])
        if fa["geo"] and fb["geo"]:
            pass
        elif d < 0.1:
            s += 1.5; ev.append(f"距离{d * 1000:.0f}m(编码)")
        elif d < 0.3:
            s += 0.5; ev.append(f"距离{d * 1000:.0f}m(编码)")
        elif d > 5:
            s -= 3; ev.append(f"距离{d:.1f}km(编码)")
        if d >= 0.2:
            d = None  # 城市不同的判断不因编码坐标豁免
    # 地址
    same_addr = False
    if fa["street"] and fb["street"]:
        st = fuzz.token_set_ratio(fa["street"], fb["street"])
        first_ok = fuzz.ratio(fa["street"].split()[0], fb["street"].split()[0]) >= 80
        if st >= 85 and first_ok:
            if fa["nums"] and fb["nums"]:
                if fa["nums"] & fb["nums"]:
                    s += 4; ev.append("同街道同门牌"); same_addr = True
                else:
                    s -= 3; ev.append("同街道不同门牌")
            else:
                s += 1; ev.append("同街道")
        elif (st < 60 or not first_ok) and fuzz.token_sort_ratio(fa["street"], fb["street"]) < 60 and fa["nums"] and fb["nums"]:
            s -= 3; ev.append("不同街道")
    # 邮编
    if fa["pc"] and fb["pc"]:
        if fa["pc"] == fb["pc"]:
            w = 2.5 if a["country_iso3"] in ("GBR", "NLD", "CAN") else 1.5
            s += w; ev.append("同邮编")
        elif a["country_iso3"] == "GBR" and fa["pc"][:-3] != fb["pc"][:-3]:
            s -= 2.5; ev.append("邮编分区不同")
        elif a["country_iso3"] != "GBR":
            s -= 1.5; ev.append("邮编不同")
    # 城市
    if fa["city"] and fb["city"] and fuzz.ratio(fa["city"], fb["city"]) < 75 and not (d is not None and d < 0.2):
        s -= 2.5; ev.append("城市不同")
    # 运营商
    if fa["op"] and fb["op"]:
        if a["operator"].lower() == b["operator"].lower() or fuzz.token_set_ratio(fa["op"], fb["op"]) >= 90:
            s += 2; ev.append("同运营商")
        else:
            # 同一门牌地址下运营商不同多为转售/收购/租户，只轻微扣分
            s -= 0.5 if same_addr else 1.5; ev.append("运营商不同")
    # 名称与站点代码
    if fa["codes"] and fb["codes"]:
        # IAD1-A 与 IAD1-B 视为不同楼；IAD1 与 IAD1-A 视为同一站点
        if any(x == y or (x[:-1] == y and x[-1].isalpha() and x[-2].isdigit()) or (y[:-1] == x and y[-1].isalpha() and y[-2].isdigit())
               for x in fa["codes"] for y in fb["codes"]):
            s += 3; ev.append("同站点代码")
        elif "同运营商" in ev:
            s -= 4; ev.append("站点代码不同")
    if fa["core"] and fb["core"]:
        nm = fuzz.token_set_ratio(fa["core"], fb["core"])
        if nm >= 90:
            s += 2; ev.append("名称相同")
        elif nm >= 75:
            s += 1; ev.append("名称相近")
        elif nm < 40 and not same_addr:
            s -= 1; ev.append("名称不同")
        na, nb = set(re.findall(r"\d+", fa["core"])), set(re.findall(r"\d+", fb["core"]))
        if na and nb and not na & nb and "同运营商" in ev:
            s -= 4; ev.append("站点编号不同")
    # 同一精选来源内部的两条记录本身就是不同设施
    if fa["src"] == fb["src"] and len(fa["src"]) == 1 and next(iter(fa["src"])) in CURATED:
        s -= 2.5; ev.append("同源独立记录")
    return s, ev


# 候选块：同国家 + (同城市 | 同邮编 | 1km 网格 | 同运营商+同街道)
blocks = defaultdict(set)
for i, (r, f) in enumerate(zip(recs, F)):
    iso = r["country_iso3"]
    if f["city"]:
        blocks[("c", iso, f["city"])].add(i)
    if f["pc"]:
        blocks[("p", iso, f["pc"])].add(i)
    if f["prec"] or f["geo"]:
        blocks[("g", iso, int(f["lat"] * 100), int(f["lon"] * 100))].add(i)
    if f["op"] and f["street"]:
        blocks[("s", iso, f["op"], f["street"][:12])].add(i)
# 网格块需要邻格
for k in [k for k in blocks if k[0] == "g"]:
    _, iso, gi, gj = k
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            if (di or dj) and ("g", iso, gi + di, gj + dj) in blocks:
                blocks[k] |= blocks[("g", iso, gi + di, gj + dj)]
pairs = set()
for k, ids in blocks.items():
    ids = sorted(ids)
    if len(ids) > 2500:
        stats["候选块过大跳过"] += 1
        continue
    for x in range(len(ids)):
        for y in range(x + 1, len(ids)):
            pairs.add((ids[x], ids[y]))
stats["候选记录对"] = len(pairs)
scored = []
for i, j in pairs:
    fi, fj = F[i], F[j]
    # 快速门槛：至少有一项正面证据才打分
    if not (((fi["prec"] or fi["geo"]) and (fj["prec"] or fj["geo"]) and abs(fi["lat"] - fj["lat"]) < 0.006 and abs(fi["lon"] - fj["lon"]) < 0.009)
            or (fi["pc"] and fi["pc"] == fj["pc"]) or (fi["codes"] & fj["codes"])
            or (fi["street"] and fj["street"] and fi["nums"] & fj["nums"])
            or (fi["core"] and fj["core"] and fi["core"][:4] == fj["core"][:4])):
        continue
    sc, ev = pair_score(i, j)
    if sc >= ER_REVIEW:
        scored.append((sc, i, j, ev))

# ---- 8b-CN. 中国：SciData POI（只有坐标+运营主体类型，无名称/运营商）与其他来源记录的候选对，只进人工复核（不自动合并）
# (a) SciData 点与其他来源有坐标记录相距 0.15–1 km（<0.3 km 的大多已在 8d 直接并入）；
# (b) 其他来源无坐标记录（多为 ATLAS，只有地址）：从地址识别城市，若该市“类型相容”的 SciData 点 ≤ CN_MAX 个，逐一列为候选。
# 类型相容：电信运营商 ↔ 中国电信/联通/移动；互联网企业 ↔ 阿里/腾讯/百度等；第三方 IDC ↔ 万国/世纪互联等（含外资云）；
# “其他/园区配套/技术属性专用”与任何运营商相容；运营商未知时也视为相容。
SCI = "SciData_CN2024"
CN_MAX = 3
CN_OPCLASS = [("tel", r"china telecom|china unicom|china mobile|tietong|chinanet|ctg\b|电信|联通|移动"),
              ("net", r"alibaba|aliyun|tencent|baidu|bytedance|douyin|jd\.?com|jingdong|huawei|kuaishou|meituan|netease|kingsoft|"
                      r"apple|microsoft|azure|amazon|aws|google|sina|sohu|qihoo|360|xiaomi|ctrip|pinduoduo|阿里|腾讯|百度|华为|字节"),
              ("idc", r"gds|万国|21vianet|vnet|世纪互联|chindata|秦淮|sinnet|光环新网|equinix|zenlayer|range|princeton|pdg|dr\.? ?peng|鹏博士|"
                      r"bluesea|ucloud|digital realty|nttc?|kddi|stt|keppel|global switch|cyrusone|aofei|奥飞|数据港|athub|sunevision|"
                      r"pccw|chief|newtt|iadvantage|daily|bdx|tus|colocation|idc")]
CN_ANY = {"其他", "区域/园区配套", "技术属性专用（算力/超算等）"}


def cn_opclass(op):
    o = (op or "").lower()
    for k, rx in CN_OPCLASS:
        if re.search(rx, o):
            return k
    return ""


def cn_compat(cat, op):
    k = cn_opclass(op)
    if not k or cat in CN_ANY or not cat:
        return True
    return (k == "tel" and cat == "电信运营商") or (k == "net" and cat in ("互联网企业", "第三方 IDC 服务商")) or \
        (k == "idc" and cat == "第三方 IDC 服务商")


have = {(min(i, j), max(i, j)) for _, i, j, _ in scored}
cn_ids = [i for i, r in enumerate(recs) if r["country_iso3"] == "CHN"]
sci_only = [i for i in cn_ids if {s.split("（")[0] for s in recs[i]["sources"]} == {SCI}]
cn_oth = [i for i in cn_ids if not any(s.startswith(SCI) for s in recs[i]["sources"])]
cn_pairs = []
# (a) 距离
cn_grid = defaultdict(list)
for i in sci_only:
    cn_grid[(int(F[i]["lat"] * 50), int(F[i]["lon"] * 50))].append(i)
for j in cn_oth:
    r = recs[j]
    if F[j]["lat"] is None or r["coord_precision"] == "城市中心点":
        continue
    gi, gj = int(F[j]["lat"] * 50), int(F[j]["lon"] * 50)
    near = []
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            for i in cn_grid.get((gi + di, gj + dj), []):
                d = hav(F[i]["lat"], F[i]["lon"], F[j]["lat"], F[j]["lon"])
                if 0.15 <= d <= 1.0 and cn_compat(recs[i]["operator_category"], r["operator"]):
                    near.append((d, i))
    for d, i in sorted(near)[:CN_MAX]:
        sc = 4.0 if d < 0.5 else 3.0
        cn_pairs.append((sc, i, j, [f"距离{d * 1000:.0f}m", f"SciData类型={recs[i]['operator_category']}",
                                    "SciData无名称/运营商，请看地图与对方名称判断"]))
        stats["中国候选：距离 0.15–1km"] += 1
# (b) 无坐标记录按城市
sci_city = defaultdict(list)
for i in sci_only:
    sci_city[city_key(recs[i]["city"])].append(i)
city_pat = sorted((c for c in sci_city if len(c) >= 4), key=len, reverse=True)
for j in cn_oth:
    r = recs[j]
    if F[j]["lat"] is not None:
        continue
    text = re.sub(r"['’`]", "", strip_acc(" ".join([r["city"], r["address"], r["name"]]).lower()))
    city = next((c for c in city_pat if re.search(r"(?<![a-z])" + c + r"(?![a-z])", text)), "")
    if not city:
        stats["中国无坐标记录：地址中识别不出城市"] += 1
        continue
    cand = [i for i in sci_city[city] if cn_compat(recs[i]["operator_category"], r["operator"])]
    if not cand:
        stats["中国无坐标记录：该市无类型相容的 SciData 点"] += 1
        continue
    if len(cand) > CN_MAX:
        stats["中国无坐标记录：该市候选过多（未列出，需地理编码后再比对）"] += 1
        continue
    for i in cand:
        cn_pairs.append((3.0, i, j, [f"同城市（{recs[i]['city']}）", f"该市类型相容的 SciData 点{len(cand)}个",
                                     f"SciData类型={recs[i]['operator_category']}", "对方无坐标，请按地址在地图上核对"]))
        stats["中国候选：无坐标记录按城市"] += 1
for sc, i, j, ev in cn_pairs:
    if (min(i, j), max(i, j)) not in have:
        scored.append((sc, i, j, ev))
scored.sort(key=lambda t: -t[0])

parent = list(range(len(recs)))
members = {i: [i] for i in range(len(recs))}

# ---- 人工审核结果（审核网页导出的 dedup_decisions.csv）
# decision = duplicate → 强制合并（不做簇冲突检查）；different → 两边永不合并（自动合并也会跳过）；skip/空 → 不处理。
# 每一边按 source_ids 中任意一个 id 找回原记录，所以来源记录不变时，重跑后判定依然有效。
DECISIONS = sys.argv[3] if len(sys.argv) > 3 else os.path.join(os.path.dirname(os.path.abspath(OUT)), "review", "dedup_decisions.csv")
sid_idx = {}
for i, r in enumerate(recs):
    for sid in r["source_ids"]:
        sid_idx.setdefault(sid, i)


def pair_key(i, j):
    a, b = ";".join(sorted(recs[i]["source_ids"])), ";".join(sorted(recs[j]["source_ids"]))
    return " || ".join(sorted((a, b)))


def side_idx(ids):
    return {sid_idx[x] for x in (t.strip() for t in (ids or "").split(";")) if x in sid_idx}


forbid = defaultdict(set)   # 记录 → 永不与之合并的记录
force_dup, forced_ids = [], set()
# 多人审核：同一 pair 可能有多行（每位审核人一行）。final=1 的裁定行优先（取最新一条）；
# 否则所有“重复/不同”判定一致才采用，有分歧的对不处理（记入统计，等待裁定）。
resolved = []
if os.path.exists(DECISIONS):
    groups = defaultdict(list)
    with open(DECISIONS, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            k = (row.get("pair_key") or "").strip() or ((row.get("a_source_ids") or "") + " || " + (row.get("b_source_ids") or ""))
            groups[k].append(row)
    for k, rows in groups.items():
        dec = lambda r: (r.get("decision") or "").strip().lower()
        fin = sorted((r for r in rows if str(r.get("final", "")).strip().lower() in ("1", "true", "yes") and dec(r) in ("duplicate", "different")),
                     key=lambda r: r.get("reviewed_at") or "")
        if fin:
            resolved.append((dec(fin[-1]), fin[-1]))
            stats["人工审核：采用裁定"] += 1
            continue
        ds = {dec(r) for r in rows} & {"duplicate", "different"}
        if len(ds) == 2:
            stats["人工审核：分歧未裁定（未处理）"] += 1
        elif ds:
            d = ds.pop()
            resolved.append((d, next(r for r in rows if dec(r) == d)))
    for d, row in resolved:
        A, B = side_idx(row.get("a_source_ids")), side_idx(row.get("b_source_ids"))
        if not A or not B or A & B:
            stats["人工审核：记录已找不到/已同簇"] += 1
            continue
        if d == "different":
            for x in A:
                forbid[x] |= B
            for y in B:
                forbid[y] |= A
            stats["人工审核：判为不同"] += 1
        else:
            force_dup.append((min(A), min(B)))
            forced_ids |= A | B
            stats["人工审核：判为重复"] += 1


def find(i):
    while parent[i] != i:
        parent[i] = parent[parent[i]]
        i = parent[i]
    return i


def forbidden(A, B):
    """两簇之间是否有人工判为“不同”的记录对。"""
    if len(A) > len(B):
        A, B = B, A
    Bs = set(B)
    return any(forbid[x] & Bs for x in A if x in forbid)


def union(ri, rj, sc):
    lo, hi = min(ri, rj), max(ri, rj)
    parent[hi] = lo
    members[lo] += members.pop(hi)
    edge_min[lo] = min(edge_min.get(lo, 99), edge_min.pop(hi, 99), sc)


edge_min = {}
for i, j in force_dup:
    ri, rj = find(i), find(j)
    if ri == rj:
        continue
    if forbidden(members[ri], members[rj]):
        stats["人工审核：重复判定与不同判定冲突，未合并"] += 1
        continue
    union(ri, rj, 99)
    stats["人工审核：强制合并边"] += 1


def conflict(A, B):
    """合并后簇内不允许出现：两个建筑级坐标相距 >1km，或同运营商不同站点代码。"""
    for x in A:
        for y in B:
            fx, fy = F[x], F[y]
            if fx["prec"] and fy["prec"] and hav(fx["lat"], fx["lon"], fy["lat"], fy["lon"]) > 1:
                return True
            if fx["street"] and fy["street"] and fx["nums"] and fy["nums"] and not fx["nums"] & fy["nums"]:
                return True  # 簇内出现两个不同门牌地址
            if fx["codes"] and fy["codes"] and not any(x == y or x.startswith(y) or y.startswith(x) for x in fx["codes"] for y in fy["codes"]) \
                    and fx["op"] and fx["op"] == fy["op"]:
                return True
    return False


review = []
for sc, i, j, ev in scored:
    ri, rj = find(i), find(j)
    if ri == rj:
        continue
    if forbidden(members[ri], members[rj]):
        stats["人工判为不同而跳过的候选对"] += 1
        continue
    if sc >= ER_AUTO:
        if len(members[ri]) + len(members[rj]) > 12 or conflict(members[ri], members[rj]):
            review.append((sc, i, j, ev + ["簇冲突，未自动合并"]))
            continue
        union(ri, rj, sc)
        stats["自动合并边"] += 1
    else:
        review.append((sc, i, j, ev))

# 待人工复核清单（合并前的原记录信息）
RV_COLS = ["pair_key", "score", "evidence", "country_iso3"] + [f"{p}_{k}" for p in ("a", "b") for k in
                                                     ("name", "operator", "address", "city", "postcode", "lat", "lon",
                                                      "coord_precision", "sources", "source_ids")]
with open(os.path.join(OUT, "dedup_review_candidates.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(RV_COLS)
    for sc, i, j, ev in review:
        if find(i) == find(j) or forbidden(members[find(i)], members[find(j)]):
            continue
        row = [pair_key(i, j), round(sc, 2), "；".join(ev), recs[i]["country_iso3"]]
        for x in (i, j):
            r = recs[x]
            row += [r["name"], r["operator"], r["address"], r["city"], F[x]["pc"], r["lat"], r["lon"], r["coord_precision"],
                    ";".join(sorted(r["sources"])), ";".join(sorted(r["source_ids"]))]
        w.writerow(row)
        stats["待复核记录对"] += 1
# 自动合并的记录对（供抽样检查）
with open(os.path.join(OUT, "dedup_auto_merged_pairs.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(RV_COLS)
    for sc, i, j, ev in scored:
        if sc >= ER_AUTO and find(i) == find(j):
            row = [pair_key(i, j), round(sc, 2), "；".join(ev), recs[i]["country_iso3"]]
            for x in (i, j):
                r = recs[x]
                row += [r["name"], r["operator"], r["address"], r["city"], F[x]["pc"], r["lat"], r["lon"],
                        r["coord_precision"], ";".join(sorted(r["sources"])), ";".join(sorted(r["source_ids"]))]
            w.writerow(row)

# 选主记录的“字段数”按 2026-12-09 之前的口径计算（不计新加的容量口径列、修正后的来源列，容量取官方来源写入前的快照），
# 使加入官方容量后各簇的主记录、名称和 dc_id 不变。
_NOCOUNT = {"capacity_source", "building_area_source", "land_area_source", "it_capacity_mw", "capacity_type",
            "pue", "pue_source"} | set(CAP_FIELDS)


def n_filled(r):
    return sum(1 for f in FIELDS if f not in _NOCOUNT and r.get(f) not in ("", None)) + \
        sum(1 for v in r.get("_cap0", (r["it_capacity_mw"], r["capacity_type"], r["pue"], r["pue_source"])) if v not in ("", None))


pre_country = Counter(r["country_iso3"] for r in recs)
merged = []
for root, ids in members.items():
    ids.sort(key=lambda i: -n_filled(recs[i]))
    base = recs[ids[0]]
    base["_members"] = [dict(op=recs[i]["operator"], raw=recs[i]["operator_raw"], name=recs[i]["name"],
                             src=sorted(recs[i]["sources"]), sid=sorted(recs[i]["source_ids"])) for i in ids]
    # 容量字段整组取口径/置信度最好的成员，避免数值与口径、来源错配
    cap_best = max((recs[i] for i in ids if recs[i]["it_capacity_mw"] not in ("", None)),
                   key=lambda o: (BASIS_RANK.get(o["capacity_basis"] or cap_basis(o["capacity_type"]), 0),
                                  CONF_RANK.get(o["capacity_confidence"] or cap_defaults(o["capacity_source"])[1], 0)), default=None)
    if cap_best is not None:
        for f in CAP_FIELDS:
            base[f] = cap_best[f]
    for i in ids[1:]:
        o = recs[i]
        for f in FIELDS:
            if f in ("dc_id", "sources", "source_ids") or f in CAP_FIELDS:
                continue
            if base.get(f) in ("", None) and o.get(f) not in ("", None):
                base[f] = o[f]
        if base["coord_precision"] not in PRECISE and o["coord_precision"] in PRECISE:
            for f in ("lat", "lon", "coord_precision", "coord_source"):
                base[f] = o[f]
        base["sources"] |= o["sources"]
        base["source_ids"] |= o["source_ids"]
    if len(ids) > 1:
        m = edge_min.get(root, 0)
        base["dedup_note"] = f"合并{len(ids)}条，" + ("全部为人工判定重复" if m == 99 else f"最低匹配分{m:.1f}") + \
            ("，含人工判定重复" if m != 99 and forced_ids & set(ids) else "")
    merged.append(base)
stats["去重合并减少"] = len(recs) - len(merged)
recs[:] = merged
post_country = Counter(r["country_iso3"] for r in recs)
json.dump({k: [pre_country[k], post_country.get(k, 0)] for k, _ in pre_country.most_common()},
          open(os.path.join(OUT, "dedup_country_counts.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=0)
for k, r in enumerate(recs):
    r["dc_id"] = f"DC{k + 1:06d}"
print("after dedup", len(recs))

# ---------------------------------------------------------------- 8j. 容量口径归一（所有来源）
for r in recs:
    for sc in (r["capacity_source"], r["pue_source"]):
        if sc.startswith(("RZReg:", "OperatorDisclosure:")):
            r["sources"].add(sc.split(":")[0])
    if r["it_capacity_mw"] in ("", None):
        continue
    if not r["capacity_basis"]:
        r["capacity_basis"] = cap_basis(r["capacity_type"])
    if not r["capacity_scope"]:
        t = r["capacity_type"]
        r["capacity_scope"] = "园区合计" if ("建筑合计" in t or "园区" in t or "campus" in (r["name"] or "").lower()) else "单栋/单站（来源未注明）"
    y, c = cap_defaults(r["capacity_source"])
    if not r["capacity_year"]:
        r["capacity_year"] = y
    if not r["capacity_confidence"]:
        r["capacity_confidence"] = "低" if r["capacity_basis"] == "估算" else c

# ---------------------------------------------------------------- 9. 规则补设施类型、国家
for r in recs:
    if not r["country_iso3"] and r["lat"] not in ("", None):
        r["country_iso3"] = iso3_from_point(float(r["lat"]), float(r["lon"]))
    if not r["status"]:
        r["status"] = "未知"
    if r["facility_type"]:
        continue
    if r["operator"] in AI_OPS or AI_NAME.search(r["name"] or ""):
        r["facility_type"], r["facility_type_basis"] = "AI相关", "规则：AI 运营商或名称关键词"
    elif r["operator"] in CLOUD_OPS:
        r["facility_type"], r["facility_type_basis"] = "云计算相关", "规则：云厂商自建/租用"
    elif r["osm_facility_kind"] == "hyperscale":
        r["facility_type"], r["facility_type_basis"] = "云计算相关", "OSM facility_kind=hyperscale"
    else:
        r["facility_type"], r["facility_type_basis"] = "普通数据中心", "默认（托管/企业/电信等）"
    if not r["status"]:
        r["status"] = "未知"


# ---------------------------------------------------------------- 10. 设施—运营主体关系表（保留转租路径）
# 每栋楼（dc_id）合并前的全部列名运营主体，按规则判定角色：
#   0 产权方/房东 → 1 建筑运营商（或自建运营商）→ 2 托管/转售商、云服务租户、网络/电信租户
#   并购/更名前的运营商单独标注“前运营商”。角色依据与置信度写在 basis / confidence 列。
REL_LANDLORD = re.compile(r"\b(reit|carter validus|crown castle|brookfield|mapletree|gi property|gi partners|segro|cbre|"
                          r"cushman|jll|jones lang|intervest|halsey street|critical systems realty|properties llc|"
                          r"property management|real estate|land ?company|estates? ltd|building|realty|reality|capital|capital markets|investments?)\b|^\d+ [a-z]+ (street|avenue)", re.I)
REL_CARRIER = re.compile(r"\b(cogent|lumen|level ?3|centurylink|zayo|xo communications|windstream|verizon|at&t|t[- ]?mobile|"
                         r"sprint|telia|kpn|colt|gtt|tata comm|pccw|orange|bt|vodafone|telekom|t-systems|telefonica|telin|"
                         r"china telecom|china mobile|china unicom|eunetworks|exa infrastructure|interoute|hurricane electric|"
                         r"logix fiber|tiscali|retelit|telix|alticom|cellnex|cellnext|bresco|globalconnect|cbts|fibermedia|"
                         r"telstra|singtel|hgc|airtel|lightpath|frontier|cox|comcast|charter|spectrum|crown castle fiber|"
                         r"bell|rogers|fibernet|telnet|telxius|seabras|sparkle|deutsche telekom|swisscom|proximus|telenor|tdc)\b", re.I)
REL_COLO = re.compile(r"\b(equinix|digital realty|interxion|ntt|telehouse|global switch|cyxtera|centersquare|csquare|evoque|"
                      r"coresite|qts|cologix|databank|flexential|vantage|stack|iron mountain|switch|aligned|cyrusone|"
                      r"edgeconnex|virtus|kao data|ark data|pulsant|iomart|nextdc|airtrunk|st telemedia|keppel|"
                      r"princeton digital|gds|vnet|chindata|e-shelter|maincubes|nlighten|northc|atlasedge|itenos|sabey|"
                      r"h5 data|tierpoint|evocative|365 data centers|netrality|vxchnge|11:11|colohouse|data foundry|"
                      r"stream data|serverfarm|digico|nldc|mod mission critical|expedient|lightedge|radiusdc|data canopy|"
                      r"green house data|ans group|ukfast|scaleup|penta infra|firstcolo|first colo|colocenter|carriercolo|"
                      r"dns:net|akquinet|r-kom|telemark|wobcom|myloc|wiit|nabiax|global technical realty|yondr|"
                      r"bridge data cent\w*|templus|irideos|aruba|data4|global switch|telecity|nabiax|merlin edged|"
                      r"compass|cloudhq|corescientific|core scientific|prime data|novva|t5|edged|gotspace|"
                      r"万国|世纪互联|秦淮|润泽|光环新网|数据港)\b|万国|世纪互联|秦淮|润泽|光环新网|数据港", re.I)
REL_RESELLER = re.compile(r"\b(zenlayer|colocation america|hivelocity|colocrossing|atlantic\.net|latitude\.sh|leaseweb|iptp|"
                          r"onesource|volico|lunavi|synoptek|centrilogic|cloudfirst|inap|internap|shatter|netcrohosting|"
                          r"csf group|aruba|seeweb|limestone|colo@|colo at 55|cogeco|peer 1|rackspace|ovh|hetzner|"
                          r"vultr|linode|digitalocean|tsohost|fastmetrics|cloudnium|reliablesite|host\.net|real effects|"
                          r"hostirian|datotel|data center nyc|teleSource|broadband one|1547|immedion|dartpoints|"
                          r"cxp|silicon valley tel|svtix|hosting|colo|server|cloud)\b", re.I)
# 并购/更名：旧名 -> 现名（依据为公开并购/更名公告，置信度“中”，未逐条核对日期）
REL_SUCCESSOR = {"interxion": "Digital Realty", "telx": "Digital Realty", "dupont fabros": "Digital Realty",
                 "e-shelter": "NTT", "raging wire": "NTT", "ragingwire": "NTT", "gyron": "NTT",
                 "cyxtera": "Centersquare", "evoque": "Centersquare", "ukfast": "ANS", "myloc": "WIIT",
                 "verizon": "Equinix（2017 收购 Verizon 部分数据中心）", "vxchnge": "Evocative（待核）",
                 "itenos": "AtlasEdge（待核）"}
ROLE_LEVEL = {"产权方/房东": 0, "建筑运营商": 1, "自建运营商（云/AI）": 1, "前运营商（并购/更名前）": 1,
              "共同运营/另一运营商（待核）": 1, "托管/转售商": 2, "云服务租户": 2, "网络/电信租户（PoP）": 2,
              "租户/转售商（未分类，推定）": 2}


def rel_cat(op):
    o = op.lower()
    if REL_LANDLORD.search(o) and not REL_COLO.search(o):
        return "landlord"
    if op in CLOUD_OPS or op in AI_OPS:
        return "cloud"
    if REL_COLO.search(o):
        return "colo"
    if REL_CARRIER.search(o):
        return "carrier"
    if REL_RESELLER.search(o):
        return "reseller"
    return "other"


def successor(op):
    o = op.lower()
    for k, v in REL_SUCCESSOR.items():
        if k in o:
            return v
    return None


REL_COLS = ["dc_id", "facility_name", "address", "city", "country_iso3", "entity", "entity_raw", "role", "level",
            "parent_entity", "relation_path", "basis", "confidence", "listed_name", "listed_in_sources", "source_ids"]
rel_rows = []
for r in recs:
    mem = r.get("_members") or [dict(op=r["operator"], raw=r["operator_raw"], name=r["name"], src=sorted(r["sources"]),
                                     sid=sorted(r["source_ids"]))]
    ents = {}
    for m in mem:
        if not m["op"] or m["op"].lower() in ("unknown", "unknown company", "n/a"):
            continue
        k = op_key(m["op"]) or m["op"].lower()
        k = re.sub(r"\b(properties|property|hosting|communications|holdings|networks?|group|services|international|"
                   r"corporation|corp|company|co|limited|ltd|inc|llc|gmbh|s ?p ?a|ag|sa|bv|plc)\b", " ", k).strip() or k
        k = re.sub(r"^the ", "", re.sub(r"\s+", " ", k.replace("-", " "))).strip()
        for k0 in list(ents):
            # 同一公司的不同写法（iomart / iomart Hosting Limited）归为一个主体
            if k0 == k or (k0.split()[0] == k.split()[0] and len(k.split()[0]) >= 3 and fuzz.token_set_ratio(k0, k) >= 80):
                k = k0
                break
        e = ents.setdefault(k, dict(op=m["op"], raw=set(), names=set(), src=set(), sid=set()))
        e["raw"].add(m["raw"] or m["op"]); e["names"].add(m["name"]); e["src"] |= set(m["src"]); e["sid"] |= set(m["sid"])
    if not ents:
        continue
    for e in ents.values():
        e["cat"] = rel_cat(e["op"])
        e["succ"] = successor(e["op"])
    names_now = {e["op"].lower() for e in ents.values()}
    # 建筑运营商：并购前的旧名若现名也在，则不选旧名
    def prio(e):
        is_pred = e["succ"] is not None and any(e["succ"].split("（")[0].lower() in n for n in names_now)
        osm = any(s.startswith("OSM") for s in e["src"])
        pdb = "PeeringDB" in e["src"]
        return (is_pred, {"colo": 0, "cloud": 1, "other": 2, "reseller": 3, "carrier": 4, "landlord": 5}[e["cat"]],
                not osm, not pdb, e["op"] != r["operator"])
    order = sorted(ents.values(), key=prio)
    prim = order[0]
    if len(ents) == 1:
        prim["role"] = "自建运营商（云/AI）" if prim["cat"] == "cloud" else "建筑运营商"
        prim["basis"] = "该楼唯一列名运营主体"
        prim["conf"] = "高" if prim["cat"] in ("colo", "cloud") or len(prim["src"]) > 1 else "中"
    else:
        if prim["cat"] == "landlord":
            prim["role"], prim["basis"], prim["conf"] = "产权方/房东", "规则：名称属于地产/REIT/基础设施基金", "中"
            prim = None
        else:
            prim["role"] = "建筑运营商"
            why = {"colo": "类别=数据中心运营商", "cloud": "类别=云厂商且无其他运营商"}.get(prim["cat"], "无已知运营商类别，按来源优先级（OSM>PeeringDB>底表）选定")
            prim["basis"] = f"同址多主体中优先级最高：{why}"
            prim["conf"] = "高" if prim["cat"] == "colo" else "中" if prim["cat"] == "cloud" else "低"
        for e in order[1:] if prim else order:
            if e.get("role"):
                continue
            if e["succ"] and any(e["succ"].split("（")[0].lower() in n for n in names_now):
                e["role"], e["basis"], e["conf"] = "前运营商（并购/更名前）", f"并购/更名表：{e['op']} → {e['succ']}", "中"
                e["parent"] = e["succ"].split("（")[0]
                continue
            e["parent"] = prim["op"] if prim else ""
            if e["cat"] == "landlord":
                e["role"], e["basis"], e["conf"] = "产权方/房东", "规则：名称属于地产/REIT/基础设施基金", "中"
                e["parent"] = ""
            elif e["cat"] == "cloud":
                e["role"], e["basis"], e["conf"] = "云服务租户", "规则：云厂商，与建筑运营商同门牌地址", "中"
            elif e["cat"] == "carrier":
                e["role"], e["basis"], e["conf"] = "网络/电信租户（PoP）", "规则：电信/网络运营商，与建筑运营商同门牌地址", "中"
            elif e["cat"] == "reseller":
                e["role"], e["basis"], e["conf"] = "托管/转售商", "规则：托管/主机/转售商，与建筑运营商同门牌地址", "中"
            elif e["cat"] == "colo":
                e["role"], e["basis"], e["conf"] = "共同运营/另一运营商（待核）", "同址出现两个数据中心运营商（可能是同园区分楼、并购或转租）", "低"
            else:
                e["role"], e["basis"], e["conf"] = "租户/转售商（未分类，推定）", "与建筑运营商同门牌地址，类别未知", "低"
    landlords = [e["op"] for e in ents.values() if e.get("role") == "产权方/房东"]
    op_name = prim["op"] if prim else ""
    if prim and landlords:
        prim["parent"] = landlords[0]
    for e in ents.values():
        role = e.get("role", "租户/转售商（未分类，推定）")
        if role == "产权方/房东":
            path = e["op"]
        elif role in ("建筑运营商", "自建运营商（云/AI）"):
            path = " → ".join(landlords[:1] + [e["op"]])
        elif role == "前运营商（并购/更名前）":
            path = f"{e['op']} ⇒（并购/更名）{e['parent']}"
        else:
            path = " → ".join(landlords[:1] + ([op_name] if op_name else []) + [e["op"]])
        rel_rows.append(dict(dc_id=r["dc_id"], facility_name=r["name"], address=r["address"], city=r["city"],
                             country_iso3=r["country_iso3"], entity=e["op"], entity_raw="; ".join(sorted(e["raw"])),
                             role=role, level=ROLE_LEVEL.get(role, 2), parent_entity=e.get("parent", ""),
                             relation_path=path, basis=e.get("basis", ""), confidence=e.get("conf", "低"),
                             listed_name="; ".join(sorted(n for n in e["names"] if n)),
                             listed_in_sources=";".join(sorted(e["src"])), source_ids=";".join(sorted(e["sid"]))))
rel_rows.sort(key=lambda x: (x["dc_id"], x["level"]))
with open(os.path.join(OUT, "facility_operator_relations.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=REL_COLS)
    w.writeheader()
    w.writerows(rel_rows)
stats["关系表行数"] = len(rel_rows)
stats["多主体设施数"] = sum(1 for v in Counter(x["dc_id"] for x in rel_rows).values() if v > 1)
for r in recs:
    r.pop("_members", None)
    r.pop("_cap0", None)

# ---------------------------------------------------------------- 输出
with open(os.path.join(OUT, "global_dc_facilities.csv"), "w", newline="", encoding="utf-8-sig") as f, \
        open(os.path.join(OUT, "global_dc_facilities_with_coords.csv"), "w", newline="", encoding="utf-8-sig") as fc:
    w = csv.DictWriter(f, fieldnames=FIELDS)
    w.writeheader()
    wc = csv.DictWriter(fc, fieldnames=FIELDS)
    wc.writeheader()
    for r in recs:
        row = dict(r)
        row["sources"] = ";".join(sorted(r["sources"]))
        row["source_ids"] = ";".join(sorted(r["source_ids"]))
        w.writerow(row)
        if r["lat"] not in ("", None):
            wc.writerow(row)

N = len(recs)
def cov(pred):
    n = sum(1 for r in recs if pred(r))
    return n, f"{n / N:.1%}"

report = {
    "记录总数": N,
    "国家/地区数": len({r["country_iso3"] for r in recs if r["country_iso3"]}),
    "合并统计": dict(stats),
    "字段覆盖": {
        "运营商": cov(lambda r: r["operator"]),
        "坐标（任意）": cov(lambda r: r["lat"] not in ("", None)),
        "坐标（建筑级/轮廓）": cov(lambda r: r["coord_precision"] in ("建筑轮廓", "建筑级")),
        "坐标（门牌级地址编码）": cov(lambda r: r["coord_precision"] == GEO_BLD),
        "IT 容量 MW（任意口径）": cov(lambda r: r["it_capacity_mw"] not in ("", None)),
        "IT 容量 MW（明确为 IT 负载）": cov(lambda r: r["capacity_basis"] == "IT 负载"),
        "IT 容量 MW（官方来源，置信度高）": cov(lambda r: r["capacity_confidence"] == "高"),
        "建筑/设施面积": cov(lambda r: r["building_area_m2"] not in ("", None)),
        "用地面积": cov(lambda r: r["land_area_m2"] not in ("", None)),
        "设施类型（有来源依据，非默认）": cov(lambda r: not r["facility_type_basis"].startswith("默认")),
        "运营状态（已知）": cov(lambda r: r["status"] not in ("", "未知")),
        "冷却方式": cov(lambda r: r["cooling_type"]),
        "PUE": cov(lambda r: r["pue"] not in ("", None)),
    },
    "容量口径分布": Counter(r["capacity_basis"] for r in recs if r["capacity_basis"]),
    "容量置信度分布": Counter(r["capacity_confidence"] for r in recs if r["capacity_confidence"]),
    "设施类型分布": Counter(r["facility_type"] for r in recs),
    "运营状态分布": Counter(r["status"] for r in recs),
    "冷却方式分布": Counter(r["cooling_type"] for r in recs if r["cooling_type"]),
    "Top10 国家": Counter(r["country_iso3"] or "未知" for r in recs).most_common(10),
}
json.dump(report, open(os.path.join(OUT, "coverage_report.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(report, ensure_ascii=False, indent=1))
