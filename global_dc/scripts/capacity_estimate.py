"""按面积估算 IT 容量 MW（2026-12-09）。

用法：python -I scripts/capacity_estimate.py <out_dir>
  在 build.py 和 building_footprints.py apply 之后运行。只给“没有任何来源容量值”（it_capacity_mw 为空）的设施填
  it_capacity_est_* 列，不改 it_capacity_mw（来源值）。

方法：
  1. 校准样本 = 主表中口径为“IT 负载”、范围为单栋（非园区合计）、且有面积的设施。
  2. 按面积类型分别求 IT 功率密度（MW / 千 m²）的中位数和四分位数：
       建筑占地（OSM 轮廓或 Overture 轮廓估算，置信度高/中）再按设施类型（普通/云/AI）分组；
       白空间（机房面积）、设施面积（ORNAQ）、总建筑面积 各一组。
     样本少于 MIN_N 的组退回上一级（占地 → 全部占地样本）。
  3. 估算值 = 面积 × 中位密度；区间 = 面积 × 四分位密度（P25–P75）。
  4. 留一法检验：样本内估算值 / 实际值 的中位绝对倍数误差写入校准表。
  面积超过 MAX_AREA（多为园区或用地边界）的不估算，也不进校准样本。
  面积优先级：申报/OSM 面积（building_area_m2） > Overture 轮廓估算（building_area_est_m2，仅置信度高/中）。
  置信度一律“低”。网络节点、托管转售商记录得到的是所在整栋建筑的估算容量，不是其租用部分。

输出：
  global_dc_facilities*.csv 新增列 it_capacity_est_mw / _low_mw / _high_mw / _basis / _method / _confidence
  capacity_estimate_calibration.csv（各组密度、样本数、留一误差）
  capacity_coverage.json（容量覆盖统计：来源值按口径、置信度；加上估算后的覆盖）
"""
import json, os, sys

import numpy as np
import pandas as pd

MIN_N = 15
MIN_AREA = 300  # m²，太小的面积多为机房间，不估算
MAX_AREA = {"建筑占地": 250_000, "白空间": 100_000, "设施面积": 500_000, "总建筑面积": 500_000}  # 超过多为园区/用地边界，不估算
EST_COLS = ["it_capacity_est_mw", "it_capacity_est_low_mw", "it_capacity_est_high_mw", "it_capacity_est_basis",
            "it_capacity_est_method", "it_capacity_est_confidence"]
FOOT = "建筑占地"


def area_of(d):
    """返回 (面积, 面积组, 面积说明)。"""
    a = pd.to_numeric(d.building_area_m2, errors="coerce")
    t = d.building_area_type.fillna("")
    e = pd.to_numeric(d.building_area_est_m2, errors="coerce")
    ec = d.building_area_est_confidence.fillna("")
    grp = pd.Series("", index=d.index)
    grp[a.notna() & t.str.startswith("建筑占地")] = FOOT
    grp[a.notna() & t.str.startswith("白空间")] = "白空间"
    grp[a.notna() & (t == "设施面积（ORNAQ）")] = "设施面积"
    grp[a.notna() & (t == "总建筑面积")] = "总建筑面积"
    area = a.where(grp != "")
    use_e = area.isna() & e.notna() & ec.isin(["高", "中"])
    area[use_e] = e[use_e]
    grp[use_e] = FOOT
    desc = pd.Series("", index=d.index)
    desc[grp != ""] = t[grp != ""]
    desc[use_e] = "建筑占地（Overture 轮廓估算，置信度" + ec[use_e] + "）"
    return area, grp, desc


