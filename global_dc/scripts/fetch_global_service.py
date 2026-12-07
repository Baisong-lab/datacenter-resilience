"""在用户电脑上运行：下载全球服务对象分析所需的公开数据（2026-12-07）。
仅用 Python 标准库（若已安装 dnspython 则额外查询 MX/CNAME）。
用法: python fetch_global_service.py <输出目录> [--skip-dns] [--only=wikidata,dns]
来源与条款：
- PeeringDB API（AUP 允许研究使用，需注明来源）：fac, net, org, netfac, ix, ixfac 全量，每个对象 1 次请求，间隔 5 秒。
- CAIDA AS Organizations（as2org，CAIDA AUP，学术研究可用）：最新一期。
- iptoasn.com ip2asn-v4（PDDL 公有领域）。
- 云厂商官方公布的 IP 段：Google Cloud、Microsoft Azure Service Tags、Oracle Cloud、Cloudflare（AWS 由云端获取）。
- Wikidata SPARQL（CC0）：有官网和行业的上市/大型企业。
- DNS：对 Wikidata 企业官网域名做 www A/CNAME 与根域 MX 查询（普通 DNS 解析，每域 2-3 次）。
"""
import gzip, json, os, re, socket, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

UA = "dc-resilience-research/0.1 (academic research; python-urllib)"
OUT = sys.argv[1]
SKIP_DNS = "--skip-dns" in sys.argv
ONLY = next((a.split("=", 1)[1].split(",") for a in sys.argv if a.startswith("--only=")), None)
os.makedirs(OUT, exist_ok=True)
log = open(os.path.join(OUT, "fetch_log.txt"), "a", encoding="utf-8")

def P(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True); log.write(s + "\n"); log.flush()

def get(url, timeout=300, headers=None, tries=3, wait=10):
    h = {"User-Agent": UA}
    if headers: h.update(headers)
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as r:
                return r.read()
        except Exception as e:
            P("  retry", i + 1, url[:120], repr(e)[:200]); time.sleep(wait * (i + 1))
    raise RuntimeError("failed: " + url)

def save(rel, data):
    p = os.path.join(OUT, rel); os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "wb").write(data); P("saved", rel, len(data), "bytes")
    return p

def step(name, fn):
    try: fn()
    except Exception as e: P("!! step failed:", name, repr(e)[:300])

# 1 PeeringDB
def pdb():
    key = os.environ.get("PEERINGDB_API_KEY")
    hdr = {"Authorization": "Api-Key " + key} if key else None
    for obj in ["fac", "org", "net", "ix", "ixfac", "netfac"]:
        p = os.path.join(OUT, "peeringdb", obj + ".json")
        if os.path.exists(p) and os.path.getsize(p) > 1000: P("exists", p); continue
        save("peeringdb/%s.json" % obj, get("https://www.peeringdb.com/api/%s?depth=0" % obj, headers=hdr))
        time.sleep(5)

# 2 CAIDA as2org
def caida():
    base = "https://publicdata.caida.org/datasets/as-organizations/"
    idx = get(base).decode("utf-8", "replace")
    files = sorted(set(re.findall(r'href="(\d{8}\.as-org2info\.(?:jsonl|txt)\.gz)"', idx)))
    if not files: raise RuntimeError("no as2org files in index")
    latest = max(files, key=lambda f: (f[:8], f.endswith("jsonl.gz")))
    save("caida/" + latest, get(base + latest))

# 3 ip2asn
def ip2asn():
    save("ip2asn/ip2asn-v4.tsv.gz", get("https://iptoasn.com/data/ip2asn-v4.tsv.gz"))

# 4 cloud ranges
def cloud():
    save("cloud/google_cloud.json", get("https://www.gstatic.com/ipranges/cloud.json"))
    save("cloud/oracle_public_ip_ranges.json", get("https://docs.oracle.com/en-us/iaas/tools/public_ip_ranges.json"))
    save("cloud/cloudflare_ips_v4.txt", get("https://www.cloudflare.com/ips-v4"))
    pg = get("https://www.microsoft.com/en-us/download/details.aspx?id=56519").decode("utf-8", "replace")
    m = re.search(r'https://download\.microsoft\.com/download/[^"\']+ServiceTags_Public_\d+\.json', pg)
    if not m: raise RuntimeError("Azure ServiceTags link not found")
    save("cloud/azure_service_tags.json", get(m.group(0)))

