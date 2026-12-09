"""市场级 IT 容量：市场→设施映射、自上而下分摊、与单栋值/面积估算对比（2026-12-09）。

用法：python -I scripts/market_capacity.py <raw_dir> <out_dir>
  在 capacity_estimate.py 之后运行（需要 it_capacity_est_mw 列）。不改 it_capacity_mw（来源值）和 it_capacity_est_*（面积估算）。

输入：
  raw/market_capacity_<日期>/markets.csv          市场定义：国家 + 若干圆（中心经纬度、半径 km），alloc=1 的参与分摊
  raw/market_capacity_<日期>/market_capacity.csv  人工转录的市场 MW（CBRE、Cushman & Wakefield、官方统计），每行带口径、年份、来源、置信度

方法：
  1. 设施归属：坐标落在某个 alloc=1 市场的任一圆内（且国家一致）即属该市场；落在多个市场时取 距离/半径 最小者。
     alloc=0 的市场（CBRE 的 Northern Virginia、Hillsboro 等更小口径，以及全国官方值）只用于核对表。
  2. 市场参考总量 T：优先 Cushman & Wakefield 的“运营中 IT 负载”（含超大规模自建，最接近主表的收录范围），
     顺序 APAC H1 2026 > 全球 2026（2025 年末）> EMEA H2 2025 > CBRE APAC Q1 2026 > CBRE 托管库存（仅托管，偏小）。
  3. 市场内“运营中”设施（状态 运营中 / 部分运营 / 未知）分三类：
       已知：有来源容量值 且口径为 IT 负载 / 未区分 / 估算（总电力按 PUE 折成 IT，PUE 缺省 1.4）；规划容量、电网接入容量不算已知。
             同一市场内容量取整相同、相距 < 5 km、来源不同的已知记录视为重复收录，只计一次。
       面积估算：无已知值、有 it_capacity_est_mw。
       无信息：两者都没有。
  4. 剩余量 R = T − Σ已知。R > 0 时按权重分给“面积估算”和“无信息”设施：权重 = 面积估算值；无信息者取本市场
     （已知 + 估算）值的 P25（不足 5 个取全球 P25），避免把小机房当成中位规模。R ≤ 0 的市场不分摊并标注。
  5. 核对：每个市场输出 Σ已知/T、(Σ已知+Σ估算)/T、缩放系数 R/Σ估算（≈1 说明面积估算与市场总量吻合，>1 说明主表漏设施或估算偏小）。

输出：
  global_dc_facilities*.csv 新增列 market_id / market_name / market_it_mw / market_ref_source /
      it_capacity_mkt_mw / it_capacity_mkt_method / it_capacity_mkt_confidence（分摊值只给无已知值的设施，置信度“低”）
  output/market/market_capacity_check.csv  每个市场的参考总量、各来源对照、已知/估算合计、覆盖率、缩放系数
  output/market/market_capacity_sources.csv 原始市场 MW（带 market_name）
  output/market/market_report.json
"""
import glob, json, math, os, sys

import numpy as np
import pandas as pd

REF_ORDER = [("CW_APAC_H126", "operational"), ("CW_GDCMC26", "operational"), ("CW_EMEA_H225", "operational"),
             ("CBRE_APAC26", "operational"), ("CBRE_NA_H126", "colo_inventory"), ("CBRE_GL26", "colo_inventory")]
OPER = {"运营中", "部分运营", "未知"}
KNOWN_BASIS = {"IT 负载", "未区分", "估算", "总电力"}
COLS = ["market_id", "market_name", "market_it_mw", "market_ref_source", "it_capacity_mkt_mw", "it_capacity_mkt_method",
        "it_capacity_mkt_confidence"]


def hav(lat1, lon1, lat2, lon2):
    p = np.pi / 180
    a = np.sin((lat2 - lat1) * p / 2) ** 2 + np.cos(lat1 * p) * np.cos(lat2 * p) * np.sin((lon2 - lon1) * p / 2) ** 2
    return 6371 * 2 * np.arcsin(np.sqrt(a))


def circles(s):
    return [tuple(float(x) for x in c.split(",")) for c in s.split(";")]


def assign(d, mk):
    """返回 Series：每个设施的 (market_id, d/r) 最佳匹配；只看 mk 中的市场。"""
    lat = pd.to_numeric(d.lat, errors="coerce").values
    lon = pd.to_numeric(d.lon, errors="coerce").values
    best = np.full(len(d), np.inf)
    mid = np.array([""] * len(d), dtype=object)
    for _, m in mk.iterrows():
        same = (d.country_iso3 == m.country_iso3).values
        for la, lo, r in circles(m.centers):
            q = hav(lat, lon, la, lo) / r
            ok = same & (q <= 1) & (q < best)
            best[ok] = q[ok]
            mid[ok] = m.market_id
    return pd.Series(mid, index=d.index)


