"""在用户电脑上运行（远程控制）：服务对象依赖补全所需的公开数据（2026-12-09）。
仅用 Python 标准库。用法:
  python fetch_layer1_layer2.py <global_dc 目录> [--only=dns,ipmap,edgar,eurostat,oecd,ilo]
输入: raw/service_2026-12-09/key_domains.csv（service_layer1.py prep 生成：重点企业域名与要查的子域名标签）
输出: raw/service_2026-12-09/ 下
  dns/subdomain_dns.jsonl.gz   重点企业子域名 A/CNAME（含通配符探测）
  ipmap/ipmap_locate.jsonl.gz  RIPE IPmap（基于 RIPE Atlas 探针时延与众包的基础设施 IP 定位）结果
  edgar/fts_<provider>.jsonl   SEC EDGAR 全文检索：近一年 10-K 中提到各云/托管商的申报公司
  eurostat/isoc_cicce_usen2.tsv.gz  欧盟分行业（NACE）企业云服务使用率
  oecd/DSD_ICT_B_DF_BUSINESSES.csv  OECD ICT Access and Usage by Businesses（云服务使用率，含非欧盟国家）
  ilo/EMP_TEMP_SEX_ECO_NB_A.csv.gz  ILOSTAT 分行业（ISIC 门类）就业人数，作为行业规模权重
条款：普通 DNS 解析；RIPE IPmap 公开 API（批量 50 个/次，单线程，间隔 1 秒）；SEC EDGAR 公平访问（≤10 次/秒，此处 2 次/秒）；
Eurostat/OECD/ILO 开放数据（注明来源即可再利用）。
"""
import csv, gzip, json, os, random, re, socket, string, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

UA = "dc-resilience-research/0.2 (academic research; python-urllib)"
ROOT = sys.argv[1]
OUT = os.path.join(ROOT, "raw", "service_2026-12-09")
ONLY = next((a.split("=", 1)[1].split(",") for a in sys.argv if a.startswith("--only=")), None)
os.makedirs(OUT, exist_ok=True)
log = open(os.path.join(OUT, "fetch_log.txt"), "a", encoding="utf-8")

def P(*a):
    s = " ".join(str(x) for x in a); print(s, flush=True); log.write(s + "\n"); log.flush()

def get(url, timeout=300, headers=None, tries=3, wait=10):
    h = {"User-Agent": UA}
    if headers: h.update(headers)
    last = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as r:
                return r.read()
        except Exception as e:
            last = e; P("  retry", i + 1, url[:140], repr(e)[:200]); time.sleep(wait * (i + 1))
    raise RuntimeError("failed: " + url + " " + repr(last)[:200])

def save(rel, data):
    p = os.path.join(OUT, rel); os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "wb").write(data); P("saved", rel, len(data), "bytes"); return p

def step(name, fn):
    t = time.time()
    try: fn()
    except Exception as e: P("!! step failed:", name, repr(e)[:300])
    P("-- step", name, "%.0fs" % (time.time() - t))

# 1 子域名 DNS
def dns():
    rows = list(csv.DictReader(open(os.path.join(OUT, "key_domains.csv"), encoding="utf-8")))
    P("key domains", len(rows))
    socket.setdefaulttimeout(4)
    def res(host):
        try:
            name, aliases, ips = socket.gethostbyname_ex(host)
            return {"canonical": name, "aliases": aliases, "ips": sorted(ips)}
        except Exception as e:
            return None
    def one(r):
        d = r["domain"]; out = {"domain": d, "subs": {}}
        probe = "zz" + "".join(random.choice(string.ascii_lowercase) for _ in range(10))
        w = res(probe + "." + d)
        out["wildcard"] = w["ips"] if w else []
        for lab in r["labels"].split(";"):
            h = res(lab + "." + d)
            if h: out["subs"][lab] = h
        return out
    p = os.path.join(OUT, "dns", "subdomain_dns.jsonl.gz"); os.makedirs(os.path.dirname(p), exist_ok=True)
    n = hit = 0
    with gzip.open(p, "wt", encoding="utf-8") as f, ThreadPoolExecutor(96) as ex:
        for o in ex.map(one, rows):
            f.write(json.dumps(o) + "\n"); n += 1; hit += bool(o["subs"])
            if n % 1000 == 0: P("  dns", n, "with subs", hit)
    P("saved", p, n, "domains,", hit, "with resolved subdomains")

# 2 RIPE IPmap
CDN_HINT = ("akamai", "edgekey", "edgesuite", "cloudfront", "fastly", "cloudflare", "azurefd", "azureedge", "incapdns", "cdn77",
            "googlehosted", "ghs.google", "trafficmanager")