# 5 Wikidata companies
SPARQL = {
 "listed": """SELECT ?c ?name ?web ?ind ?indName ?iso ?isic WHERE {
  ?c wdt:P414 ?ex ; wdt:P856 ?web .
  OPTIONAL { ?c wdt:P452 ?ind . OPTIONAL { ?ind rdfs:label ?indName FILTER(LANG(?indName)="en") } OPTIONAL { ?ind wdt:P1422 ?isic } }
  OPTIONAL { ?c wdt:P17 ?cc . ?cc wdt:P298 ?iso }
  OPTIONAL { ?c rdfs:label ?name FILTER(LANG(?name)="en") } }""",
 "large": """SELECT ?c ?name ?web ?ind ?indName ?iso ?isic WHERE {
  ?c wdt:P1128 ?emp . FILTER(?emp >= 1000) ?c wdt:P856 ?web ; wdt:P452 ?ind .
  OPTIONAL { ?ind rdfs:label ?indName FILTER(LANG(?indName)="en") } OPTIONAL { ?ind wdt:P1422 ?isic }
  OPTIONAL { ?c wdt:P17 ?cc . ?cc wdt:P298 ?iso }
  OPTIONAL { ?c rdfs:label ?name FILTER(LANG(?name)="en") } }""",
}
def wikidata():
    for k, q in SPARQL.items():
        url = "https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(q)
        p = os.path.join(OUT, "wikidata", "companies_%s.json" % k)
        if os.path.exists(p) and os.path.getsize(p) > 1000: P("exists", p); continue
        # Wikidata 查询服务限流（故障期 1 次/分钟）：每次请求前等 75 秒，失败后等 90/180/270/360 秒
        time.sleep(75)
        save("wikidata/companies_%s.json" % k, get(url, headers={"Accept": "application/sparql-results+json"}, tries=5, wait=90))

# 6 DNS
def domain_of(u):
    u = (u or "").strip().lower()
    if not u: return None
    if "://" not in u: u = "http://" + u
    h = urllib.parse.urlparse(u).hostname or ""
    h = h[4:] if h.startswith("www.") else h
    return h if "." in h and not re.match(r"^[\d.]+$", h) else None

def dns():
    doms = set()
    for k in SPARQL:
        p = os.path.join(OUT, "wikidata", "companies_%s.json" % k)
        if not os.path.exists(p): continue
        for b in json.load(open(p, encoding="utf-8"))["results"]["bindings"]:
            d = domain_of(b.get("web", {}).get("value"))
            if d: doms.add(d)
    P("domains to resolve:", len(doms))
    try:
        import dns.resolver as R
        res = R.Resolver(); res.lifetime = 4; res.timeout = 2
    except Exception:
        res = None; P("dnspython not installed: A/CNAME via socket only, no MX")
    def one(d):
        r = {"domain": d}
        for host, key in ((("www." + d), "www"), (d, "apex")):
            try:
                name, aliases, ips = socket.gethostbyname_ex(host)
                r[key] = {"canonical": name, "aliases": aliases, "ips": ips}
            except Exception as e:
                r[key] = {"error": type(e).__name__}
        if res:
            try: r["mx"] = sorted(str(x.exchange).rstrip(".").lower() for x in res.resolve(d, "MX"))
            except Exception as e: r["mx_error"] = type(e).__name__
        return r
    socket.setdefaulttimeout(5)
    p = os.path.join(OUT, "dns", "company_dns.jsonl.gz"); os.makedirs(os.path.dirname(p), exist_ok=True)
    n = 0
    with gzip.open(p, "wt", encoding="utf-8") as f, ThreadPoolExecutor(32) as ex:
        for r in ex.map(one, sorted(doms)):
            f.write(json.dumps(r) + "\n"); n += 1
            if n % 2000 == 0: P("  dns", n)
    P("saved dns/company_dns.jsonl.gz", n, "domains")

P("== start", time.strftime("%Y-%m-%d %H:%M:%S"))
for nm, fn in [("peeringdb", pdb), ("caida", caida), ("ip2asn", ip2asn), ("cloud", cloud), ("wikidata", wikidata), ("dns", dns)]:
    if ONLY and nm not in ONLY: continue
    if nm == "dns" and SKIP_DNS: continue
    step(nm, fn)
P("== done", time.strftime("%Y-%m-%d %H:%M:%S"))
