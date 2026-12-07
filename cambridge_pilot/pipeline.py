"""剑桥试点：企业 -> 数据中心/云 依赖关系收集工作流

用法（在本机运行，需联网）:
    pip install dnspython requests
    python pipeline.py companies_input.csv out/

输入 companies_input.csv 至少包含列: company_id,name,domain
输出:
    out/dns_records.csv      每个域名的 A/CNAME/MX/TXT 原始记录
    out/dc_dependency_auto.csv  自动推断的依赖边（需人工复核）
    out/asn_facilities.csv   ASN 在 PeeringDB 中登记的设施

数据源与使用限制:
    - DNS: 本机解析器（dnspython）
    - IP -> ASN: RIPEstat prefix-overview API（公开，注意请求频率）
    - 云 IP 段: AWS ip-ranges.json、Google cloud.json
    - 设施: PeeringDB API（研究用途，遵守 AUP；建议申请 API key 并限速）
    不抓取 datacentermap.com（其服务条款禁止程序化获取）。
"""
import csv, ipaddress, json, os, sys, time
import dns.resolver
import requests

UA = {"User-Agent": "academic-research-dc-resilience/0.1"}
SLEEP = 1.0  # 每次外部 API 调用间隔（秒）

# CNAME / MX 后缀 -> (提供商, 服务类型, relation_type)
PATTERNS = [
    ("cloudfront.net", "Amazon CloudFront", "cdn_edge", "cdn_customer"),
    ("amazonaws.com", "Amazon AWS", "cloud_region", "cloud_customer"),
    ("cloudflare.net", "Cloudflare", "cdn_edge", "cdn_customer"),
    ("akamaiedge.net", "Akamai", "cdn_edge", "cdn_customer"),
    ("edgekey.net", "Akamai", "cdn_edge", "cdn_customer"),
    ("fastly.net", "Fastly", "cdn_edge", "cdn_customer"),
    ("azurewebsites.net", "Microsoft Azure", "cloud_region", "cloud_customer"),
    ("azureedge.net", "Microsoft Azure CDN", "cdn_edge", "cdn_customer"),
    ("trafficmanager.net", "Microsoft Azure", "cloud_region", "cloud_customer"),
    ("googlehosted.com", "Google Cloud", "cloud_region", "cloud_customer"),
    ("mail.protection.outlook.com", "Microsoft 365", "saas", "cloud_customer"),
    ("google.com", "Google Workspace", "saas", "cloud_customer"),
    ("pphosted.com", "Proofpoint", "saas", "saas_customer"),
    ("mimecast.com", "Mimecast", "saas", "saas_customer"),
]
# ASN -> 提供商（A 记录无 CNAME 时使用）
ASN_MAP = {13335: "Cloudflare", 16509: "Amazon AWS", 14618: "Amazon AWS",
           8075: "Microsoft", 15169: "Google", 396982: "Google Cloud",
           20940: "Akamai", 16625: "Akamai", 54113: "Fastly"}


def resolve(name, rtype):
    try:
        ans = dns.resolver.resolve(name, rtype, lifetime=10)
        return [r.to_text() for r in ans], ans.canonical_name.to_text()
    except Exception:
        return [], ""


def cname_chain(name):
    chain, cur = [], name
    for _ in range(8):
        recs, _ = resolve(cur, "CNAME")
        if not recs:
            break
        cur = recs[0].rstrip(".")
        chain.append(cur)
    return chain


def match_pattern(host):
    host = host.lower().rstrip(".")
    for suf, prov, cls, rel in PATTERNS:
        if host.endswith(suf):
            return prov, cls, rel
    return None


def load_cloud_ranges():
    nets = []
    try:
        aws = requests.get("https://ip-ranges.amazonaws.com/ip-ranges.json", headers=UA, timeout=60).json()
        nets += [(ipaddress.ip_network(p["ip_prefix"]), "Amazon AWS", p["region"], p["service"]) for p in aws["prefixes"]]
    except Exception as e:
        print("AWS ranges failed:", e)
    try:
        g = requests.get("https://www.gstatic.com/ipranges/cloud.json", headers=UA, timeout=60).json()
        nets += [(ipaddress.ip_network(p["ipv4Prefix"]), "Google Cloud", p["scope"], p.get("service", "")) for p in g["prefixes"] if "ipv4Prefix" in p]
    except Exception as e:
        print("GCP ranges failed:", e)
    return nets


def cloud_lookup(ip, nets):
    a = ipaddress.ip_address(ip)
    hits = [(n.prefixlen, prov, reg, svc) for n, prov, reg, svc in nets if a in n]
    if not hits:
        return None
    # 取最具体的、且非 GLOBAL 的区域优先
    hits.sort(key=lambda h: (h[2] == "GLOBAL", -h[0]))
    return hits[0][1:]


