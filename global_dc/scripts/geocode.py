"""地址地理编码：给 build.py 输出的 geocode_candidates.csv 补坐标（只用 Python 标准库，可直接在 Windows 上运行）。

用法:
    python geocode.py <geocode_candidates.csv> <输出目录，如 raw/geocode_2026-12-08> [--census-only | --nominatim-only] [--limit N]

- 美国：US Census Geocoder 批量接口（公有领域，每批 1,000 条），按“街道 / 城市 / 州 / 邮编”结构化提交。
- 其他国家，以及 Census 匹配不上的美国记录：Nominatim（openstreetmap.org，ODbL）。
  严格遵守使用政策：单线程、每次请求间隔 >= 1.1 秒、带说明用途的 User-Agent、结果本地缓存不重复请求；
  遇到 429/403 立即停止。
- 可中断、可续跑：已写入 geocode_results.csv 的查询串（含“未匹配”）不会再请求。
- 输出列：key, provider, lat, lon, level(building/street/area/city/空=未匹配), matched, query_used, at
"""
import csv, io, json, os, re, sys, time, urllib.parse, urllib.request, uuid
from datetime import datetime, timezone

UA = "dc-resilience-research-geocoder/0.1 (one-off academic batch; python-urllib)"
CENSUS = "https://geocoding.geo.census.gov/geocoder/locations/addressbatch"
NOMI = "https://nominatim.openstreetmap.org/search"
FIELDS = ["key", "provider", "lat", "lon", "level", "matched", "query_used", "at"]
US_STATES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA", "colorado": "CO",
    "connecticut": "CT", "delaware": "DE", "district of columbia": "DC", "florida": "FL", "georgia": "GA", "hawaii": "HI",
    "idaho": "ID", "illinois": "IL", "indiana": "IN", "iowa": "IA", "kansas": "KS", "kentucky": "KY", "louisiana": "LA",
    "maine": "ME", "maryland": "MD", "massachusetts": "MA", "michigan": "MI", "minnesota": "MN", "mississippi": "MS",
    "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV", "new hampshire": "NH", "new jersey": "NJ",
    "new mexico": "NM", "new york": "NY", "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK",
    "oregon": "OR", "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC", "south dakota": "SD",
    "tennessee": "TN", "texas": "TX", "utah": "UT", "vermont": "VT", "virginia": "VA", "washington": "WA",
    "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY", "puerto rico": "PR",
}
ABBR = set(US_STATES.values())


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def us_parts(row):
    """把美国地址拆成 street / city / state / zip。"""
    addr = row["address"] or ""
    segs = [s.strip() for s in addr.split(",") if s.strip()]
    street = next((s for s in segs if re.match(r"^\d+[A-Za-z]?(-\d+)?\s+\S", s)), "")
    if not street:
        m = re.match(r"^(\d+[A-Za-z]?\s+[^,]+?)\s+\d{5}\b", addr)  # 如 "19 Main St 20147 Ashburn"
        street = m.group(1) if m else ""
    zm = re.search(r"\b(\d{5})(?:-\d{4})?\b", (row["postcode"] or "") + " " + addr.replace(street, ""))
    zipc = zm.group(1) if zm else ""
    st = (row["admin1"] or "").strip()
    st = US_STATES.get(st.lower(), st.upper() if st.upper() in ABBR else "")
    if not st:
        for s in segs:
            m = re.search(r"\b([A-Z]{2})\b(?:\s+\d{5})?", s)
            if m and m.group(1) in ABBR:
                st = m.group(1)
            elif s.lower() in US_STATES:
                st = US_STATES[s.lower()]
    city = (row["city"] or "").strip()
    if not city and street in segs and segs.index(street) + 1 < len(segs):
        city = re.sub(r"\b[A-Z]{2}\b|\d{5}(-\d{4})?", "", segs[segs.index(street) + 1]).strip()
    street = re.split(r"\s\d{5}(?:-\d{4})?\b", street)[0].strip()
    if zipc:
        city = ""  # 有邮编时不传城市（ATLAS 的城市栏常混入都市圈名，反而导致匹配失败）
    return street, city, st, zipc


def load_done(path):
    done = set()
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                done.add((r["key"], r["provider"]))
    return done


