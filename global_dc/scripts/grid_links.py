"""把数据中心挂到电网：最近变电站、最近高压输电线、共用变电站/线路的设施群。

用法（在 build.py 之后运行）:
  python -I grid_links.py fetch <raw_dir>             # 从 Overture S3 取全球 OSM 变电站/输电线/电厂，存 raw_dir
  python -I grid_links.py match <out_dir> <raw_dir>   # 匹配，写 out_dir/grid/*.csv
  python -I grid_links.py all   <out_dir> <raw_dir>

来源：OpenStreetMap power=substation / power=line / power=cable / power=plant
（© OpenStreetMap contributors，ODbL 1.0），通过 Overture Maps Foundation base 主题
infrastructure 类型（subtype=power）的官方 GeoParquet 发布取得，原始 OSM 标签保存在 source_tags，
s3://overturemaps-us-west-2/release/<RELEASE>/theme=base/type=infrastructure/ ，匿名读取。
不用 opengridworks 等二次转载。minor_line（配电线）、杆塔、发电机组不取。

匹配规则见 match() 的说明和 README。距离为 WGS84 椭球近似（局部等距投影），单位米。
"""
import json, math, os, re, sys, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.fs as pafs
import pyarrow.parquet as pq
import shapely

RELEASE = "2026-11-18.0"
BUCKET = f"overturemaps-us-west-2/release/{RELEASE}/theme=base/type=infrastructure/"
PROXY = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
KEEP = {"substation": "substation", "power_line": "line", "cable": "line", "plant": "plant"}
R_EARTH = 6371008.8

# 匹配参数
SUB_SEARCH_M = 20_000      # 最近变电站搜索上限
LINE_SEARCH_M = 10_000     # 最近输电线搜索上限
CAND_RADIUS_M = 10_000     # 候选/替代变电站半径
CAND_MAX = 5
HV_KV = 110                # “输电级”变电站/线路门槛（≥110 kV，或 OSM substation=transmission）
LIKELY_MAX_M = {"高": 1_000, "中": 3_000}  # 推定接入变电站的距离分档


def s3():
    kw = dict(anonymous=True, region="us-west-2")
    if PROXY:
        kw["proxy_options"] = PROXY
    return pafs.S3FileSystem(**kw)


