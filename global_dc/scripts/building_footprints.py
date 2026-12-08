"""用 Overture 建筑轮廓给“有点坐标、无面积”的设施估算建筑占地面积。

用法（在 build.py 之后运行）:
  python -I building_footprints.py fetch <out_dir> <raw_dir>   # 从 S3 取设施周围的建筑轮廓，缓存到 raw_dir
  python -I building_footprints.py match <out_dir> <raw_dir>   # 匹配，写 out_dir/facility_building_footprint.csv
  python -I building_footprints.py apply <out_dir>             # 把估算列并入 global_dc_facilities*.csv
  python -I building_footprints.py all   <out_dir> <raw_dir>

来源：Overture Maps Foundation buildings 主题（ODbL；融合 OSM、Microsoft/Google 机器识别轮廓等），
s3://overturemaps-us-west-2/release/<RELEASE>/theme=buildings/type=building/ ，匿名读取。

匹配规则（每个设施只取一栋楼）:
  1. 候选 = 设施点 30 米内的全部建筑轮廓。
  2. 排除明显不是机房的楼：class 为住宅/温室/车库/棚屋/宗教/学校等，或面积 < 300 m²。
  3. 点落在合理轮廓内部 -> 取该楼（method=inside）；否则取距离最近的合理轮廓（method=nearest，记录距离）。
  4. 置信度:
     高 = inside，且设施坐标为建筑级/建筑轮廓精度；
     中 = inside 但坐标精度较低（近似/未知精度），或 nearest 且距离 ≤ 10 米、坐标为建筑级；
     低 = 其余（10–30 米的最近楼、或坐标精度较低的 nearest）。
     另外两种情况降一级：面积 > 150,000 m²（多为物流仓库/园区合并轮廓）；同一栋楼被 ≥3 个设施点共用。
  面积 = 轮廓的椭球面积（WGS84），是“占地面积”，不是总建筑面积，也不是白空间。
  只填 building_area_est_*，不覆盖已有的 building_area_m2（申报值或 OSM 轮廓值）。
"""
import json, os, sys, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.fs as pafs
import pyarrow.parquet as pq
import shapely
import shapely.ops
from pyproj import Geod

RELEASE = "2026-11-18.0"
BUCKET = f"overturemaps-us-west-2/release/{RELEASE}/theme=buildings/type=building/"
PROXY = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
GEOD = Geod(ellps="WGS84")
SEARCH_M = 30.0
FETCH_DEG = 0.0006  # 约 65 米，取候选的外框
MIN_AREA = 300.0
BIG_AREA = 150_000.0
BAD_CLASS = {
    "house", "detached", "semidetached_house", "terrace", "apartments", "residential", "bungalow", "cabin",
    "dormitory", "houseboat", "static_caravan", "hut", "shed", "garage", "garages", "carport", "greenhouse",
    "glasshouse", "barn", "cowshed", "stable", "sty", "farm", "farm_auxiliary", "silo", "church", "chapel",
    "cathedral", "mosque", "temple", "synagogue", "shrine", "religious", "school", "kindergarten", "hospital",
    "parking", "roof", "boathouse", "toilets", "grandstand", "pavilion", "stadium", "sports_hall",
    "train_station", "transportation", "bunker", "ruins", "construction",
}
GOOD_PREC = {"建筑级", "建筑轮廓"}


def s3():
    kw = dict(anonymous=True, region="us-west-2")
    if PROXY:
        kw["proxy_options"] = PROXY
    return pafs.S3FileSystem(**kw)


def facilities(out_dir):
    d = pd.read_csv(os.path.join(out_dir, "global_dc_facilities.csv"), low_memory=False)
    d = d[d.lat.notna() & ~d.coord_precision.isin(["城市中心点", "近似（区域）"])].copy()
    return d[["dc_id", "name", "country_iso3", "lat", "lon", "coord_precision", "coord_source",
              "building_area_m2", "building_area_type"]].reset_index(drop=True)


# ---------------------------------------------------------------- fetch
def rowgroup_index(fs, cache):
    if os.path.exists(cache):
        return json.load(open(cache))
    files = [x.path for x in fs.get_file_info(pafs.FileSelector(BUCKET)) if x.type == pafs.FileType.File]

    def meta(p):
        m = pq.ParquetFile(p, filesystem=fs).metadata
        names = [m.schema.column(i).path for i in range(m.num_columns)]
        ix = [names.index(n) for n in ("bbox.xmin", "bbox.xmax", "bbox.ymin", "bbox.ymax")]
        out = []
        for g in range(m.num_row_groups):
            rg = m.row_group(g)
            st = [rg.column(i).statistics for i in ix]
            out.append([p, g, st[0].min, st[1].max, st[2].min, st[3].max, rg.num_rows])
        return out

    rows = []
    with ThreadPoolExecutor(32) as ex:
        for r in ex.map(meta, files):
            rows += r
    json.dump(rows, open(cache, "w"))
    return rows


