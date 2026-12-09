"""把用户提供的 Data Center Map 设施导出表（data_centers_full.csv，datacentermap.com 内部字段，
如 cap_mw_builtout、stat_networkpresence、detail_url）转换成 build.py 8f-2 步读取的格式。

用法: python -I dcm_upload_convert.py <输出目录> <data_centers_full.csv> [更多同格式文件...]
输出: <输出目录>/dcm_upload_facilities.csv

说明
- 多份文件按 dc_id 去重，后给的文件优先（字段更全的行优先）。
- 去掉 "Unmapped Data Centers" 汇总行（无 dc_id）。
- 只有约 6% 的行带详情（状态、运营商、MW 等）；其余只有名称、地址、坐标、类型与一句话简介。
- 容量：cap_mw_builtout（建成满载）> cap_mw_referenced > power_total_mw（总电力）；
  都没有时，从一句话简介里抽 "36MW" 这类数字（多为园区合计或规划容量，口径归为“规划容量”，置信度“低”，
  市场分摊时不算已知值）。
- 园区（Campus）行：若有子楼（stat_children>0，或附近 2 km 内有同名前缀的楼行），标 n_children，由 build.py 跳过。
- 原始数据不进公开仓库（datacentermap.com 条款禁止再分发），只放 raw/datacentermap_upload_<日期>/（已在 .gitignore）。
"""
import csv, math, re, sys

OUT = sys.argv[1]
FILES = sys.argv[2:]
SQFT = 0.09290304
STAGE = {"2": "运营中", "1": "在建", "0": "规划中", "-1": "已取消/关闭"}

COLS = ["dcm_id", "url", "name", "operator", "listing_type", "capacity_type_dcm", "tags", "parent_dcm_id",
        "address", "address_details", "postcode", "city", "admin1", "country", "market", "lat", "lon",
        "status", "dcm_stage", "year_operational",
        "it_capacity_mw", "capacity_type", "capacity_confidence",
        "building_area_m2", "building_area_type", "facility_type", "facility_type_basis",
        "tier_designed", "n_ixps", "n_clouds", "n_network_presence", "n_network_providers", "n_service_providers",
        "n_children", "oneliner"]


def num(x):
    try:
        v = float(str(x).replace(",", "").strip())
        return v if math.isfinite(v) else None
    except Exception:
        return None


def s(x):
    x = (x or "").strip()
    return "" if x.lower() in ("nan", "none") else x


def istr(x):
    v = num(x)
    return "" if v is None else str(int(v))


MW_RE = re.compile(r"(\d{1,4}(?:\.\d+)?)\s?(?:MW|megawatts?)\b", re.I)

rows = {}
for f in FILES:
    for r in csv.DictReader(open(f, encoding="utf-8-sig")):
        k = istr(r.get("dc_id"))
        if not k:
            continue
        filled = sum(1 for v in r.values() if s(v))
        if k not in rows or filled >= rows[k][0]:
            rows[k] = (filled, r)