# ---------------------------------------------------------------- fetch
def fetch(raw_dir):
    os.makedirs(raw_dir, exist_ok=True)
    fs = s3()
    files = sorted(x.path for x in fs.get_file_info(pafs.FileSelector(BUCKET)) if x.type == pafs.FileType.File)
    jobs = []
    for p in files:
        n = pq.ParquetFile(p, filesystem=fs).metadata.num_row_groups
        jobs += [(p, g) for g in range(n)]
    print(f"{len(files)} 个文件，{len(jobs)} 个 row group", flush=True)
    cols = ["id", "geometry", "class", "names", "source_tags", "sources"]

    def read(job):
        p, g = job
        for k in range(5):
            try:
                pf = pq.ParquetFile(p, filesystem=fs)
                t = pf.read_row_group(g, columns=["subtype", "class"])
                st, cl = t.column("subtype").to_pylist(), t.column("class").to_pylist()
                hit = [i for i, (s, c) in enumerate(zip(st, cl)) if s == "power" and c in KEEP]
                if not hit:
                    return None
                t = pf.read_row_group(g, columns=cols).take(pa.array(hit))
                break
            except Exception as e:  # 网络抖动重试
                err = e
                time.sleep(2 ** k)
        else:
            raise RuntimeError(f"读取失败 {p} rg{g}: {err}")
        tags = [json.dumps(dict(v or []), ensure_ascii=False) for v in t.column("source_tags").to_pylist()]
        names = [(v or {}).get("primary") for v in t.column("names").to_pylist()]
        rec = []
        for v in t.column("sources").to_pylist():
            v = [s for s in (v or []) if s.get("dataset") == "OpenStreetMap"]
            rec.append(v[0]["record_id"] if v else None)
        return pa.table({"id": t.column("id"), "class": t.column("class"), "name": pa.array(names, pa.string()),
                         "osm_id": pa.array(rec, pa.string()), "tags": pa.array(tags), "geometry": t.column("geometry")})

    parts, t0 = [], time.time()
    with ThreadPoolExecutor(16) as ex:
        for i, r in enumerate(ex.map(read, jobs)):
            if r is not None:
                parts.append(r)
            if i % 200 == 0:
                print(f"  {i}/{len(jobs)}  {time.time() - t0:.0f}s", flush=True)
    t = pa.concat_tables(parts)
    cls = np.array(t.column("class").to_pylist())
    for kind in ("substation", "line", "plant"):
        m = np.isin(cls, [k for k, v in KEEP.items() if v == kind])
        sub = t.filter(pa.array(m))
        pq.write_table(sub, os.path.join(raw_dir, f"osm_power_{kind}.parquet"), compression="zstd")
        print(f"{kind}: {sub.num_rows}", flush=True)
    json.dump({"source": "OpenStreetMap via Overture Maps base/infrastructure", "release": RELEASE,
               "license": "ODbL 1.0, © OpenStreetMap contributors", "classes": KEEP,
               "fetched_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
              open(os.path.join(raw_dir, "META.json"), "w"), ensure_ascii=False, indent=1)


# ---------------------------------------------------------------- 工具
def parse_kv(v):
    """OSM voltage 字段（伏特，分号分隔）-> 千伏列表。"""
    out = []
    for x in re.split(r"[;,/]", str(v or "")):
        x = x.strip().lower().replace(" ", "")
        if not x:
            continue
        try:
            if x.endswith("kv"):
                kv = float(x[:-2])
            else:
                kv = float(x) / 1000.0
        except ValueError:
            continue
        if 0.1 <= kv <= 1500:
            out.append(round(kv, 1))
    return sorted(set(out), reverse=True)


def kv_str(l):
    return ";".join(f"{v:g}" for v in l)


def local_m(lat0, lon0, geom):
    """把几何体投影到以 (lat0, lon0) 为中心的局部等距平面（米），返回 shapely 几何。"""
    k = math.cos(math.radians(lat0))
    return shapely.transform(geom, lambda c: np.c_[(c[:, 0] - lon0) * k * 111_320.0, (c[:, 1] - lat0) * 110_574.0])


def facilities(out_dir):
    d = pd.read_csv(os.path.join(out_dir, "global_dc_facilities.csv"), low_memory=False)
    keep = ["dc_id", "name", "operator", "country_iso3", "city", "admin1", "address", "lat", "lon", "coord_precision",
            "facility_type", "it_capacity_mw", "status"]
    return d[d.lat.notna()][keep].reset_index(drop=True)


def load_layer(raw_dir, kind):
    t = pq.read_table(os.path.join(raw_dir, f"osm_power_{kind}.parquet")).to_pandas()
    t["geom"] = shapely.from_wkb(t.geometry.values)
    t = t.drop(columns="geometry")
    tags = [json.loads(x) for x in t.tags]
    t["kv"] = [parse_kv(g.get("voltage")) for g in tags]
    t["max_kv"] = [v[0] if v else np.nan for v in t.kv]
    t["operator"] = [g.get("operator") for g in tags]
    t["osm_kind"] = [g.get("substation") or g.get("plant:source") or g.get("power") for g in tags]
    t["ref"] = [g.get("ref") for g in tags]
    if t.name.isna().any():
        t["name"] = t.name.fillna(pd.Series([g.get("name") for g in tags], index=t.index))
    t["_tags"] = tags
    return t


# ---------------------------------------------------------------- match
STOP = set("""data datacenter datacentre center centre dc dcs ltd inc llc gmbh limited the corp corporation group
technologies technology campus park substation power energy electric electricity holdings sa ag co company services
solutions international global digital network networks telecom communications systems de la le des und of and
north south east west new city building site phase colocation colo cloud internet hosting bv nv plc pty spa srl kk
station primary grid national""".split())
# 电力公司/机构常见词，不作名称证据
GENERIC = set("""stadtwerke netze netz innovation eastern western northern southern project projects valley
county state public municipal utility utilities authority district cooperative coop works river lake
mountain hill airport port university college hospital industrial road avenue street drive lane
silicon energi energia energie quality universit amazonas roraima""".split())
DC_WORDS = re.compile(r"data ?cent|datacent|rechenzentrum|centre de donn|centro de datos|centro dati|数据中心|データセンター|\bdc\b", re.I)
PRIVATE_SUB = {"industrial", "customer"}
SKIP_SUB = {"minor_distribution", "traction"}  # 杆上/箱式配电变压器、铁路牵引变电站，不作为接入变电站
PLACE_FREQ = 50  # 在 ≥50 个变电站名称里出现的词视为地名/通用词，不作名称证据


def tokens(*xs):
    out = set()
    for x in xs:
        if isinstance(x, str):
            for t in re.split(r"[^0-9a-z]+", x.lower()):
                if len(t) >= 4 and t not in STOP and not t.isdigit():
                    out.add(t)
    return out


def fac_geoms(fac, out_dir):
    """设施几何：有中/高置信建筑轮廓的用轮廓，否则用点。"""
    pts = shapely.points(fac.lon.values, fac.lat.values)
    try:
        fp = pd.read_csv(os.path.join(out_dir, "facility_building_footprint.csv"), usecols=["dc_id", "overture_id", "confidence"])
        rd = os.path.join(os.path.dirname(out_dir.rstrip("/")), "raw", "overture_buildings_2026-11-18",
                          "overture_buildings_near_facilities.parquet")
        b = pq.read_table(rd, columns=["id", "geometry"]).to_pandas()
    except FileNotFoundError:
        return pts, np.zeros(len(fac), bool)
    fp = fp[fp.confidence.isin(["高", "中"])].merge(b, left_on="overture_id", right_on="id")
    gmap = dict(zip(fp.dc_id, shapely.from_wkb(fp.geometry.values)))
    geo = np.array([gmap.get(d, p) for d, p in zip(fac.dc_id, pts)], dtype=object)
    return geo, fac.dc_id.isin(gmap).values


def near(fac_geo, lat, lon, feats_geom, tree, search_m, k):
    """每个设施在 search_m 内按几何距离（设施轮廓/点 到 要素）排序的前 k 个 -> {i: [(j, 距离米)]}。"""
    deg = search_m / 111_000.0
    res = {}
    for i in range(len(lat)):
        dlon = deg / max(math.cos(math.radians(lat[i])), 0.05)
        cand = tree.query(shapely.box(lon[i] - dlon, lat[i] - deg, lon[i] + dlon, lat[i] + deg))
        if not len(cand):
            continue
        fg = local_m(lat[i], lon[i], fac_geo[i])
        dist = shapely.distance(fg, local_m(lat[i], lon[i], feats_geom[cand]))
        o = np.argsort(dist)[:k]
        out = [(int(cand[j]), float(dist[j])) for j in o if dist[j] <= search_m]
        if out:
            res[i] = out
    return res


def line_termini(line):
    """输电线段的“真终点”：只属于一条线段的端点（不是两段线的拼接处）。"""
    ends = []
    for j, g in enumerate(line.geom.values):
        if g.geom_type == "MultiLineString":
            gs = list(g.geoms)
        elif g.geom_type == "LineString":
            gs = [g]
        else:
            continue
        for x in gs:
            c = shapely.get_coordinates(x)
            if len(c) >= 2:
                ends.append((j, round(c[0, 0], 5), round(c[0, 1], 5)))
                ends.append((j, round(c[-1, 0], 5), round(c[-1, 1], 5)))
    cnt = Counter((x, y) for _, x, y in ends)
    t = [(j, x, y) for j, x, y in ends if cnt[(x, y)] == 1]
    return pd.DataFrame(t, columns=["line_row", "lon", "lat"])


def sub_row(x, d, prefix="sub"):
    return {f"{prefix}_id": x.id, f"{prefix}_osm_id": x.osm_id, f"{prefix}_name": x["name"],
            f"{prefix}_operator": x.operator, f"{prefix}_kv": kv_str(x.kv), f"{prefix}_type": x.osm_kind,
            f"{prefix}_dist_m": round(d)}


def match(out_dir, raw_dir):
    """推定每个设施的接入变电站（空间推断，不是电网公司公布的真实供电关系）。

    OSM substation=minor_distribution（杆上/箱式变压器）和 traction（铁路牵引）不参与。
    对每个设施取 20 km 内最近 30 个变电站为候选，按证据从强到弱选一个，写 link_basis：
      高  A 名称/运营商指向：变电站名称或运营商与设施名称/运营商共享专有词（≤2 km；地名和常见词已剔除），
          或变电站名称含“数据中心”字样（≤300 m）
        B 紧邻：变电站与设施轮廓（无轮廓时用点）距离 ≤300 m，且设施坐标为建筑级
        C 专用变电站：OSM substation=industrial/customer 且 ≤500 m
        D 高压线终点进园区：某条 ≥33 kV 线路的真终点在设施 ≤200 m 内（取该终点 1 km 内最近变电站，
          若无则只记录线路，说明可能是未标注的用户变电站）
      中  E ≤3 km 且电压匹配：大型（≥20 MW）/云/AI 设施要求输电级（≥110 kV 或 transmission），
          其他设施任一变电站
      低  F 仅最近邻（20 km 内最近的变电站）
    坐标为城市中心点/区域近似的设施一律降为“低”。
    """
    od = os.path.join(out_dir, "grid")
    os.makedirs(od, exist_ok=True)
    fac = facilities(out_dir)
    sub = load_layer(raw_dir, "substation")
    line = load_layer(raw_dir, "line")
    n_minor = int(sub.osm_kind.isin(SKIP_SUB).sum())
    sub = sub[~sub.osm_kind.isin(SKIP_SUB)].reset_index(drop=True)
    sub["is_hv"] = (sub.max_kv >= HV_KV) | (sub.osm_kind == "transmission")
    # 名称证据只用“专有词”：去掉设施所在城市/州/地址里的词（地名），以及在很多变电站名称里出现的常见词
    freq = Counter(t for n in sub["name"] for t in tokens(n))
    common_words = {t for t, c in freq.items() if c >= PLACE_FREQ}
    places = set()
    for col in ("city", "admin1", "country_iso3"):
        places |= tokens(*fac[col].dropna().astype(str).unique())
    places |= GENERIC
    cg = os.path.join(os.path.dirname(out_dir.rstrip("/")), "raw", "countries.geojson")
    if os.path.exists(cg):  # 国家名
        places |= tokens(*[x["properties"].get("name") for x in json.load(open(cg))["features"]])
    sub["tok"] = [tokens(n, o) - common_words - places for n, o in zip(sub["name"], sub.operator)]
    sub["dc_named"] = [bool(DC_WORDS.search(str(n or ""))) for n in sub["name"]]
    line = line[(line["class"] == "power_line") | (line.max_kv >= 33)].reset_index(drop=True)
    line["max_kv_f"] = line.max_kv.fillna(0)
    print(f"设施 {len(fac)}，变电站 {len(sub)}，输电线/高压电缆段 {len(line)}", flush=True)

    geo, has_fp = fac_geoms(fac, out_dir)
    lat, lon = fac.lat.values, fac.lon.values
    t0 = time.time()
    sg = sub.geom.values
    ns = near(geo, lat, lon, sg, shapely.STRtree(sg), SUB_SEARCH_M, 30)
    print(f"变电站近邻 {time.time() - t0:.0f}s，有轮廓 {has_fp.sum()}", flush=True)
    hv_line = line[line.max_kv_f >= HV_KV].reset_index(drop=True)
    nl = near(geo, lat, lon, line.geom.values, shapely.STRtree(line.geom.values), LINE_SEARCH_M, 1)
    nlh = near(geo, lat, lon, hv_line.geom.values, shapely.STRtree(hv_line.geom.values), LINE_SEARCH_M, 1)
    term = line_termini(line)
    tg = shapely.points(term.lon.values, term.lat.values)
    nt = near(geo, lat, lon, tg, shapely.STRtree(tg), 200, 3)
    print(f"全部近邻 {time.time() - t0:.0f}s，线路真终点 {len(term)}", flush=True)
    sub_tree = shapely.STRtree(sg)

    big = (fac.it_capacity_mw.fillna(0).ge(20) | fac.facility_type.isin(["AI相关", "云计算相关"])).values
    good_prec = fac.coord_precision.isin(["建筑级", "建筑轮廓", "建筑级（地址编码）"]).values
    poor_prec = fac.coord_precision.isin(["城市中心点", "近似（区域）"]).values

    rows, cands = [], []
    for i, f in fac.iterrows():
        r = dict(dc_id=f.dc_id, lat=f.lat, lon=f.lon, coord_precision=f.coord_precision,
                 geom_used="建筑轮廓" if has_fp[i] else "点", large_load=bool(big[i]))
        s = ns.get(i, [])
        ftok = tokens(f["name"], f.operator) - tokens(f.city, f.admin1, f.address)
        pick = None  # (j, d, conf, code, basis)
        # A 名称/运营商
        for j, d in s:
            x = sub.iloc[j]
            common = ftok & x.tok
            if common and d <= 2000:
                pick = (j, d, "高", "A", f"变电站名称/运营商与设施共享词 {','.join(sorted(common))}"); break
            if x.dc_named and d <= 300:
                pick = (j, d, "高", "A", "变电站名称含数据中心字样（≤300 m）"); break
        # B 紧邻 / C 专用变电站
        if pick is None:
            for j, d in s:
                x = sub.iloc[j]
                if d <= 300 and good_prec[i]:
                    pick = (j, d, "高", "B", "变电站紧邻设施（≤300 m）" + ("，按建筑轮廓量" if has_fp[i] else ""))
                    break
                if d <= 500 and x.osm_kind in PRIVATE_SUB:
                    pick = (j, d, "高", "C", f"≤500 m 的用户专用变电站（substation={x.osm_kind}）"); break
                if d > 500:
                    break
        # D 线路终点进园区
        term_line = None
        if i in nt:
            tj, td = nt[i][0]
            term_line = line.iloc[int(term.line_row.iat[tj])]
            if pick is None:
                p = tg[tj]
                c = sub_tree.query(p.buffer(0.012))
                best = None
                if len(c):
                    dd = shapely.distance(local_m(lat[i], lon[i], p), local_m(lat[i], lon[i], sg[c]))
                    k = int(np.argmin(dd))
                    if dd[k] <= 1000:
                        best = int(c[k])
                kvs = kv_str(term_line.kv) or "未标电压"
                if best is not None:
                    dbest = float(shapely.distance(local_m(lat[i], lon[i], geo[i]), local_m(lat[i], lon[i], sg[best])))
                    pick = (best, dbest, "高", "D", f"高压线（{kvs} kV）终点距设施 {td:.0f} m，取终点 1 km 内变电站")
                else:
                    pick = (None, td, "高", "D", f"高压线（{kvs} kV）终点距设施 {td:.0f} m，附近无已标注变电站（可能是未标注的用户变电站）")
        # E 距离+电压
        if pick is None:
            for j, d in s:
                if d > LIKELY_MAX_M["中"]:
                    break
                if (not big[i]) or sub.is_hv.iat[j]:
                    pick = (j, d, "中", "E", ("大负荷设施，3 km 内最近输电级变电站" if big[i] else "3 km 内最近变电站")); break
        # F 最近邻
        if pick is None and s:
            j, d = s[0]
            pick = (j, d, "低", "F", "仅最近邻（20 km 内最近变电站）")
        if pick is None:
            pick = (None, np.nan, "无", "", "20 km 内无 OSM 变电站")
        j, d, conf, code, basis = pick
        if poor_prec[i] and conf != "无":
            conf, basis = "低", basis + "；设施坐标为城市/区域近似，降为低"
        r.update(link_confidence=conf, link_code=code, link_basis=basis)
        if j is not None:
            r.update(sub_row(sub.iloc[j], d, "link_sub"))
            r["link_sub_is_hv"] = bool(sub.is_hv.iat[j])
        if term_line is not None:
            r.update(term_line_id=term_line.id, term_line_osm_id=term_line.osm_id, term_line_kv=kv_str(term_line.kv),
                     term_line_operator=term_line.operator)
        # 最近任一变电站 / 输电级变电站、10 km 内候选（用于替代分析）
        if s:
            r.update(sub_row(sub.iloc[s[0][0]], s[0][1], "nearest_sub"))
            hv = [(j2, d2) for j2, d2 in s if sub.is_hv.iat[j2]]
            if hv:
                r.update(sub_row(sub.iloc[hv[0][0]], hv[0][1], "nearest_hv_sub"))
            within = [(j2, d2) for j2, d2 in s if d2 <= CAND_RADIUS_M]
            r["n_sub_10km"] = len(within)
            r["n_hv_sub_10km"] = sum(bool(sub.is_hv.iat[j2]) for j2, _ in within)
            for rank, (j2, d2) in enumerate(within[:CAND_MAX], 1):
                y = sub.iloc[j2]
                cands.append(dict(dc_id=f.dc_id, rank=rank, **sub_row(y, d2), is_hv=bool(y.is_hv),
                                  is_link=(j2 == j)))
        else:
            r["n_sub_10km"] = r["n_hv_sub_10km"] = 0
        for key, src, tab in (("nearest_line", nl, line), ("nearest_hv_line", nlh, hv_line)):
            h = src.get(i)
            if h:
                x = tab.iloc[h[0][0]]
                r.update({f"{key}_id": x.id, f"{key}_osm_id": x.osm_id, f"{key}_name": x["name"] or x.ref,
                          f"{key}_operator": x.operator, f"{key}_kv": kv_str(x.kv), f"{key}_dist_m": round(h[0][1])})
        rows.append(r)
    m = pd.DataFrame(rows)

    # 共用同一推定接入变电站 / 同一输电级线路的设施群（只用置信度高、中的关联）
    fx_all = fac.set_index("dc_id")
    groups = []
    for key, idcol, lab, info_tab in (("sub", "link_sub_id", "共用推定接入变电站", sub),
                                      ("hvline", "nearest_hv_line_id", "共用最近输电级线路（≤3 km）", hv_line)):
        ok = m[idcol].notna() & m.link_confidence.isin(["高", "中"])
        if key == "hvline":
            ok &= m.nearest_hv_line_dist_m <= 3000
        info_ix = info_tab.set_index("id")
        gid = {}
        for k, grp in m[ok].groupby(idcol):
            if len(grp) < 2:
                continue
            fx = fx_all.loc[grp.dc_id]
            gname = f"G{key.upper()}{len(gid) + 1:05d}"
            gid[k] = gname
            info = info_ix.loc[k]
            groups.append(dict(group_id=gname, group_type=lab, feature_id=k, osm_id=info.osm_id,
                               feature_name=info["name"], operator=info.operator, kv=kv_str(info.kv),
                               n_facilities=len(grp), n_high_conf=int((grp.link_confidence == "高").sum()),
                               countries=";".join(sorted(fx.country_iso3.dropna().unique())),
                               sum_it_mw_known=round(fx.it_capacity_mw.sum(), 1),
                               n_cloud_ai=int(fx.facility_type.isin(["AI相关", "云计算相关"]).sum()),
                               operators=";".join(sorted(fx.operator.dropna().astype(str).unique())[:15]),
                               dc_ids=";".join(grp.dc_id)))
        m[f"{key}_group_id"] = m[idcol].map(gid)
    gdf = pd.DataFrame(groups).sort_values(["group_type", "n_facilities"], ascending=[True, False])

    m.to_csv(os.path.join(od, "facility_grid_link.csv"), index=False)
    pd.DataFrame(cands).to_csv(os.path.join(od, "facility_substation_candidates.csv"), index=False)
    gdf.to_csv(os.path.join(od, "shared_grid_groups.csv"), index=False)
    rep = report(m, sub, line, gdf, n_minor)
    json.dump(rep, open(os.path.join(od, "grid_coverage_report.json"), "w"), ensure_ascii=False, indent=1)
    print(json.dumps(rep, ensure_ascii=False, indent=1))


def report(m, sub, line, gdf, n_minor=0):
    def q(s):
        s = s.dropna()
        return {p: float(np.percentile(s, p)) for p in (25, 50, 75, 90)} if len(s) else {}
    gt = gdf.group_type if len(gdf) else pd.Series(dtype=str)
    return {
        "说明": "空间推断，不是电网公司公布的真实供电关系",
        "设施（有坐标）": len(m),
        "OSM 变电站（不含 minor_distribution/traction）": len(sub), "剔除的 minor_distribution/traction": n_minor, "其中输电级(≥110kV或transmission)": int(sub.is_hv.sum()),
        "变电站有电压标签": int(sub.max_kv.notna().sum()), "变电站有运营商": int(sub.operator.notna().sum()),
        "OSM 输电线/高压电缆段": len(line),
        "推定接入置信度": m.link_confidence.value_counts().to_dict(),
        "依据代码": m.link_code.value_counts().to_dict(),
        "推定接入变电站距离分位数_m": q(m.get("link_sub_dist_m", pd.Series(dtype=float))),
        "最近变电站距离分位数_m": q(m.get("nearest_sub_dist_m", pd.Series(dtype=float))),
        "最近输电级变电站距离分位数_m": q(m.get("nearest_hv_sub_dist_m", pd.Series(dtype=float))),
        "最近输电级线路距离分位数_m": q(m.get("nearest_hv_line_dist_m", pd.Series(dtype=float))),
        "共用变电站群数": int((gt == "共用推定接入变电站").sum()),
        "共用变电站群覆盖设施": int(m.sub_group_id.notna().sum()),
        "共用输电线群数": int(gt.str.startswith("共用最近输电级线路").sum()),
        "共用输电线群覆盖设施": int(m.hvline_group_id.notna().sum()),
    }


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "fetch":
        fetch(sys.argv[2])
    elif cmd == "match":
        match(sys.argv[2], sys.argv[3])
    elif cmd == "all":
        fetch(sys.argv[3]); match(sys.argv[2], sys.argv[3])
