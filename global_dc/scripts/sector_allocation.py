"""第二层（统计推算）：按 国家 × 行业 把每个设施的容量分配给各行业，供投入产出分析使用（2026-12-09）。

用法: python -I sector_allocation.py <global_dc 目录>
输入: output/global_dc_facilities.csv、output/service/facility_sector_exposure.csv、output/service/facility_service_summary.csv
      raw/service_2026-12-09/oecd/DSD_ICT_B_DF_BUSINESSES.csv（OECD 企业 ICT 使用：分行业购买云服务企业占比，含欧盟各国）
      raw/service_2026-12-09/ilo/EMP_TEMP_SEX_ECO_NB_A.csv.gz（ILOSTAT 分行业就业人数，行业规模权重）
输出: output/service/sector_allocation/
      country_sector_weights.csv   国家 × ISIC 门类：就业、云使用率（及来源/是否插补）、权重份额
      facility_capacity_est.csv    每设施容量（MW）：实测值或按面积/类型估算，标明依据
      facility_sector_allocation.csv  设施 × 行业：统计份额、实测份额、融合份额、分到的 MW，标明方法与置信度
      allocation_report.json
方法:
  统计份额 s_stat(f, k) = E[c,k]·u[c,k] / Σ_k E[c,k]·u[c,k]，c=设施所在国，E=就业人数，u=企业云服务使用率。
  u 缺失时依次用：本国全行业值×OECD 汇总的行业倍数 → 本国全行业值 → OECD 汇总同行业 → OECD 汇总全行业，并在 cloud_use_source 注明。
  实测份额 s_obs(f, k)：facility_sector_exposure 中非电信/IT 行业企业的加权边（第一层结果）；电信/IT（J）只代表网络互联，
  不作为需求方，故实测份额中 J 门类单独保留但不放大。
  融合份额 s = α·s_obs + (1-α)·s_stat，α = min(0.5, n/(n+20))，n=该设施非电信/IT 企业数（实测越多越信实测，最多一半）。
  分到的 MW = 设施容量 × s。全部为“推算”，不是实际合同。
"""
import csv, gzip, io, json, math, os, re, sys, statistics as st
from collections import Counter, defaultdict

ROOT = sys.argv[1]
RAW = os.path.join(ROOT, "raw", "service_2026-12-09")
OUT = os.path.join(ROOT, "output", "service", "sector_allocation")
os.makedirs(OUT, exist_ok=True)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pycountry

