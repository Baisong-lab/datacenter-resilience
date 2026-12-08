# -*- coding: utf-8 -*-
"""
datacentermap.com 公开设施页低频爬虫（由用户在自己电脑上运行，用户自担条款与法律风险）。

原则
- 只抓不登录就能看到的公开页面；不登录、不带 cookie、不绕过付费墙/验证码/任何访问控制。
- 先读取 robots.txt，每个 URL 抓取前用 robots 规则检查；robots 不允许的一律跳过。
- 单线程、低频（默认每请求间隔 6 秒，带随机抖动；robots 里若有更长的 Crawl-delay 以它为准）。
- 遇到 429/503 按 Retry-After 退避；遇到登录页、验证码、403 等访问控制信号立即停止，不做任何绕过。
- 已抓页面缓存到本地（只保存页面内嵌的公开 JSON），重复运行自动跳过 = 断点续爬。
- User-Agent 用通用名，不含任何个人信息。

数据来源
设施页 HTML 里有 Next.js 的 <script id="__NEXT_DATA__">，其中 props.pageProps.dc 就是页面上显示的设施信息
（名称、运营商、地址、坐标、状态、容量 MW、面积、PUE、冗余、认证、年份……），ecosystem 页还列出驻场服务商。
URL 清单来自站点公开的 sitemap.xml（sitemap/dcs_*.xml）。

用法（Python 3.8+，只用标准库）
    python dcm_scraper.py sitemap                       # 1) 下载 sitemap，生成 URL 清单（约 1.6 万个设施页）
    python dcm_scraper.py crawl --country united-kingdom --limit 20   # 2) 先小规模试跑
    python dcm_scraper.py crawl                         #    全量（约 1.6 万页 × 6 秒 ≈ 27 小时，可随时 Ctrl+C，重跑会续上）
    python dcm_scraper.py crawl --ecosystem             #    同时抓有服务商的设施的 ecosystem 页（请求数会增加）
    python dcm_scraper.py parse                         # 3) 从缓存生成 CSV（随时可跑，不联网）
    python dcm_scraper.py countries                     #    各国家/美国各州的页数，多人分工时用
    python dcm_scraper.py crawl --country usa/virginia,usa/texas   # 美国可按州分
    python dcm_scraper.py crawl --part 2/6              # 多人分工：共 6 人，我负责第 2 份（各份互不重叠）

输出（默认目录 ./dcm_data/，用 --out 改）
    cache/sitemap/*.xml          sitemap 原文
    cache/pages/<路径>.json.gz   每个页面的 pageProps（公开 JSON）
    urls.txt                     设施页 URL 清单
    crawl_log.csv                每次请求的时间、URL、HTTP 状态
    dcm_facilities.csv           设施主表（字段对齐 global_dc_facilities.csv，便于 build.py 合并）
    dcm_ecosystem.csv            设施 → 驻场服务商/网络/云（需 --ecosystem）
    dcm_relations.csv            设施的园区父子关系、业主(owners)、租户(tenants)
"""
import argparse
import csv
import gzip
import io
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
import zlib

BASE = "https://www.datacentermap.com"
UA = "dc-research-crawler/0.1 (academic research; low-rate)"
NEXT_RE = re.compile(r'<script id="__NEXT_DATA__" type="application/json"[^>]*>(.*?)</script>', re.S)
LOC_RE = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>")
SQFT_TO_M2 = 0.09290304


class StopCrawl(Exception):
    """遇到访问控制信号（登录/验证码/403）或连续错误：停止，不尝试绕过。"""