def ip_to_asn(ip, cache={}):
    if ip in cache:
        return cache[ip]
    time.sleep(SLEEP)
    try:
        d = requests.get("https://stat.ripe.net/data/prefix-overview/data.json",
                         params={"resource": ip}, headers=UA, timeout=30).json()["data"]
        asns = d.get("asns") or []
        res = (asns[0]["asn"], asns[0]["holder"], d.get("resource")) if asns else (None, "", "")
    except Exception:
        res = (None, "", "")
    cache[ip] = res
    return res


def peeringdb_facilities(asn, cache={}):
    if asn in cache:
        return cache[asn]
    hdr = dict(UA)
    if os.environ.get("PEERINGDB_API_KEY"):
        hdr["Authorization"] = "Api-Key " + os.environ["PEERINGDB_API_KEY"]
    out = []
    try:
        time.sleep(SLEEP)
        nets = requests.get("https://www.peeringdb.com/api/net", params={"asn": asn}, headers=hdr, timeout=30).json()["data"]
        if nets:
            time.sleep(SLEEP)
            nf = requests.get("https://www.peeringdb.com/api/netfac", params={"net_id": nets[0]["id"]}, headers=hdr, timeout=60).json()["data"]
            out = [(r["fac_id"], r.get("name", ""), r.get("city", ""), r.get("country", "")) for r in nf]
    except Exception as e:
        print("PeeringDB failed for AS", asn, e)
    cache[asn] = out
    return out


def main(inp, outdir):
    os.makedirs(outdir, exist_ok=True)
    companies = list(csv.DictReader(open(inp, encoding="utf-8")))
    nets = load_cloud_ranges()
    today = time.strftime("%Y-%m-%d")
    dns_rows, edges, asn_seen = [], [], set()

    for c in companies:
        dom = c["domain"].strip()
        for host, service in ((f"www.{dom}", "website"), (dom, "email")):
            if service == "website":
                chain = cname_chain(host)
                ips, _ = resolve(host, "A")
                dns_rows.append([c["company_id"], host, "A", ";".join(ips), " -> ".join(chain)])
                prov = next((m for m in (match_pattern(h) for h in chain) if m), None)
                if prov:
                    edges.append([c["company_id"], prov[0], prov[1], prov[2], service, "CNAME " + " -> ".join(chain), "", "", today, "high"])
                for ip in ips:
                    cl = cloud_lookup(ip, nets)
                    asn, holder, prefix = ip_to_asn(ip)
                    if cl and not prov:
                        edges.append([c["company_id"], cl[0], f"region:{cl[1]}", "cloud_customer", service, f"{ip} in {cl[0]} {cl[1]} {cl[2]}", asn, holder, today, "high" if cl[1] != "GLOBAL" else "medium"])
                    elif not prov:
                        name = ASN_MAP.get(asn, holder)
                        rel = "cdn_customer" if asn in (13335, 20940, 16625, 54113) else "hosting_customer"
                        edges.append([c["company_id"], name, f"AS{asn}", rel, service, f"{ip} {prefix}", asn, holder, today, "medium"])
                        if asn and asn not in ASN_MAP:
                            asn_seen.add(asn)
                    break  # 每个主机只取第一个 IP，避免重复
            else:
                mx, _ = resolve(host, "MX")
                txt, _ = resolve(host, "TXT")
                dns_rows.append([c["company_id"], host, "MX", ";".join(mx), ""])
                dns_rows.append([c["company_id"], host, "TXT", ";".join(t for t in txt if "spf" in t.lower()), ""])
                for rec in mx:
                    mxhost = rec.split()[-1]
                    m = match_pattern(mxhost)
                    if m:
                        edges.append([c["company_id"], m[0], m[1], m[2], "email", "MX " + mxhost, "", "", today, "high"])
                        break
                else:
                    if mx:
                        edges.append([c["company_id"], "self_or_unknown", "", "self_hosted", "email", "MX " + mx[0], "", "", today, "low"])

    with open(os.path.join(outdir, "dns_records.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f); w.writerow(["company_id", "host", "type", "records", "cname_chain"]); w.writerows(dns_rows)
    with open(os.path.join(outdir, "dc_dependency_auto.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["company_id", "provider", "location_or_class", "relation_type", "service", "evidence", "asn", "asn_holder", "observed_date", "confidence"])
        w.writerows(edges)
    with open(os.path.join(outdir, "asn_facilities.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f); w.writerow(["asn", "peeringdb_fac_id", "facility", "city", "country"])
        for asn in sorted(asn_seen):
            for fac in peeringdb_facilities(asn):
                w.writerow([asn, *fac])
    print(f"done: {len(companies)} companies, {len(edges)} edges -> {outdir}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "out")