def fetch(out_dir, raw_dir):
    os.makedirs(raw_dir, exist_ok=True)
    fs = s3()
    f = facilities(out_dir)
    idx = rowgroup_index(fs, os.path.join(raw_dir, "rowgroup_index.json"))
    rg = np.array([r[2:6] for r in idx])
    la, lo = f.lat.values, f.lon.values
    dx = FETCH_DEG / np.cos(np.radians(la))
    sel = np.zeros(len(rg), bool)
    for i in range(0, len(la), 500):
        a, o, x = la[i:i + 500, None], lo[i:i + 500, None], dx[i:i + 500, None]
        sel |= ((rg[:, 0] <= o + x) & (rg[:, 1] >= o - x) & (rg[:, 2] <= a + FETCH_DEG) & (rg[:, 3] >= a - FETCH_DEG)).any(0)
    todo = [idx[i] for i in np.where(sel)[0]]
    print(f"设施 {len(f)}，需读取 row group {len(todo)}/{len(idx)}", flush=True)
    boxes = shapely.box(lo - dx, la - FETCH_DEG, lo + dx, la + FETCH_DEG)
    tree = shapely.STRtree(boxes)
    cols = ["id", "geometry", "bbox", "class", "subtype", "height", "num_floors", "sources"]

    def read(item):
        p, g = item[0], item[1]
        for k in range(4):
            try:
                t = pq.ParquetFile(p, filesystem=fs).read_row_group(g, columns=cols)
                break
            except Exception:
                time.sleep(2 ** k)
        else:
            raise RuntimeError(f"读取失败 {p} rg{g}")
        b = t.column("bbox").combine_chunks()
        bb = shapely.box(*(b.field(k).to_numpy(zero_copy_only=False) for k in ("xmin", "ymin", "xmax", "ymax")))
        hit = np.unique(tree.query(bb, predicate="intersects")[0])
        if not len(hit):
            return None
        t = t.take(pa.array(hit))
        src = [";".join(sorted({s["dataset"] for s in (v or [])})) for v in t.column("sources").to_pylist()]
        return pa.table({
            "id": t.column("id"), "class": t.column("class"), "subtype": t.column("subtype"),
            "height": t.column("height"), "num_floors": t.column("num_floors"),
            "source_dataset": pa.array(src), "geometry": t.column("geometry"),
        })

    parts, t0 = [], time.time()
    with ThreadPoolExecutor(24) as ex:
        for i, r in enumerate(ex.map(read, todo)):
            if r is not None:
                parts.append(r)
            if i % 500 == 0:
                print(f"  {i}/{len(todo)}  {time.time() - t0:.0f}s", flush=True)
    t = pa.concat_tables(parts)
    t = t.take(pa.array(pd.Series(t.column("id").to_pylist()).drop_duplicates().index.values))
    pq.write_table(t, os.path.join(raw_dir, "overture_buildings_near_facilities.parquet"), compression="zstd")
    json.dump({"release": RELEASE, "bucket": "s3://" + BUCKET, "fetched": time.strftime("%Y-%m-%d"),
               "facilities": len(f), "rowgroups_read": len(todo), "buildings": t.num_rows,
               "license": "ODbL 1.0 (Overture Maps Foundation; © OpenStreetMap contributors 等)"},
              open(os.path.join(raw_dir, "META.json"), "w"), ensure_ascii=False, indent=1)
    print(f"候选建筑 {t.num_rows}")


