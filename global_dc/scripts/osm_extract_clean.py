"""清洗 OSM 2026-09 数据中心导出（世界数据中心数据集2.zip 的 data_centers.csv）。

用法: python -I osm_extract_clean.py <raw_dir>
输入 <raw_dir>/osm_extract_2026-09/data_centers.csv 和旧 OSM 快照 <raw_dir>/osm_*.json，
输出 <raw_dir>/osm_extract_2026-09/data_centers_clean.csv（加 is_new_id、keep、keep_reason 列）。

规则（只作用于旧 OSM 快照里没有的新编号；旧编号一律保留，只用来补字段）：
1. 名称/运营商命中非数据中心关键词（Akshaya/公共服务中心、培训、打印、商店、机柜等）→ 去掉
2. 无名称也无运营商的点（node）→ 去掉（没有任何可核对信息）；有轮廓的 way 保留
名称含“数据中心/Rechenzentrum/机房”等强关键词的优先保留（先于规则 1）。
3. 其余保留：名称/运营商含数据中心关键词、知名运营商、OSM facility_kind 非 unclassified、
   或其他（小机房/边缘节点按用户 2026-12-08 决定先保留），keep_reason 说明依据。
"""
import csv, glob, json, os, re, sys

RAW = sys.argv[1]
D = os.path.join(RAW, "osm_extract_2026-09")

old = set()
for f in glob.glob(os.path.join(RAW, "osm_*.json")):
    for e in json.load(open(f, encoding="utf-8"))["elements"]:
        old.add(f"{e['type']}/{e['id']}")

JUNK = re.compile(
    r"akshaya|seva kendra|common d?service|service cent(re|er)|computer (class|education|cafe|lab|works|centre|center)"
    r"|training|education|classes|massage|spa\b|typing|translation|foto ?copy|photo ?copy|stamp|insurence|insurance"
    r"|welfare|press\b|store\b|shop\b|cabinet|gps|data recovery|writing center|lab komputer|\blab\b|\blab \d|laborat"
    r"|school|college|cable\b|televisi[oó]n por cable|archivo judicial|archivio di stato|accounting|studio "
    r"|服务中心|驾驶人|交通事故|售后|学校|中学|后勤|调度中心|مدرسه|تربية|الدروس|اللجان|تعویض|فرمانداری|ارامكس"
    r"|traffic management|war gaming|telecentre|community information|statistics coordination|resident|chambers"
    r"|panouri solare|bt games|nova shop|orange store|kampus|micro-credentials|university town", re.I)

DC = re.compile(
    r"data ?cent|datacent|data ?centre|rechenzentrum|centro de datos|centre de donn|centro elab|datov[eé] centrum"
    r"|podatkovni centar|ЦОД|дата|数据中心|資料中心|機房|机房|\bidc\b|\bdc\d*\b|hosting|colo|server|cloud|supercomput"
    r"|スーパーコンピュータ|計算|计算|超算|智算|salle technique|\bix\b|-ix|exchange|\bmsc\b|centrale|nodo|\bpop\b"
    r"|vault|bunker|campus|mining|bitdeer|hive|rechen|informasiya|information technology|信息中心|网络中心|national data", re.I)

STRONG = re.compile(r"data ?cent|datacent|data ?centre|rechenzentrum|centro de datos|centre de donn|ЦОД|数据中心|資料中心|機房|机房", re.I)

KNOWN_OPS = re.compile(
    r"microsoft|amazon|aws|google|meta\b|apple|oracle|ntt|kddi|docomo|ドコモ|softbank|rakuten|iij|富士通|日立|アット東京"
    r"|telstra|cogent|colt|orange|bouygues|kpn|cellnex|digi\b|yettel|magyar telekom|hrvatski telekom|deutsche telekom|tim\b"
    r"|meo\b|o2|starhub|中華電信|中国电信|中国移动|中国银行|百度|equinix|digital realty|yotta|bahnhof|scsk|stnet|tokai"
    r"|エネコム|電算|ほくでん|東日本電信電話|teton|prairie sky|hydro-qu|edf|rte\b|thales|france t|tf1|canal|euronews"
    r"|eurosport|tdf|tv5|cineca|kolo|datavita|asanti|inwi|cool ideas|nasertic|3data|tucha|airnet|fibrandes|refsa|arsat|empatel", re.I)

rows = list(csv.DictReader(open(os.path.join(D, "data_centers.csv"), encoding="utf-8")))
stat = {}
for r in rows:
    key = f"{r['osm_type']}/{r['osm_id']}"
    r["is_new_id"] = "0" if key in old else "1"
    txt = " ".join(filter(None, [r["name"], r["name_en"], r["operator"], r["owner"], r["brand"]]))
    if r["is_new_id"] == "0":
        keep, why = 1, "旧快照已有，只补字段"
    elif STRONG.search(txt):
        keep, why = 1, "名称含数据中心关键词"
    elif JUNK.search(txt):
        keep, why = 0, "非数据中心关键词"
    elif not txt.strip() and r["osm_type"] == "node":
        keep, why = 0, "无名称无运营商的点"
    elif DC.search(txt):
        keep, why = 1, "名称含数据中心关键词"
    elif KNOWN_OPS.search(txt):
        keep, why = 1, "知名云/电信/数据中心运营商"
    elif r["facility_kind"] != "unclassified":
        keep, why = 1, f"OSM facility_kind={r['facility_kind']}"
    elif r["osm_type"] != "node":
        keep, why = 1, "有建筑轮廓"
    else:
        keep, why = 1, "其他（小机房/边缘节点，先保留）"
    r["keep"], r["keep_reason"] = str(keep), why
    stat[why] = stat.get(why, 0) + 1

with open(os.path.join(D, "data_centers_clean.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)
print(json.dumps(stat, ensure_ascii=False, indent=1))