def find_dups(d, known, it_known, km=5):
    """疑似重复收录：同一市场、容量取整相同、相距 < km、且容量来源属不同数据源（如 tedngai 与 Epoch 各收录一次）。
    同一来源的同值记录（如 ATLAS 同一园区多栋 36 MW）视为不同建筑，不算重复。"""
    lat = pd.to_numeric(d.lat, errors="coerce")
    lon = pd.to_numeric(d.lon, errors="coerce")
    fam = d.capacity_source.str.split(r"[:(（]", n=1, regex=True).str[0]
    k = pd.DataFrame({"m": d.market_id, "v": it_known.round(0), "lat": lat, "lon": lon, "fam": fam})[known & (d.market_id != "")]
    dup = pd.Series(False, index=d.index)
    for _, g in k.groupby(["m", "v"]):
        if len(g) < 2:
            continue
        idx = list(g.index)
        for j in range(1, len(idx)):
            for i in idx[:j]:
                if dup[i]:
                    continue
                if g.fam[i] != g.fam[idx[j]] and hav(g.lat[i], g.lon[i], g.lat[idx[j]], g.lon[idx[j]]) < km:
                    dup[idx[j]] = True
                    break
    return dup


def main(raw, out):
    src_dir = sorted(glob.glob(os.path.join(raw, "market_capacity_*")))[-1]
    mk = pd.read_csv(os.path.join(src_dir, "markets.csv"), dtype=str, keep_default_na=False)
    mc = pd.read_csv(os.path.join(src_dir, "market_capacity.csv"), dtype=str, keep_default_na=False)
    mc["value_mw"] = mc.value_mw.astype(float)
    name = dict(zip(mk.market_id, mk.market_name))

    p = os.path.join(out, "global_dc_facilities.csv")
    d = pd.read_csv(p, low_memory=False, dtype=str, keep_default_na=False)
    d["market_id"] = assign(d, mk[mk.alloc == "1"])
    cmp_id = assign(d, mk[mk.alloc == "0"])  # 对照口径（不参与分摊），可与 market_id 同时存在

    mw = pd.to_numeric(d.it_capacity_mw, errors="coerce")
    pue = pd.to_numeric(d.pue, errors="coerce").where(lambda x: (x >= 1) & (x <= 3)).fillna(1.4)
    it_known = mw.where(d.capacity_basis.isin(KNOWN_BASIS))
    it_known = it_known.where(d.capacity_basis != "总电力", it_known / pue)
    est = pd.to_numeric(d.it_capacity_est_mw, errors="coerce")
    oper = d.status.isin(OPER)
    known = oper & it_known.notna() & (it_known > 0)
    dup = find_dups(d, known, it_known)
    known_cnt = known & ~dup
    has_est = oper & ~known & est.notna() & (est > 0)
    noinfo = oper & ~known & ~has_est
    vals = pd.concat([it_known[known], est[has_est]])
    glob_p25 = float(vals.quantile(0.25))

    res = pd.DataFrame("", index=d.index, columns=COLS)
    res["market_id"] = d.market_id
    rows = []
    for _, m in mk.iterrows():
        sub = mc[mc.market_id == m.market_id]
        ref = None
        for s, metric in REF_ORDER:
            r = sub[(sub.source_id == s) & (sub.metric == metric)]
            if len(r):
                ref = r.iloc[0]
                break
        inm = (d.market_id == m.market_id) if m.alloc == "1" else (cmp_id == m.market_id)
        row = dict(market_id=m.market_id, market_name=m.market_name, country_iso3=m.country_iso3, alloc=m.alloc,
                   parent_market_id=m.parent_market_id)
        for s, metric in [("CW_APAC_H126", "operational"), ("CW_GDCMC26", "operational"), ("CW_EMEA_H225", "operational"),
                          ("CBRE_APAC26", "operational"), ("CBRE_NA_H126", "colo_inventory"), ("CBRE_GL26", "colo_inventory"),
                          ("CSO_IE25", "avg_load"), ("BITKOM25", "operational"), ("EDB_SG24", "operational")]:
            r = sub[(sub.source_id == s) & (sub.metric == metric)]
            row[f"{s}_{metric}_mw"] = r.value_mw.iloc[0] if len(r) else np.nan
        for metric in ("under_construction", "planned"):
            r = sub[(sub.metric == metric) & sub.source_id.str.startswith("CW_")]
            row[f"cw_{metric}_mw"] = r.value_mw.iloc[0] if len(r) else np.nan
        T = ref.value_mw if ref is not None else np.nan
        K = float(it_known[inm & known_cnt].sum())
        E = float(est[inm & has_est].sum())
        row.update(ref_mw=T, ref_source=(f"{ref.source_id}:{ref.metric}（{ref.period}，{ref.capacity_scope}）" if ref is not None else ""),
                   n_facilities=int(inm.sum()), n_operational=int((inm & oper).sum()), n_known=int((inm & known).sum()),
                   n_known_dup=int((inm & dup).sum()),
                   known_sum_mw=round(K, 1),
                   known_it_load_only_mw=round(float(it_known[inm & known_cnt & (d.capacity_basis == "IT 负载")].sum()), 1),
                   known_unspecified_mw=round(float(it_known[inm & known_cnt & (d.capacity_basis == "未区分")].sum()), 1), n_area_est=int((inm & has_est).sum()), area_est_sum_mw=round(E, 1),
                   n_noinfo=int((inm & noinfo).sum()))
        row["known_share_of_ref"] = round(K / T, 3) if T == T and T else np.nan
        row["known_plus_est_share_of_ref"] = round((K + E) / T, 3) if T == T and T else np.nan
        R = T - K if T == T else np.nan
        row["residual_mw"] = round(R, 1) if R == R else np.nan
        row["scale_vs_area_est"] = round(R / E, 2) if (R == R and E > 0 and R > 0) else np.nan
        flag = []
        if T != T:
            flag.append("无参考总量")
        elif R <= 0:
            flag.append("已知值之和 ≥ 市场总量：不分摊（已知值多含园区合计/建成后规划容量/重复收录，或参考值只含托管）")
        if m.alloc == "1" and T == T and R > 0:
            sel = inm & (has_est | noinfo)
            loc_vals = pd.concat([it_known[inm & known_cnt], est[inm & has_est]])
            p25 = float(loc_vals.quantile(0.25)) if len(loc_vals) >= 5 else glob_p25
            w = est.where(has_est, p25)[sel]
            if w.sum() > 0:
                a = R * w / w.sum()
                res.loc[sel, "it_capacity_mkt_mw"] = a.round(2).astype(str)
                how = pd.Series(f"面积估算值占比 × 剩余量", index=w.index).where(has_est[sel], f"无面积：按本市场 P25 {p25:.1f} MW 占位 × 剩余量")
                res.loc[sel, "it_capacity_mkt_method"] = (
                    f"市场分摊：{m.market_name} 参考 {T:,.0f} MW（{ref.source_org} {ref.period}，{ref.capacity_scope}）− 已知 {K:,.0f} MW = 剩余 {R:,.0f} MW；" + how)
                res.loc[sel, "it_capacity_mkt_confidence"] = "低"
            res.loc[inm & known_cnt, "it_capacity_mkt_method"] = "已有来源值（计入市场已知合计，不分摊）"
            res.loc[inm & dup, "it_capacity_mkt_method"] = "已有来源值（与本市场另一条记录容量相同，疑重复收录，未重复计入）"
        if m.alloc == "1":
            res.loc[inm, "market_name"] = m.market_name
            res.loc[inm, "market_it_mw"] = f"{T:.0f}" if T == T else ""
            res.loc[inm, "market_ref_source"] = row["ref_source"]
        row["flag"] = "；".join(flag)
        rows.append(row)

    chk = pd.DataFrame(rows)
    od = os.path.join(out, "market")
    os.makedirs(od, exist_ok=True)
    chk.to_csv(os.path.join(od, "market_capacity_check.csv"), index=False, encoding="utf-8")
    mc.assign(market_name=mc.market_id.map(name)).to_csv(os.path.join(od, "market_capacity_sources.csv"), index=False, encoding="utf-8")

    for fn in ("global_dc_facilities.csv", "global_dc_facilities_with_coords.csv"):
        fp = os.path.join(out, fn)
        x = pd.read_csv(fp, low_memory=False, dtype=str, keep_default_na=False)
        x = x.drop(columns=[c for c in COLS if c in x.columns])
        x = x.merge(pd.concat([d[["dc_id"]], res], axis=1), on="dc_id", how="left")
        x[COLS] = x[COLS].fillna("")
        x.to_csv(fp, index=False, encoding="utf-8")

    a = chk[chk.alloc == "1"]
    alloc_n = int((res.it_capacity_mkt_mw != "").sum())
    rep = {
        "市场数（参与分摊）": int(len(a)), "对照口径市场数": int((chk.alloc == "0").sum()),
        "市场 MW 来源行数": int(len(mc)),
        "落入市场的设施": int((d.market_id != "").sum()), "其中运营中/未知状态": int(((d.market_id != "") & oper).sum()),
        "参考总量合计 MW": round(float(a.ref_mw.sum()), 0),
        "市场内已知值合计 MW": round(float(a.known_sum_mw.sum()), 0),
        "市场内面积估算合计 MW": round(float(a.area_est_sum_mw.sum()), 0),
        "获得分摊值的设施": alloc_n,
        "已知值 ≥ 市场总量的市场": a.loc[a.residual_mw <= 0, "market_name"].tolist(),
        "缩放系数中位数（剩余量/面积估算）": round(float(a.scale_vs_area_est.median()), 2),
        "无信息占位 P25（全球）MW": round(glob_p25, 2),
    }
    cov_mw = mw.notna() | est.notna() | (res.it_capacity_mkt_mw != "")
    rep["容量覆盖（来源值或面积估算或市场分摊）"] = f"{cov_mw.mean():.1%}"
    json.dump(rep, open(os.path.join(od, "market_report.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    pd.set_option("display.width", 250)
    print(a[["market_name", "ref_mw", "n_operational", "n_known", "known_sum_mw", "n_area_est", "area_est_sum_mw", "n_noinfo",
             "known_plus_est_share_of_ref", "scale_vs_area_est", "flag"]].to_string(index=False))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