# ---------------------------------------------------------------- match
def match(out_dir, raw_dir):
    f = facilities(out_dir)
    b = pq.read_table(os.path.join(raw_dir, "overture_buildings_near_facilities.parquet")).to_pandas()
    geom = shapely.from_wkb(b.geometry.values)
    b["area_m2"] = [abs(GEOD.geometry_area_perimeter(g)[0]) if g is not None and not g.is_empty else 0 for g in geom]
    tree = shapely.STRtree(geom)
    pts = shapely.points(f.lon.values, f.lat.values)
    rows = []
    for i, r in f.iterrows():
        dlat = SEARCH_M / 110_540
        dlon = SEARCH_M / (111_320 * np.cos(np.radians(r.lat)))
        cand = tree.query(shapely.box(r.lon - dlon, r.lat - dlat, r.lon + dlon, r.lat + dlat))
        best = None
        n_near = 0
        for j in cand:
            g = geom[j]
            inside = shapely.contains(g, pts[i]) or shapely.touches(g, pts[i])
            if inside:
                dist = 0.0
            else:
                p1, _ = shapely.ops.nearest_points(g, pts[i])
                dist = GEOD.inv(r.lon, r.lat, p1.x, p1.y)[2]
            if dist > SEARCH_M:
                continue
            n_near += 1
            cls = b["class"].iat[j]
            ok = (cls not in BAD_CLASS) and b.area_m2.iat[j] >= MIN_AREA
            key = (not ok, not inside, dist, -b.area_m2.iat[j])
            if best is None or key < best[0]:
                best = (key, j, inside, dist, ok)
        out = dict(dc_id=r.dc_id, lat=r.lat, lon=r.lon, coord_precision=r.coord_precision,
                   n_buildings_30m=n_near, existing_area_m2=r.building_area_m2, existing_area_type=r.building_area_type)
        if best is None:
            out.update(method="none")
        else:
            _, j, inside, dist, ok = best
            out.update(method=("inside" if inside else "nearest") if ok else "rejected",
                       distance_m=round(dist, 1), overture_id=b.id.iat[j], building_class=b["class"].iat[j],
                       building_subtype=b.subtype.iat[j], footprint_source=b.source_dataset.iat[j],
                       footprint_area_m2=round(b.area_m2.iat[j], 1), height_m=b.height.iat[j],
                       num_floors=b.num_floors.iat[j])
        rows.append(out)
    m = pd.DataFrame(rows)
    ok = m.method.isin(["inside", "nearest"])
    share = m[ok].groupby("overture_id").dc_id.transform("count")
    m.loc[ok, "facilities_sharing_building"] = share
    lvl = np.where((m.method == "inside") & m.coord_precision.isin(GOOD_PREC), 2,
          np.where((m.method == "inside") | ((m.method == "nearest") & (m.distance_m <= 10) & m.coord_precision.isin(GOOD_PREC)), 1, 0))
    down = (m.footprint_area_m2 > BIG_AREA) | (m.facilities_sharing_building >= 3)
    lvl = np.where(down, np.maximum(lvl - 1, 0), lvl)
    m["confidence"] = np.where(ok, pd.Series(lvl).map({2: "高", 1: "中", 0: "低"}), "")
    notes = []
    for _, r in m.iterrows():
        n = []
        if r.method == "rejected":
            n.append("30米内仅有住宅/小型等不合理建筑")
        if ok.loc[_] and r.footprint_area_m2 > BIG_AREA:
            n.append("轮廓>15万m²，可能是园区或仓库合并轮廓")
        if ok.loc[_] and r.facilities_sharing_building >= 2:
            n.append(f"{int(r.facilities_sharing_building)}个设施共用此楼，面积为整栋楼")
        notes.append("；".join(n))
    m["note"] = notes
    m.to_csv(os.path.join(out_dir, "facility_building_footprint.csv"), index=False, encoding="utf-8")
    print(m.method.value_counts().to_dict(), m[ok].confidence.value_counts().to_dict())
    return m


# ---------------------------------------------------------------- apply
EST_COLS = ["building_area_est_m2", "building_area_est_type", "building_area_est_source",
            "building_area_est_method", "building_area_est_confidence"]


def apply(out_dir):
    m = pd.read_csv(os.path.join(out_dir, "facility_building_footprint.csv"), low_memory=False)
    m = m[m.method.isin(["inside", "nearest"])]
    m = m[m.existing_area_m2.isna()]  # 只补无面积的设施，已有申报/轮廓面积不动
    for fn in ("global_dc_facilities.csv", "global_dc_facilities_with_coords.csv"):
        p = os.path.join(out_dir, fn)
        d = pd.read_csv(p, low_memory=False, dtype=str, keep_default_na=False)
        d = d.drop(columns=[c for c in EST_COLS if c in d.columns])
        j = d[["dc_id", "lat", "lon"]].merge(m, on="dc_id", how="left", suffixes=("", "_m"))
        same = (pd.to_numeric(j.lat, errors="coerce") - j.lat_m).abs().lt(1e-5) & \
               (pd.to_numeric(j.lon, errors="coerce") - j.lon_m).abs().lt(1e-5)  # 坐标变了就不套用旧匹配
        j = j[same.values].set_index("dc_id")
        meth = j.method.map({"inside": "点在轮廓内", "nearest": "最近轮廓"}) + \
            np.where(j.method == "nearest", "（" + j.distance_m.round(0).astype("Int64").astype(str) + "米）", "")
        est = pd.DataFrame({
            "building_area_est_m2": j.footprint_area_m2.round(0).astype("Int64").astype(str),
            "building_area_est_type": "建筑占地（轮廓估算）",
            "building_area_est_source": "Overture " + RELEASE + "：" + j.footprint_source.fillna("") ,
            "building_area_est_method": meth,
            "building_area_est_confidence": j.confidence,
        })
        d = d.join(est, on="dc_id")
        d[EST_COLS] = d[EST_COLS].fillna("")
        d.to_csv(p, index=False, encoding="utf-8")
        print(fn, "补面积", (d.building_area_est_m2 != "").sum(), d.building_area_est_confidence.value_counts().to_dict())


if __name__ == "__main__":
    step, out = sys.argv[1], sys.argv[2]
    raw = sys.argv[3] if len(sys.argv) > 3 else None
    if step in ("fetch", "all"):
        fetch(out, raw)
    if step in ("match", "all"):
        match(out, raw)
    if step in ("apply", "all"):
        apply(out)