def main(out):
    p = os.path.join(out, "global_dc_facilities.csv")
    d = pd.read_csv(p, low_memory=False, dtype=str, keep_default_na=False)
    mw = pd.to_numeric(d.it_capacity_mw, errors="coerce")
    area, grp, desc = area_of(d)
    ftype = d.facility_type.replace({"": "普通数据中心"})
    key = np.where(grp == FOOT, FOOT + "|" + ftype, grp)

    samp = (d.capacity_basis == "IT 负载") & ~d.capacity_scope.str.startswith("园区") & (mw > 0) & (area >= MIN_AREA) & (grp != "") & \
        (area <= grp.map(MAX_AREA).fillna(0))
    dens = (mw / (area / 1000))[samp]
    cal = []
    table = {}
    for k in sorted(set(key[samp]) | {FOOT}):
        s = dens[key[samp] == k] if k != FOOT else dens[grp[samp] == FOOT]
        if len(s) == 0:
            continue
        q = s.quantile([0.25, 0.5, 0.75]).values
        # 留一法：用同组其余样本的中位密度估算，误差 = |log(估算/实际)|
        v = s.values
        loo = [abs(np.log(np.median(np.delete(v, i)) / v[i])) for i in range(len(v))] if len(v) > 2 else [np.nan]
        table[k] = (q, len(s))
        cal.append(dict(group=k, n=len(s), density_p25=round(q[0], 3), density_median=round(q[1], 3), density_p75=round(q[2], 3),
                        loo_median_fold_error=round(float(np.exp(np.nanmedian(loo))), 2)))
    cal = pd.DataFrame(cal)
    cal.to_csv(os.path.join(out, "capacity_estimate_calibration.csv"), index=False, encoding="utf-8")
    print(cal.to_string(index=False))

    def pick(k, g):
        if k in table and table[k][1] >= MIN_N:
            return k
        if g == FOOT:
            return FOOT
        return k if k in table else None

    est = pd.DataFrame("", index=d.index, columns=EST_COLS)
    need = mw.isna() & area.notna() & (area >= MIN_AREA) & (grp != "") & (area <= grp.map(MAX_AREA).fillna(0))
    for i in d.index[need]:
        k = pick(key[i], grp[i])
        if k is None:
            continue
        q, n = table[k]
        a = area[i]
        est.loc[i, EST_COLS] = [f"{a * q[1] / 1000:.2f}", f"{a * q[0] / 1000:.2f}", f"{a * q[2] / 1000:.2f}", "估算 IT 负载",
                                f"面积法：{desc[i]} {a:,.0f} m² × 中位 IT 功率密度 {q[1]:.2f} MW/千m²（{k}，n={n}；区间取 P25–P75）",
                                "低"]
    for fn in ("global_dc_facilities.csv", "global_dc_facilities_with_coords.csv"):
        fp = os.path.join(out, fn)
        x = pd.read_csv(fp, low_memory=False, dtype=str, keep_default_na=False)
        x = x.drop(columns=[c for c in EST_COLS if c in x.columns])
        x = x.merge(pd.concat([d[["dc_id"]], est], axis=1), on="dc_id", how="left")
        x[EST_COLS] = x[EST_COLS].fillna("")
        x.to_csv(fp, index=False, encoding="utf-8")

    N = len(d)
    has = mw.notna()
    cov = {
        "记录总数": N,
        "来源容量值（任意口径）": int(has.sum()),
        "来源容量值按口径": d.capacity_basis[has].value_counts().to_dict(),
        "来源容量值按置信度": d.capacity_confidence[has].value_counts().to_dict(),
        "面积法估算（仅无来源值者）": int((est.it_capacity_est_mw != "").sum()),
        "来源值 + 估算 合计": int((has | (est.it_capacity_est_mw != "")).sum()),
        "比例": {"来源值": f"{has.mean():.1%}", "IT 负载": f"{(d.capacity_basis == 'IT 负载').mean():.1%}",
               "含估算": f"{(has | (est.it_capacity_est_mw != '')).mean():.1%}"},
        "估算用面积类型": desc[est.it_capacity_est_mw != ""].str.replace(r"（Overture.*", "（Overture 轮廓估算）", regex=True).value_counts().to_dict(),
    }
    # 按容量加权的视角：有值设施的容量合计（园区合计记录按 capacity_source 去重）
    json.dump(cov, open(os.path.join(out, "capacity_coverage.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps(cov, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