out = []
for k, (_, r) in rows.items():
    units = s(r.get("metaunits")).lower()
    conv = (lambda v: round(v * SQFT, 1)) if units != "metric" else (lambda v: round(v, 1))
    mw, ctype, conf = None, "", ""
    for col, lab in (("cap_mw_builtout", "DCM 建成满载容量 (mw_builtout，未注明是否 IT)"),
                     ("cap_mw_referenced", "DCM 引用容量 (mw_referenced，未注明是否 IT)"),
                     ("power_total_mw", "DCM 总电力 (power_total_mw)")):
        if num(r.get(col)):
            mw, ctype = num(r[col]), lab
            break
    if mw is None:
        m = MW_RE.search(s(r.get("oneliner")))
        if m and 0 < float(m.group(1)) <= 5000:
            mw, ctype, conf = float(m.group(1)), "DCM 简介文本中的 MW（文本抽取；多为园区合计或规划容量）", "低"
    ws = num(r.get("cap_whitespace_builtout")) or num(r.get("cap_whitespace_referenced"))
    ct = s(r.get("capacitytype"))
    tags = s(r.get("tags_json"))
    if re.search(r"\bai\b|gpu|hpc", tags.lower()) or ct == "Neocloud":
        ft, fb = "AI相关", f"DCM capacitytype={ct}; tags={tags}"
    elif ct == "Hyperscaler":
        ft, fb = "云计算相关", f"DCM capacitytype={ct}"
    elif ct:
        ft, fb = "普通", f"DCM capacitytype={ct}"
    else:
        ft = fb = ""
    stage = istr(r.get("stage"))
    out.append({
        "dcm_id": k, "url": s(r.get("detail_url")), "name": s(r.get("name")), "operator": s(r.get("company_name")),
        "listing_type": s(r.get("listingtype")), "capacity_type_dcm": ct, "tags": tags,
        "parent_dcm_id": istr(r.get("parent_id")) if istr(r.get("parent_id")) != "0" else "",
        "address": s(r.get("address")), "address_details": s(r.get("address_details")), "postcode": s(r.get("postal")),
        "city": s(r.get("city")), "admin1": s(r.get("state")), "country": s(r.get("country")), "market": s(r.get("market")),
        "lat": s(r.get("latitude")), "lon": s(r.get("longitude")),
        "status": STAGE.get(stage, ""), "dcm_stage": stage, "year_operational": istr(r.get("bld_year_operational")),
        "it_capacity_mw": mw or "", "capacity_type": ctype if mw else "", "capacity_confidence": conf if mw else "",
        "building_area_m2": conv(ws) if ws else "", "building_area_type": "白空间（机房面积）" if ws else "",
        "facility_type": ft, "facility_type_basis": fb,
        "tier_designed": s(r.get("std_tier_designed")),
        "n_ixps": istr(r.get("stat_ixps")), "n_clouds": istr(r.get("stat_clouds")),
        "n_network_presence": istr(r.get("stat_networkpresence")), "n_network_providers": istr(r.get("stat_networkproviders")),
        "n_service_providers": istr(r.get("stat_serviceproviders")), "n_children": istr(r.get("stat_children")),
        "oneliner": s(r.get("oneliner")),
    })


# 园区行没有子楼统计时：附近 2 km 内有名称前缀相同的楼行（或 parent_dcm_id 指向它），视为有子楼
def key2(name):
    t = re.sub(r"[^a-z0-9 ]", " ", name.lower()).split()
    t = [w for w in t if w not in ("campus", "data", "center", "centre", "the", "technology", "park")]
    return " ".join(t[:2])


def hav(a, b, c, d):
    p = math.pi / 180
    h = math.sin((c - a) * p / 2) ** 2 + math.cos(a * p) * math.cos(c * p) * math.sin((d - b) * p / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


kids = {}
for o in out:
    if o["parent_dcm_id"]:
        kids[o["parent_dcm_id"]] = kids.get(o["parent_dcm_id"], 0) + 1
bld = [o for o in out if o["listing_type"] != "Campus" and num(o["lat"]) is not None]
for o in out:
    if o["listing_type"] != "Campus" or o["n_children"] not in ("", "0"):
        continue
    n = kids.get(o["dcm_id"], 0)
    if not n and num(o["lat"]) is not None:
        k2 = key2(o["name"])
        n = sum(1 for b in bld if key2(b["name"]) == k2 and abs(num(b["lat"]) - num(o["lat"])) < 0.05
                and hav(num(o["lat"]), num(o["lon"]), num(b["lat"]), num(b["lon"])) <= 2.0)
    if n:
        o["n_children"] = str(n)

import os
os.makedirs(OUT, exist_ok=True)
with open(os.path.join(OUT, "dcm_upload_facilities.csv"), "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, COLS)
    w.writeheader()
    w.writerows(out)
print("行数", len(out), "园区（有子楼）", sum(1 for o in out if o["listing_type"] == "Campus" and o["n_children"] not in ("", "0")),
      "有 MW", sum(1 for o in out if o["it_capacity_mw"]), "其中文本抽取", sum(1 for o in out if o["capacity_confidence"] == "低"))