# ----------------------------------------------------------------------------- 网络
class Fetcher:
    def __init__(self, out, delay, max_retries=4):
        self.out = out
        self.delay = delay
        self.max_retries = max_retries
        self.last = 0.0
        self.consec_err = 0
        self.last_status = None
        self.robots = urllib.robotparser.RobotFileParser()
        self.log_path = os.path.join(out, "crawl_log.csv")
        new_log = not os.path.exists(self.log_path)
        self.log = open(self.log_path, "a", newline="", encoding="utf-8")
        self.logw = csv.writer(self.log)
        if new_log:
            self.logw.writerow(["time_utc", "url", "http_status", "note"])

    def load_robots(self):
        txt = self._get(BASE + "/robots.txt", check_robots=False).decode("utf-8", "replace")
        with open(os.path.join(self.out, "robots.txt"), "w", encoding="utf-8") as f:
            f.write(txt)
        self.robots.parse(txt.splitlines())
        cd = self.robots.crawl_delay(UA)
        if cd and float(cd) > self.delay:
            print(f"robots.txt Crawl-delay={cd}s，间隔调整为 {cd}s")
            self.delay = float(cd)

    def allowed(self, url):
        return self.robots.can_fetch(UA, url)

    def _wait(self):
        gap = self.delay * random.uniform(1.0, 1.4) - (time.time() - self.last)
        if gap > 0:
            time.sleep(gap)

    def _get(self, url, check_robots=True):
        if check_robots and not self.allowed(url):
            raise PermissionError("robots.txt 不允许: " + url)
        for attempt in range(self.max_retries + 1):
            self._wait()
            req = urllib.request.Request(url, headers={
                "User-Agent": UA,
                "Accept": "text/html,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Encoding": "gzip",
                "Accept-Language": "en",
            })
            status, note = None, ""
            self.last_status = None
            try:
                with urllib.request.urlopen(req, timeout=40) as r:
                    status = r.status
                    body = r.read()
                    if r.headers.get("Content-Encoding") == "gzip":
                        body = gzip.decompress(body)
                    final = r.geturl()
                self.last = time.time()
                if re.search(r"/(login|signin|sign-in|account)\b", urllib.parse.urlparse(final).path, re.I):
                    self._logrow(url, status, "redirected to login")
                    raise StopCrawl("被重定向到登录页，停止（不绕过访问控制）: " + final)
                low = body[:50000].lower()
                if b"<html" in low and b"__NEXT_DATA__" not in body and (
                        b"captcha" in low or b"cf-challenge" in low or b"challenge-platform" in low):
                    self._logrow(url, status, "captcha/challenge")
                    raise StopCrawl("出现验证码/人机校验页面，停止（不绕过）: " + url)
                self._logrow(url, status, "")
                self.consec_err = 0
                return body
            except urllib.error.HTTPError as e:
                self.last = time.time()
                status = e.code
                self.last_status = e.code
                if e.code == 404 or e.code == 410:
                    self._logrow(url, status, "not found")
                    return None
                if e.code in (401, 403):
                    self._logrow(url, status, "access denied")
                    raise StopCrawl(f"HTTP {e.code}（访问被拒），停止，不做绕过: {url}")
                if e.code in (429, 500, 502, 503, 504):
                    ra = e.headers.get("Retry-After")
                    wait = int(ra) if (ra and ra.isdigit()) else min(600, 30 * 2 ** attempt)
                    note = f"retry in {wait}s"
                    self._logrow(url, status, note)
                    print(f"  HTTP {e.code}，{wait} 秒后重试（第 {attempt + 1} 次）")
                    time.sleep(wait)
                    continue
                self._logrow(url, status, "http error")
                break
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                self.last = time.time()
                wait = min(300, 20 * 2 ** attempt)
                self._logrow(url, "", f"net error {e}; retry in {wait}s")
                print(f"  网络错误 {e}，{wait} 秒后重试")
                time.sleep(wait)
        self.consec_err += 1
        if self.consec_err >= 5:
            raise StopCrawl("连续 5 个 URL 失败，停止。稍后重跑会从断点继续。")
        return None

    def get(self, url):
        return self._get(url, check_robots=True)

    def _logrow(self, url, status, note):
        self.logw.writerow([time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), url, status, note])
        self.log.flush()


# ----------------------------------------------------------------------------- 缓存
def cache_path(out, url):
    p = urllib.parse.urlparse(url).path.strip("/") or "index"
    p = re.sub(r"[^A-Za-z0-9/_\-.]", "_", p)
    return os.path.join(out, "cache", "pages", *p.split("/")) + ".json.gz"


