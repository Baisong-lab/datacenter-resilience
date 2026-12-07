"""把 output/dedup_review_candidates.csv 转成审核网页用的 review/review_pairs.json（每行一个记录对）。
用法: python -I scripts/make_review_data.py <global_dc 目录>
"""
import csv, json, math, os, sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "."
SRC = os.path.join(ROOT, "output", "dedup_review_candidates.csv")
DST = os.path.join(ROOT, "review", "review_pairs.json")
K = ("name", "operator", "address", "city", "postcode", "lat", "lon", "coord_precision", "sources", "source_ids")


def fnum(x):
    try:
        v = float(x)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def hav(a, b, c, d):
    r = math.radians
    h = math.sin(r(c - a) / 2) ** 2 + math.cos(r(a)) * math.cos(r(c)) * math.sin(r(d - b) / 2) ** 2
    return 2 * 6371.0088 * math.asin(math.sqrt(h))


rows = []
with open(SRC, encoding="utf-8-sig") as f:
    for r in csv.DictReader(f):
        o = {"k": r["pair_key"], "s": float(r["score"]), "ev": r["evidence"], "c": r["country_iso3"]}
        for p in ("a", "b"):
            d = {k: r[f"{p}_{k}"] for k in K}
            d["lat"], d["lon"] = fnum(d["lat"]), fnum(d["lon"])
            o[p] = d
        a, b = o["a"], o["b"]
        o["km"] = round(hav(a["lat"], a["lon"], b["lat"], b["lon"]), 4) if None not in (a["lat"], a["lon"], b["lat"], b["lon"]) else None
        rows.append(o)
os.makedirs(os.path.dirname(DST), exist_ok=True)
with open(DST, "w", encoding="utf-8") as f:
    f.write("[\n" + ",\n".join(json.dumps(o, ensure_ascii=False) for o in rows) + "\n]\n")
print(len(rows), "pairs ->", DST)