def rd(p): return list(csv.DictReader(open(p, encoding="utf-8-sig")))
def wr(name, rows, cols):
    with open(os.path.join(OUT, name), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore"); w.writeheader(); w.writerows(rows)
    print("wrote", name, len(rows))
def a3(a2):
    if a2 == "EL": a2 = "GR"
    if a2 == "UK": a2 = "GB"
    try: return pycountry.countries.get(alpha_2=a2).alpha_3
    except Exception: return ""

SECTIONS = {"A": "农林牧渔", "B": "采矿", "C": "制造业", "D": "电力燃气", "E": "供水与废物处理", "F": "建筑", "G": "批发零售",
            "H": "运输仓储", "I": "住宿餐饮", "J": "信息通信", "K": "金融保险", "L": "房地产", "M": "专业科技服务", "N": "行政支持服务",
            "O": "公共管理", "P": "教育", "Q": "卫生社会工作", "R": "文体娱乐", "S": "其他服务"}
EU = {"AUT", "BEL", "BGR", "HRV", "CYP", "CZE", "DNK", "EST", "FIN", "FRA", "DEU", "GRC", "HUN", "IRL", "ITA", "LVA", "LTU", "LUX", "MLT",
      "NLD", "POL", "PRT", "ROU", "SVK", "SVN", "ESP", "SWE"}

# ------------------------------------------------------------------ 1 就业 E[c,k]（ILOSTAT，ISIC Rev.4 门类，最近年份）
EMP = defaultdict(dict); emp_year = {}
ilo_p = os.path.join(RAW, "ilo", "EMP_TEMP_SEX_ECO_NB_A.csv.gz")
best = {}
for r in csv.DictReader(io.TextIOWrapper(gzip.open(ilo_p), encoding="utf-8-sig")):
    if r.get("sex") not in ("SEX_T", None) : continue
    m = re.match(r"ECO_ISIC4_([A-U])$", r.get("classif1", ""))
    if not m: continue
    c, k, t = r["ref_area"], m.group(1), int(r["time"][:4])
    try: v = float(r["obs_value"])
    except Exception: continue
    if (c, k) not in best or t > best[(c, k)][0]: best[(c, k)] = (t, v)
for (c, k), (t, v) in best.items():
    if k in SECTIONS: EMP[c][k] = v; emp_year[c] = max(emp_year.get(c, 0), t)
print("ILO countries", len(EMP))

# ------------------------------------------------------------------ 2 云使用率 u[c,k]（OECD ICT Access and Usage by Businesses）
# 指标 G3_B「购买云计算服务的企业占比」，≥10 人企业，取最近年份。调查覆盖 C、F、G46/G47、H、I、J、K、L、M、N 与全行业 _T，
# 含欧盟各国、EU27 与 OECD 汇总（欧盟数据即 Eurostat 企业 ICT 调查，Eurostat 直连下载失败故不另取）。
U = defaultdict(dict); U_src = {}; T = {}; T_src = {}
raw_u = defaultdict(list)
op = os.path.join(RAW, "oecd", "DSD_ICT_B_DF_BUSINESSES.csv")
ofh = open(op, encoding="utf-8-sig") if os.path.exists(op) else io.TextIOWrapper(gzip.open(op + ".gz"), encoding="utf-8-sig")
for r in csv.DictReader(ofh):
    if r["MEASURE"] != "G3_B" or r["SIZE_CLASS"] != "S_GE10" or r["UNIT_MEASURE"] != "PT_ENT": continue
    try: v = float(r["OBS_VALUE"]) / 100
    except Exception: continue
    act = r["ACTIVITY"]; k = "_T" if act == "_T" else act[0]
    raw_u[(r["REF_AREA"], k)].append((r["TIME_PERIOD"], act, v))
oecd_rows = 0
for (c, k), L in raw_u.items():
    y = max(t for t, _, _ in L); vs = [v for t, _, v in L if t == y]; acts = sorted({a for t, a, _ in L if t == y})
    val = sum(vs) / len(vs); src = f"OECD ICT_B G3_B {'/'.join(acts)} {y}"
    if k == "_T": T[c] = val; T_src[c] = src
    else: U[c][k] = val; U_src[(c, k)] = src
    oecd_rows += 1
AGG_U = U.pop("OECD", {}); AGG_T = T.pop("OECD", None); U.pop("EU27", None); T.pop("EU27", None)
print("OECD cells", oecd_rows, "countries", len(set(U) | set(T)))
def u_of(c, k):
    if k in U.get(c, {}): return U[c][k], U_src[(c, k)], "调查值"
    if c in T and k in AGG_U and AGG_T:
        return T[c] * AGG_U[k] / AGG_T, f"本国全行业 {T[c]:.0%} × OECD 汇总中 {k} 门类相对全行业的倍数", "插补：本国总值×OECD 行业倍数"
    if c in T: return T[c], T_src[c] + "（该门类未调查，用本国全行业）", "插补：本国全行业"
    if k in AGG_U: return AGG_U[k], f"OECD 汇总 {k} 门类（本国无调查）", "插补：OECD 汇总同行业"
    return AGG_T or 0.45, "OECD 汇总全行业（本国无调查、该门类未调查）", "插补：OECD 汇总全行业"
eu_rows = 0

# ------------------------------------------------------------------ 3 国家 × 行业权重
fac = rd(os.path.join(ROOT, "output", "global_dc_facilities.csv"))
countries = sorted({r["country_iso3"] for r in fac if r["country_iso3"]})
W = {}; cw_rows = []
emp_region = defaultdict(lambda: defaultdict(float))
for c in EMP:
    for k, v in EMP[c].items(): emp_region["ALL"][k] += v
for c in countries:
    e = EMP.get(c); esrc = f"ILOSTAT EMP_TEMP_SEX_ECO_NB_A {emp_year.get(c,'')}"
    if not e or len(e) < 10: e = emp_region["ALL"]; esrc = "缺本国数据：用全部国家合计的行业结构"
    raw = {}
    for k in SECTIONS:
        u, us, ut = u_of(c, k); raw[k] = (e.get(k, 0) * u, e.get(k, 0), u, us, ut)
    tot = sum(v[0] for v in raw.values()) or 1
    W[c] = {k: v[0] / tot for k, v in raw.items()}
    for k, (x, ek, u, us, ut) in raw.items():
        cw_rows.append(dict(country_iso3=c, isic_section=k, section_label=SECTIONS[k], employment=round(ek), employment_source=esrc,
                            cloud_use_rate=round(u, 4), cloud_use_source=us, cloud_use_basis=ut, weight_share=round(W[c][k], 5)))
wr("country_sector_weights.csv", cw_rows, list(cw_rows[0].keys()))

# ------------------------------------------------------------------ 4 设施容量
# 优先级：主表 it_capacity_mw → 主表 it_capacity_est_mw（capacity_estimate.py 的估算，若有）→ 本脚本按建筑面积估算 → 同类中位数。
# 只有“运营中/状态未知”的设施参与分配（规划/在建不分配）。功率密度只用运营中、面积 300–300,000 m² 的样本；
# 无容量无面积的设施用“有面积无容量”设施估算值的中位数（未披露容量的设施普遍偏小，不用已披露设施的中位数）。
def fnum(x):
    try: return float(x)
    except Exception: return None
OPER = lambda r: r["status"] in ("运营中", "未知", "")
dens = defaultdict(list); mw_op = defaultdict(list)
for r in fac:
    mw = fnum(r["it_capacity_mw"]); a = fnum(r["building_area_m2"]) or fnum(r["building_area_est_m2"])
    if not OPER(r): continue
    if mw and mw > 0: mw_op[r["facility_type"]].append(mw)
    if mw and a and 300 <= a <= 300000: dens[r["facility_type"]].append(mw / a)
DENS = {k: st.median(v) for k, v in dens.items()}
CAPMAX = {k: st.quantiles(v, n=100)[98] for k, v in mw_op.items() if len(v) > 50}
area_est = defaultdict(list)
for r in fac:
    a = fnum(r["building_area_m2"]) or fnum(r["building_area_est_m2"])
    if OPER(r) and not fnum(r["it_capacity_mw"]) and a and 300 <= a <= 300000 and r["facility_type"] in DENS:
        area_est[(r["country_iso3"], r["facility_type"])].append(a * DENS[r["facility_type"]]); area_est[("", r["facility_type"])].append(a * DENS[r["facility_type"]])
cap_rows = []; CAP = {}
for r in fac:
    mw = fnum(r["it_capacity_mw"]); a = fnum(r["building_area_m2"]) or fnum(r["building_area_est_m2"]); t = r["facility_type"]
    est = fnum(r.get("it_capacity_est_mw"))
    if mw and mw > 0: v, how, cf = mw, f"主表容量（{r['capacity_type'] or '未区分'}）", "中"
    elif est and est > 0: v, how, cf = est, "主表 it_capacity_est_mw（capacity_estimate.py）：" + (r.get("it_capacity_est_method") or "")[:80], r.get("it_capacity_est_confidence") or "低"
    elif a and 300 <= a and t in DENS:
        v, how, cf = a * DENS[t], f"建筑面积 {a:.0f} m² × {t}中位功率密度 {DENS[t]*1000:.2f} kW/m²", "低"
        if a > 300000: how += "（面积超 30 万 m²，可能是园区地块）"; cf = "很低"
    elif len(area_est.get((r["country_iso3"], t), [])) >= 10:
        L = area_est[(r["country_iso3"], t)]; v, how, cf = st.median(L), f"同国同类型、按面积估算设施的容量中位数（{len(L)} 个）", "很低"
    else:
        L = area_est[("", t)]; v, how, cf = st.median(L), f"全球同类型、按面积估算设施的容量中位数（{len(L)} 个）", "很低"
    if t in CAPMAX and v > CAPMAX[t] and cf != "中": how += f"；截到运营设施 99 分位 {CAPMAX[t]:.0f} MW"; v = CAPMAX[t]
    inc = OPER(r)
    CAP[r["dc_id"]] = v if inc else 0.0
    cap_rows.append(dict(dc_id=r["dc_id"], country_iso3=r["country_iso3"], facility_type=t, status=r["status"], capacity_mw=round(v, 3),
                         capacity_basis=how, capacity_confidence=cf, in_allocation=int(inc)))
wr("facility_capacity_est.csv", cap_rows, list(cap_rows[0].keys()))

# ------------------------------------------------------------------ 5 实测份额（第一层）
ICIO2SEC = lambda s: s[0] if s and s[0] in SECTIONS else ""
obs = defaultdict(lambda: defaultdict(float)); nobs = {}
for r in rd(os.path.join(ROOT, "output", "service", "facility_sector_exposure.csv")):
    k = ICIO2SEC(r["icio_sector"])
    if k and k != "J": obs[r["dc_id"]][k] += float(r["weighted"] or 0)
for r in rd(os.path.join(ROOT, "output", "service", "facility_service_summary.csv")):
    nobs[r["dc_id"]] = int(r["n_non_telecom_it_companies"] or 0)

# ------------------------------------------------------------------ 6 分配
rows = []; tot_mw = defaultdict(float); n_blend = 0
for r in fac:
    c = r["country_iso3"]; dc = r["dc_id"]
    if c not in W or not CAP[dc]: continue
    so = obs.get(dc, {}); n = nobs.get(dc, 0); so_t = sum(so.values())
    alpha = min(0.5, n / (n + 20)) if so_t > 0 else 0.0
    if alpha: n_blend += 1
    for k in SECTIONS:
        s_stat = W[c][k]; s_obs = so.get(k, 0) / so_t if so_t else 0.0
        s = alpha * s_obs + (1 - alpha) * s_stat
        if s < 1e-6: continue
        mw = CAP[dc] * s; tot_mw[(c, k)] += mw
        rows.append(dict(dc_id=dc, country_iso3=c, isic_section=k, section_label=SECTIONS[k], share_statistical=round(s_stat, 5),
                         share_observed=round(s_obs, 5), alpha_observed=round(alpha, 3), share_final=round(s, 5), capacity_mw=round(CAP[dc], 3),
                         allocated_mw=round(mw, 4), method="统计推算" if not alpha else "统计推算+实测融合", evidence_layer="推算",
                         basis=f"ILO 就业 × 企业云使用率（{c}）" + (f"；融合 {n} 家非电信/IT 企业的实测/半实测/推算边，α={alpha:.2f}" if alpha else ""),
                         confidence="低"))
wr("facility_sector_allocation.csv", rows, list(rows[0].keys()))
rep = {"设施数": len({r["dc_id"] for r in rows}), "国家数": len(W), "融合了实测份额的设施": n_blend,
       "ILO 就业国家数": len(EMP), "有云使用率调查值的国家数": len(set(U) | set(T)), "OECD 单元格": oecd_rows,
       "功率密度中位数 kW/m²": {k: round(v * 1000, 2) for k, v in DENS.items()},
       "容量依据": dict(Counter(x["capacity_confidence"] for x in cap_rows if x["in_allocation"])),
       "参与分配设施（运营中/状态未知）": sum(x["in_allocation"] for x in cap_rows),
       "分配总容量 MW（含总电力口径，偏大）": round(sum(CAP.values())),
       "全球分配 MW（按门类）": {k: round(sum(v for (c, kk), v in tot_mw.items() if kk == k)) for k in SECTIONS}}
json.dump(rep, open(os.path.join(OUT, "allocation_report.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(rep, ensure_ascii=False, indent=1))