def ipmap():
    p = os.path.join(OUT, "dns", "subdomain_dns.jsonl.gz")
    ips = set()
    for l in gzip.open(p, "rt", encoding="utf-8"):
        o = json.loads(l); wc = set(o.get("wildcard") or [])
        for lab, h in o["subs"].items():
            names = " ".join([h["canonical"]] + h["aliases"]).lower()
            if any(k in names for k in CDN_HINT): continue   # CDN 任播地址定位无意义
            if wc and set(h["ips"]) <= wc: continue
            ips.update(h["ips"][:2])
    import ipaddress
    ips = sorted(i for i in ips if ipaddress.ip_address(i).is_global); P("ipmap unique IPs", len(ips))
    q = os.path.join(OUT, "ipmap", "ipmap_locate.jsonl.gz"); os.makedirs(os.path.dirname(q), exist_ok=True)
    done = set()
    if os.path.exists(q):
        try:
            for l in gzip.open(q, "rt", encoding="utf-8"): done.add(json.loads(l)["ip"])
        except Exception: pass
    todo = [i for i in ips if i not in done]
    with gzip.open(q, "at", encoding="utf-8") as f:
        for k in range(0, len(todo), 50):
            chunk = todo[k:k + 50]
            try:
                data = json.loads(get("https://ipmap-api.ripe.net/v1/locate/all?resources=" + ",".join(chunk), timeout=60, tries=3, wait=5))
            except Exception as e:
                P("  ipmap chunk failed", k, repr(e)[:150]); continue
            if k == 0: save("ipmap/sample_response.json", json.dumps(data, indent=1)[:20000].encode())
            loc = data.get("data", data) if isinstance(data, dict) else data
            for ip in chunk:
                v = loc.get(ip) if isinstance(loc, dict) else None
                f.write(json.dumps({"ip": ip, "loc": v}) + "\n")
            if k % 2000 == 0: P("  ipmap", k, "/", len(todo))
            time.sleep(1)
    P("ipmap done")

# 3 SEC EDGAR 全文检索（10-K 近一年）
EDGAR_Q = {"AWS": '"Amazon Web Services"', "Azure": '"Microsoft Azure"', "GoogleCloud": '"Google Cloud Platform"',
           "OracleCloud": '"Oracle Cloud Infrastructure"', "Equinix": '"Equinix"', "DigitalRealty": '"Digital Realty"',
           "CyrusOne": '"CyrusOne"', "QTS": '"QTS Data Centers"', "Switch": '"Switch, Ltd"', "Iron Mountain": '"Iron Mountain data center"'}
def edgar():
    for key, q in EDGAR_Q.items():
        p = os.path.join(OUT, "edgar", f"fts_{key}.jsonl")
        if os.path.exists(p) and os.path.getsize(p) > 100: P("exists", p); continue
        os.makedirs(os.path.dirname(p), exist_ok=True)
        rows = []
        for frm in range(0, 10000, 100):
            url = ("https://efts.sec.gov/LATEST/search-index?" + urllib.parse.urlencode(
                {"q": q, "forms": "10-K", "dateRange": "custom", "startdt": "2025-12-01", "enddt": "2026-12-08", "from": frm}))
            d = json.loads(get(url, timeout=60, tries=3, wait=5))
            hits = d.get("hits", {}).get("hits", [])
            for h in hits:
                s = h.get("_source", {})
                rows.append({"id": h.get("_id"), "ciks": s.get("ciks"), "display_names": s.get("display_names"), "form": s.get("form"),
                             "file_date": s.get("file_date"), "sics": s.get("sics"), "biz_states": s.get("biz_states"),
                             "inc_states": s.get("inc_states"), "adsh": s.get("adsh")})
            tot = d.get("hits", {}).get("total", {}).get("value", 0)
            time.sleep(0.5)
            if frm + 100 >= tot or not hits: break
        with open(p, "w", encoding="utf-8") as f:
            for r in rows: f.write(json.dumps(r) + "\n")
        P("edgar", key, len(rows), "filings")

# 4 Eurostat
def eurostat():
    for ds in ("isoc_cicce_usen2", "isoc_cicce_usen2a"):
        try:
            save(f"eurostat/{ds}.tsv.gz", get(f"https://ec.europa.eu/eurostat/api/dissemination/sdmx/2.1/data/{ds}?format=TSV&compressed=true"))
        except Exception as e: P("eurostat", ds, repr(e)[:200])

# 5 OECD ICT 企业使用
def oecd():
    fl = get("https://sdmx.oecd.org/public/rest/dataflow/all", timeout=300).decode("utf-8", "replace")
    save("oecd/dataflows.xml", fl.encode())
    ids = sorted(set(re.findall(r'<structure:Dataflow id="([^"]+)" agencyID="([^"]+)"', fl)))
    hit = [(i, a) for i, a in ids if "ICT_B" in i]
    P("oecd ICT dataflows", hit)
    for i, a in hit[:3]:
        try:
            save(f"oecd/{i.replace('@', '_')}.csv", get(f"https://sdmx.oecd.org/public/rest/data/{a},{i},/all?startPeriod=2019&format=csvfilewithlabels", timeout=600))
        except Exception as e: P("oecd", i, repr(e)[:200])

# 6 ILOSTAT 分行业就业
def ilo():
    for u in ("https://rplumber.ilo.org/data/indicator/?id=EMP_TEMP_SEX_ECO_NB_A&timefrom=2018&format=.csv.gz",
              "https://www.ilo.org/ilostat-files/WEB_bulk_download/indicator/EMP_TEMP_SEX_ECO_NB_A.csv.gz"):
        try: save("ilo/EMP_TEMP_SEX_ECO_NB_A.csv.gz", get(u, timeout=600)); return
        except Exception as e: P("ilo", u, repr(e)[:200])

P("== start", time.strftime("%Y-%m-%d %H:%M:%S"))
for nm, fn in [("eurostat", eurostat), ("oecd", oecd), ("ilo", ilo), ("edgar", edgar), ("dns", dns), ("ipmap", ipmap)]:
    if ONLY and nm not in ONLY: continue
    step(nm, fn)
P("== done", time.strftime("%Y-%m-%d %H:%M:%S"))