def census(rows, out_w, out_f, done):
    todo = []
    for r in rows:
        if r["country_iso3"] != "USA" or (r["key"], "Census") in done:
            continue
        street, city, st, zipc = us_parts(r)
        if street and (zipc or (city and st)):
            todo.append((r, street, city, st, zipc))
    print(f"[Census] 待编码 {len(todo)} 条", flush=True)
    for b in range(0, len(todo), 1000):
        chunk = todo[b:b + 1000]
        buf = io.StringIO()
        cw = csv.writer(buf)
        for n, (r, street, city, st, zipc) in enumerate(chunk):
            cw.writerow([n, street, city, st, zipc])
        bnd = uuid.uuid4().hex
        body = (f"--{bnd}\r\nContent-Disposition: form-data; name=\"benchmark\"\r\n\r\nPublic_AR_Current\r\n"
                f"--{bnd}\r\nContent-Disposition: form-data; name=\"addressFile\"; filename=\"a.csv\"\r\n"
                f"Content-Type: text/csv\r\n\r\n{buf.getvalue()}\r\n--{bnd}--\r\n").encode("utf-8")
        req = urllib.request.Request(CENSUS, data=body, headers={"Content-Type": f"multipart/form-data; boundary={bnd}", "User-Agent": UA})
        for attempt in range(3):
            try:
                txt = urllib.request.urlopen(req, timeout=600).read().decode("utf-8", "replace")
                break
            except Exception as e:
                print(f"[Census] 批次 {b} 失败 {e}，30 秒后重试", flush=True)
                time.sleep(30)
        else:
            continue
        got = {}
        for rec in csv.reader(io.StringIO(txt)):
            if not rec or not rec[0].isdigit():
                continue
            got[int(rec[0])] = rec
        for n, (r, street, city, st, zipc) in enumerate(chunk):
            rec = got.get(n, [])
            lat = lon = level = matched = ""
            if len(rec) >= 6 and rec[2] == "Match" and "," in rec[5]:
                lon, lat = rec[5].split(",")[:2]
                level = "building" if rec[3] == "Exact" else "street"
                matched = rec[4]
            out_w.writerow(dict(key=r["key"], provider="Census", lat=lat, lon=lon, level=level, matched=matched,
                                query_used=f"{street} | {city} | {st} | {zipc}", at=now()))
            done.add((r["key"], "Census"))
        out_f.flush()
        print(f"[Census] {min(b + 1000, len(todo))}/{len(todo)}", flush=True)


def rank_level(pr, typ):
    if pr >= 30 or typ in ("house", "building"):
        return "building"
    if pr >= 26:
        return "street"
    if pr >= 19:
        return "area"
    return "city"


_last = [0.0]


def nomi_get(q, iso2):
    wait = 1.1 - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    params = {"q": q, "format": "jsonv2", "limit": 1}
    if iso2:
        params["countrycodes"] = iso2.lower()
    req = urllib.request.Request(NOMI + "?" + urllib.parse.urlencode(params), headers={"User-Agent": UA, "Accept-Language": "en"})
    for attempt in range(3):
        try:
            _last[0] = time.time()
            res = json.loads(urllib.request.urlopen(req, timeout=60).read().decode("utf-8"))
            return res[0] if res else None
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                print(f"[Nominatim] 收到 HTTP {e.code}，按使用政策停止。已完成的结果已保存，稍后可续跑。", flush=True)
                sys.exit(2)
            print(f"[Nominatim] HTTP {e.code}，10 秒后重试", flush=True)
        except Exception as e:
            print(f"[Nominatim] {e}，10 秒后重试", flush=True)
        time.sleep(10)
        _last[0] = time.time()
    return None


def nominatim(rows, out_w, out_f, done, census_hit, limit):
    todo = [r for r in rows if (r["key"], "Nominatim") not in done and r["key"] not in census_hit]
    if limit:
        todo = todo[:limit]
    print(f"[Nominatim] 待编码 {len(todo)} 条，按 1.1 秒/次约需 {len(todo) * 1.3 / 60:.0f} 分钟", flush=True)
    city_cache = {}
    t0 = time.time()
    for n, r in enumerate(todo):
        q = r["query"]
        hit, used = nomi_get(q, r["country_iso2"]), q
        segs = [s.strip() for s in q.split(",") if s.strip()]
        # 退一步：去掉开头的楼名（不含数字的第一段）
        if not hit and len(segs) > 2 and not re.search(r"\d", segs[0]):
            used = ", ".join(segs[1:])
            hit = nomi_get(used, r["country_iso2"])
        # 再退一步：只用城市 + 国家（同一城市只查一次）
        if not hit and r["city"]:
            ck = (r["country_iso2"], r["city"].lower())
            if ck not in city_cache:
                city_cache[ck] = nomi_get(r["city"], r["country_iso2"])
            hit, used = city_cache[ck], r["city"] + " (城市)"
        lat = lon = level = matched = ""
        if hit:
            lat, lon, matched = hit["lat"], hit["lon"], hit.get("display_name", "")
            level = rank_level(int(hit.get("place_rank", 0)), hit.get("type", ""))
            if used.endswith("(城市)"):
                level = "city"
        out_w.writerow(dict(key=r["key"], provider="Nominatim", lat=lat, lon=lon, level=level, matched=matched, query_used=used, at=now()))
        done.add((r["key"], "Nominatim"))
        if n % 20 == 0:
            out_f.flush()
        if n % 100 == 0:
            el = time.time() - t0
            print(f"[Nominatim] {n}/{len(todo)}，已用 {el / 60:.0f} 分钟，预计还需 {el / max(n, 1) * (len(todo) - n) / 60:.0f} 分钟", flush=True)
    out_f.flush()


def main():
    cand, outdir = sys.argv[1], sys.argv[2]
    lim = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 0
    os.makedirs(outdir, exist_ok=True)
    path = os.path.join(outdir, "geocode_results.csv")
    with open(cand, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    # 记录多的查询串优先
    rows.sort(key=lambda r: -int(r.get("dc_count") or 1))
    done = load_done(path)
    new = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as out_f:
        out_w = csv.DictWriter(out_f, FIELDS)
        if new:
            out_w.writeheader()
        if "--nominatim-only" not in sys.argv:
            census(rows, out_w, out_f, done)
        census_hit = set()
        with open(path, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if r["provider"] == "Census" and r["level"]:
                    census_hit.add(r["key"])
        if "--census-only" not in sys.argv:
            nominatim(rows, out_w, out_f, done, census_hit, lim)
    print("完成：", path, flush=True)


if __name__ == "__main__":
    main()