def save_page(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(tmp, path)  # 原子写入，中断不会留下半个文件


def load_page(path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def extract_pageprops(html):
    m = NEXT_RE.search(html)
    if not m:
        return None
    pp = json.loads(m.group(1)).get("props", {}).get("pageProps", {})
    pp.pop("cookies", None)  # 站点给访客的地理/同意 cookie 回显，与设施无关
    return pp


# ----------------------------------------------------------------------------- 1. sitemap
def cmd_sitemap(a):
    fx = Fetcher(a.out, a.delay)
    fx.load_robots()
    sdir = os.path.join(a.out, "cache", "sitemap")
    os.makedirs(sdir, exist_ok=True)
    idx = fx.get(BASE + "/sitemap.xml")
    open(os.path.join(sdir, "sitemap.xml"), "wb").write(idx)
    subs = [u for u in LOC_RE.findall(idx.decode("utf-8", "replace")) if re.search(r"/sitemap/dcs_\d+\.xml$", u)]
    print(f"sitemap 索引：{len(subs)} 个设施子 sitemap")
    urls = []
    for u in subs:
        fp = os.path.join(sdir, u.rsplit("/", 1)[1])
        if not os.path.exists(fp) or a.refresh:
            body = fx.get(u)
            if body is None:
                continue
            open(fp, "wb").write(body)
        got = LOC_RE.findall(open(fp, encoding="utf-8", errors="replace").read())
        print(f"  {os.path.basename(fp)}: {len(got)}")
        urls += got
    urls = sorted(set(urls))
    with open(os.path.join(a.out, "urls.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(urls) + "\n")
    print(f"共 {len(urls)} 个设施页 URL → {os.path.join(a.out, 'urls.txt')}")


# ----------------------------------------------------------------------------- 2. crawl
def has_ecosystem(pp):
    st = (pp.get("dc") or {}).get("meta_stats") or {}
    return any(int(st.get(k) or 0) > 0 for k in ("networkproviders", "serviceproviders", "clouds", "ixps", "networkpresence"))


def cmd_countries(a):
    """统计 urls.txt 里每个国家（美国按州）的设施页数，方便分工。"""
    from collections import Counter
    up = os.path.join(a.out, "urls.txt")
    if not os.path.exists(up):
        sys.exit("没有 urls.txt，请先运行: python dcm_scraper.py sitemap")
    c = Counter()
    for u in open(up, encoding="utf-8"):
        parts = urllib.parse.urlparse(u.strip()).path.strip("/").split("/")
        if parts and parts[0]:
            c[parts[0] + ("/" + parts[1] if parts[0] == "usa" and len(parts) > 1 else "")] += 1
    for k, n in c.most_common():
        print(f"{n:6d}  {k}")
    print(f"共 {sum(c.values())} 页，{len(c)} 个国家/州")


def cmd_crawl(a):
    up = os.path.join(a.out, "urls.txt")
    if a.urls_file:
        up = a.urls_file
    if not os.path.exists(up):
        sys.exit("没有 urls.txt，请先运行: python dcm_scraper.py sitemap")
    urls = [u.strip() for u in open(up, encoding="utf-8") if u.strip().startswith("http")]
    if a.country:
        # 可写国家（usa）或国家/州（usa/virginia），逗号分隔；按网址路径前缀匹配
        cs = [c.strip().lower().strip("/") for c in a.country.split(",") if c.strip()]
        urls = [u for u in urls if any((urllib.parse.urlparse(u).path.strip("/") + "/").startswith(c + "/") for c in cs)]
    if a.part:
        # 多人分工：按 URL 的 CRC32 哈希分成 M 份，取第 N 份；与 urls.txt 的顺序和抓取时间无关，各人结果不重叠
        try:
            k, m = (int(x) for x in a.part.split("/"))
            assert 1 <= k <= m
        except Exception:
            sys.exit("--part 写成 N/M，如 2/6 表示共 6 人、我负责第 2 份")
        urls = [u for u in urls if zlib.crc32(u.encode("utf-8")) % m == k - 1]
    nf_path = os.path.join(a.out, "not_found.txt")  # 404/410 的 URL 记下来，续爬时不再请求
    not_found = set(open(nf_path, encoding="utf-8").read().split()) if os.path.exists(nf_path) else set()
    todo = [u for u in urls if not os.path.exists(cache_path(a.out, u)) and u not in not_found]
    if a.ecosystem:
        # 已抓的概览页里有服务商、但 ecosystem 页还没抓的，也补上
        for u in urls:
            cp = cache_path(a.out, u)
            eu = u.rstrip("/") + "/ecosystem/"
            if os.path.exists(cp) and eu not in not_found and not os.path.exists(cache_path(a.out, eu)):
                try:
                    if has_ecosystem(load_page(cp)):
                        todo.append(eu)
                except Exception:
                    pass
    if a.limit:
        todo = todo[: a.limit]
    print(f"设施页 URL 共 {len(urls)}，本次待抓 {len(todo)}（其余已缓存或已知 404）"
          f"（间隔约 {a.delay}s，预计 {len(todo) * a.delay * 1.2 / 3600:.1f} 小时起）")
    fx = Fetcher(a.out, a.delay)
    fx.load_robots()
    done = skipped = 0
    queue = list(todo)
    try:
        while queue:
            u = queue.pop(0)
            if not fx.allowed(u):
                skipped += 1
                fx._logrow(u, "", "disallowed by robots.txt")
                continue
            body = fx.get(u)
            if body is None:
                if fx.last_status in (404, 410):
                    not_found.add(u)
                    with open(nf_path, "a", encoding="utf-8") as f:
                        f.write(u + "\n")
                continue
            pp = extract_pageprops(body.decode("utf-8", "replace"))
            if pp is None or not pp.get("dc"):
                fx._logrow(u, "", "no __NEXT_DATA__ dc (page structure changed?)")
                print("  页面里没有找到设施 JSON，可能网站改版：", u)
                continue
            pp["_url"] = u
            pp["_fetched_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            save_page(cache_path(a.out, u), pp)
            done += 1
            if a.ecosystem and not u.endswith("/ecosystem/") and has_ecosystem(pp):
                eu = u.rstrip("/") + "/ecosystem/"
                if eu not in not_found and not os.path.exists(cache_path(a.out, eu)):
                    queue.insert(0, eu)
            if done % 25 == 0 or not queue:
                print(f"  已抓 {done}，剩余 {len(queue)}  {u}")
    except KeyboardInterrupt:
        print("\n手动中断。已抓的页面都在缓存里，重跑同一命令会从断点继续。")
    except StopCrawl as e:
        print("\n停止：", e)
    print(f"本次新抓 {done} 页，robots 跳过 {skipped}。运行 `python dcm_scraper.py parse` 生成 CSV。")


# ----------------------------------------------------------------------------- 3. parse
STAGE = {2: "运营中", 1: "在建", 0: "规划中"}  # 由页面状态文字与投产年份对照推定，见 README


def num(x):
    try:
        v = float(str(x).replace(",", "").strip())
        return v
    except Exception:
        return None


def flat(d, prefix):
    out = {}
    if isinstance(d, dict):
        for k, v in d.items():
            if isinstance(v, (dict, list)):
                v = json.dumps(v, ensure_ascii=False)
            out[f"{prefix}.{k}"] = v
    return out


def area_m2(v, units):
    v = num(v)
    if not v:
        return None
    return round(v * SQFT_TO_M2, 1) if (units or "").lower() == "imperial" else round(v, 1)


FAC_COLS = [
    "dcm_id", "url", "name", "operator", "operator_link", "listing_type", "capacity_type_dcm", "tags",
    "parent_dcm_id", "parent_name", "parent_link",
    "address", "address_details", "postcode", "city", "admin1", "country", "market",
    "lat", "lon",
    "status", "dcm_stage", "dcm_status_flag", "year_operational",
    "it_capacity_mw", "capacity_type", "mw_live", "mw_builtout", "mw_underconstruction", "mw_planned", "mw_pipeline", "mw_referenced",
    "building_area_m2", "building_area_type", "whitespace_m2", "footprint_building_m2", "units_raw",
    "facility_type", "facility_type_basis",
    "pue", "cooling_raw", "ups_redundancy", "cooling_redundancy", "tier_designed",
    "peeringdb_id", "provider_site_code",
    "n_ixps", "n_clouds", "n_network_presence", "n_network_providers", "n_service_providers", "n_children",
    "fetched_utc", "meta_json",
]


def facility_row(pp):
    dc = pp["dc"]
    comp = dc.get("companies") or {}
    cap = dc.get("meta_capacity") or {}
    pw = dc.get("meta_power") or {}
    bd = dc.get("meta_building") or {}
    st = dc.get("meta_stats") or {}
    ref = dc.get("meta_references") or {}
    stdz = dc.get("meta_standards") or {}
    units = dc.get("metaunits")
    parent = pp.get("parent") or {}
    tags = dc.get("tags") or []

    mw = {k: num(cap.get(k)) for k in ("mw_live", "mw_builtout", "mw_underconstruction", "mw_planned", "mw_pipeline", "mw_referenced")}
    it_mw, cap_type = None, ""
    for k, lab in (("mw_live", "DCM 已上线 IT 容量 (mw_live)"), ("mw_builtout", "DCM 建成满载容量 (mw_builtout)"),
                   ("mw_referenced", "DCM 引用容量 (mw_referenced)")):
        if mw[k]:
            it_mw, cap_type = mw[k], lab
            break

    ba, ba_type = area_m2(cap.get("buildingsize"), units), "建筑面积 (buildingsize)"
    ws = area_m2(cap.get("whitespace_builtout") or cap.get("whitespace_referenced") or cap.get("whitespace_live"), units)
    if not ba and ws:
        ba, ba_type = ws, "白空间（机房面积）"

    ct = (dc.get("capacitytype") or "")
    tag_txt = " ".join(map(str, tags)).lower()
    if re.search(r"\bai\b|gpu|hpc", tag_txt) or re.search(r"\bai\b|gpu", ct.lower()):
        ftype, fbasis = "AI相关", f"DCM capacitytype={ct}; tags={tags}"
    elif re.search(r"hyperscale|cloud", ct.lower()):
        ftype, fbasis = "云计算相关", f"DCM capacitytype={ct}"
    elif ct:
        ftype, fbasis = "普通", f"DCM capacitytype={ct}"
    else:
        ftype, fbasis = "", ""

    cool = "; ".join(f"{k}={v}" for k, v in {**pw, **bd}.items() if "cool" in k.lower() and "redundancy" not in k.lower())

    meta = {}
    for k in ("meta_capacity", "meta_power", "meta_building", "meta_standards", "meta_security", "meta_amenities", "meta_references"):
        meta.update(flat(dc.get(k), k))

    return {
        "dcm_id": dc.get("id"), "url": pp.get("_url", ""), "name": dc.get("name"),
        "operator": comp.get("name"), "operator_link": comp.get("link"),
        "listing_type": dc.get("listingtype"), "capacity_type_dcm": ct, "tags": json.dumps(tags, ensure_ascii=False) if tags else "",
        "parent_dcm_id": dc.get("parent") or "", "parent_name": parent.get("name", ""), "parent_link": parent.get("link", ""),
        "address": dc.get("address"), "address_details": dc.get("address_details"), "postcode": dc.get("postal"),
        "city": dc.get("city"), "admin1": dc.get("state"), "country": dc.get("country"), "market": dc.get("market"),
        "lat": dc.get("latitude"), "lon": dc.get("longitude"),
        "status": STAGE.get(dc.get("stage"), ""), "dcm_stage": dc.get("stage"), "dcm_status_flag": dc.get("status"),
        "year_operational": bd.get("year_operational", ""),
        "it_capacity_mw": it_mw or "", "capacity_type": cap_type, **{k: (v if v is not None else "") for k, v in mw.items()},
        "building_area_m2": ba or "", "building_area_type": ba_type if ba else "",
        "whitespace_m2": ws or "", "footprint_building_m2": area_m2(bd.get("footprint_building"), units) or "",
        "units_raw": units or "",
        "facility_type": ftype, "facility_type_basis": fbasis,
        "pue": num(pw.get("pue")) or "", "cooling_raw": cool,
        "ups_redundancy": pw.get("ups_redundancy", ""), "cooling_redundancy": pw.get("cooling_redundancy", ""),
        "tier_designed": stdz.get("tier_designed", ""),
        "peeringdb_id": ref.get("peeringdb_id", ""), "provider_site_code": ref.get("provider_id", ""),
        "n_ixps": st.get("ixps", ""), "n_clouds": st.get("clouds", ""), "n_network_presence": st.get("networkpresence", ""),
        "n_network_providers": st.get("networkproviders", ""), "n_service_providers": st.get("serviceproviders", ""),
        "n_children": st.get("children", ""),
        "fetched_utc": pp.get("_fetched_utc", ""),
        "meta_json": json.dumps(meta, ensure_ascii=False) if meta else "",
    }


def ent_name(x):
    if isinstance(x, dict):
        for k in ("name", "cname", "headline"):
            if x.get(k):
                return x[k], x.get("link") or x.get("clink") or ""
    return str(x), ""


def cmd_parse(a):
    root = os.path.join(a.out, "cache", "pages")
    if not os.path.isdir(root):
        sys.exit("缓存为空，请先运行 crawl")
    fac, eco, rel = {}, [], []
    n = bad = 0
    for dp, _, fs in os.walk(root):
        for fn in fs:
            if not fn.endswith(".json.gz"):
                continue
            try:
                pp = load_page(os.path.join(dp, fn))
            except Exception:
                bad += 1
                continue
            n += 1
            dc = pp.get("dc") or {}
            if pp.get("tab") == "ecosystem" or str(pp.get("_url", "")).endswith("/ecosystem/"):
                for e in pp.get("ecosystem") or []:
                    sv = e.get("services") or {}
                    eco.append({
                        "dcm_id": dc.get("id"), "dc_name": dc.get("name"), "company": e.get("cname"), "company_link": e.get("clink"),
                        "headline": e.get("headline"), "score": e.get("score"),
                        "services_colo": ";".join(k for k, v in (sv.get("colo") or {}).items() if v),
                        "services_cloud": ";".join(k for k, v in (sv.get("cloud") or {}).items() if v),
                        "services_net": ";".join(k for k, v in (sv.get("net") or {}).items() if v),
                        "raw": json.dumps({k: v for k, v in e.items() if k not in ("services",)}, ensure_ascii=False),
                    })
                continue
            row = facility_row(pp)
            fac[row["dcm_id"]] = row
            for ch in pp.get("dcchildren") or []:
                rel.append({"dcm_id": dc.get("id"), "dc_name": dc.get("name"), "relation": "campus_child",
                            "entity": ch.get("name"), "entity_link": ch.get("link"),
                            "entity_operator": (ch.get("companies") or {}).get("name", "")})
            for role in ("owners", "tenants"):
                for x in pp.get(role) or []:
                    nm, lk = ent_name(x)
                    rel.append({"dcm_id": dc.get("id"), "dc_name": dc.get("name"), "relation": role[:-1],
                                "entity": nm, "entity_link": lk, "entity_operator": ""})

    def write(name, rows, cols):
        p = os.path.join(a.out, name)
        with open(p, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        print(f"  {name}: {len(rows)} 行")

    print(f"读取缓存 {n} 页（损坏 {bad}）")
    write("dcm_facilities.csv", sorted(fac.values(), key=lambda r: int(r["dcm_id"] or 0)), FAC_COLS)
    write("dcm_ecosystem.csv", eco, ["dcm_id", "dc_name", "company", "company_link", "headline", "score",
                                     "services_colo", "services_cloud", "services_net", "raw"])
    write("dcm_relations.csv", rel, ["dcm_id", "dc_name", "relation", "entity", "entity_link", "entity_operator"])


# ----------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="dcm_data", help="输出/缓存目录（默认 ./dcm_data）")
    ap.add_argument("--delay", type=float, default=6.0, help="请求间隔秒数（默认 6，不建议低于 5）")
    sp = ap.add_subparsers(dest="cmd", required=True)
    s1 = sp.add_parser("sitemap", help="下载 sitemap，生成 urls.txt")
    s1.add_argument("--refresh", action="store_true", help="重新下载已缓存的子 sitemap")
    s2 = sp.add_parser("crawl", help="抓取设施页（可断点续爬）")
    s2.add_argument("--country", help="只抓这些国家（或美国的州），逗号分隔，如 united-kingdom,germany 或 usa/virginia,usa/texas")
    s2.add_argument("--part", help="多人分工：N/M，共 M 人时负责第 N 份，如 --part 2/6")
    s2.add_argument("--limit", type=int, default=0, help="本次最多抓多少页（试跑用）")
    s2.add_argument("--ecosystem", action="store_true", help="对有服务商/网络的设施，再抓其 /ecosystem/ 页")
    s2.add_argument("--urls-file", help="用自定义 URL 清单代替 urls.txt")
    sp.add_parser("parse", help="从缓存生成 CSV（不联网）")
    sp.add_parser("countries", help="列出各国家/美国各州的设施页数（不联网，用于分工）")
    a = ap.parse_args()
    if a.delay < 3:
        sys.exit("--delay 不能低于 3 秒")
    os.makedirs(a.out, exist_ok=True)
    {"sitemap": cmd_sitemap, "crawl": cmd_crawl, "parse": cmd_parse, "countries": cmd_countries}[a.cmd](a)


if __name__ == "__main__":
    main()
