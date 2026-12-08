# -*- coding: utf-8 -*-
"""离线测试：用本地 HTTP 服务模拟站点（robots、sitemap、设施页），验证 sitemap→crawl→parse 全流程。
页面 JSON 取自 2026-12-08 真实页面的 __NEXT_DATA__（已截短）。运行：python tests/test_dcm_scraper.py"""
import csv, gzip, http.server, json, os, shutil, sys, tempfile, threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import dcm_scraper as S

FX = os.path.join(HERE, "dcm_fixtures")
PAGES = {
    "/usa/virginia/manassas/10050-brickyard-wy-iad50/": "iad50.json",
    "/usa/virginia/ashburn/equinix-dc11/": "dc11.json",
    "/usa/virginia/ashburn/equinix-dc11/ecosystem/": "dc11_ecosystem.json",
    "/united-kingdom/london/global-switch-london1/": "gs_london1.json",
    "/united-kingdom/london/global-switch-london-campus/": "gs_london_campus.json",
}
ROBOTS = "User-agent: *\nDisallow: /ui/\nDisallow: /api/\nDisallow: /visit/\nDisallow: /as/\nDisallow: /legal/\n\nUser-agent: CCBot\nDisallow: /\n"
hits = []


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        hits.append((self.path, self.headers.get("User-Agent")))
        base = f"http://127.0.0.1:{self.server.server_port}"
        if self.path == "/robots.txt":
            return self.send(ROBOTS, "text/plain")
        if self.path == "/sitemap.xml":
            return self.send(f"<sitemapindex><sitemap><loc>{base}/sitemap/dcs_1.xml</loc></sitemap>"
                             f"<sitemap><loc>{base}/sitemap/blog.xml</loc></sitemap></sitemapindex>", "application/xml")
        if self.path == "/sitemap/dcs_1.xml":
            locs = [p for p in PAGES if not p.endswith("/ecosystem/")] + ["/usa/x/y/gone/", "/ui/private/"]
            return self.send("<urlset>" + "".join(f"<url><loc>{base}{p}</loc></url>" for p in locs) + "</urlset>", "application/xml")
        if self.path in PAGES:
            pp = json.load(open(os.path.join(FX, PAGES[self.path])))
            nd = json.dumps({"props": {"pageProps": {**pp, "cookies": {"e_geoCountry": "SG"}}}, "page": "/datacenters/profile"})
            return self.send(f'<html><body><div id="__next"></div><script id="__NEXT_DATA__" type="application/json">{nd}</script></body></html>', "text/html")
        self.send_response(404); self.end_headers()

    def send(self, body, ctype):
        b = body.encode()
        self.send_response(200); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(b))); self.end_headers()
        self.wfile.write(b)


def run(argv):
    sys.argv = ["dcm_scraper.py"] + argv
    S.main()


def main():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    S.BASE = f"http://127.0.0.1:{srv.server_port}"
    S.Fetcher._wait = lambda self: None  # 测试里不等待
    out = tempfile.mkdtemp()
    try:
        run(["--out", out, "sitemap"])
        urls = open(os.path.join(out, "urls.txt")).read().split()
        assert len(urls) == 6, urls
        run(["--out", out, "--delay", "5", "crawl", "--ecosystem"])
        paths = [p for p, _ in hits]
        assert "/ui/private/" not in paths, "robots 禁止的路径被请求了"
        assert "/usa/virginia/ashburn/equinix-dc11/ecosystem/" in paths
        assert all(ua == S.UA for _, ua in hits)
        n_before = len(hits)
        run(["--out", out, "crawl", "--ecosystem"])  # 断点续爬：已缓存和已知 404 的都不再请求
        again = [p for p, _ in hits[n_before:]]
        assert set(again) == {"/robots.txt"}, again
        cached = load = S.load_page(S.cache_path(out, S.BASE + "/united-kingdom/london/global-switch-london1/"))
        assert "cookies" not in cached
        run(["--out", out, "parse"])
        fac = {r["dcm_id"]: r for r in csv.DictReader(open(os.path.join(out, "dcm_facilities.csv"), encoding="utf-8-sig"))}
        assert len(fac) == 4, fac.keys()
        g = fac["1578"]
        assert g["operator"] == "Global Switch" and g["it_capacity_mw"] == "18.0" and g["pue"] == "1.3"
        assert g["building_area_m2"] == "23439.0" and g["status"] == "运营中" and g["year_operational"] == "1999"
        i = fac["18887"]
        assert i["status"] == "在建" and abs(float(i["building_area_m2"]) - 802135 * 0.09290304) < 1 and i["parent_name"]
        assert fac["4833"]["whitespace_m2"] and fac["4833"]["building_area_type"].startswith("白空间")
        eco = list(csv.DictReader(open(os.path.join(out, "dcm_ecosystem.csv"), encoding="utf-8-sig")))
        assert {e["company"] for e in eco} == {"PacketHarbor", "Google"} and eco[0]["dcm_id"] == "4833"
        rel = list(csv.DictReader(open(os.path.join(out, "dcm_relations.csv"), encoding="utf-8-sig")))
        assert len([r for r in rel if r["relation"] == "campus_child"]) == 3
        print("\n全部测试通过。请求序列：", [p for p, _ in hits])
        for r in fac.values():
            print({k: r[k] for k in ("dcm_id", "name", "operator", "status", "it_capacity_mw", "building_area_m2", "pue", "lat", "lon")})
    finally:
        srv.shutdown()
        shutil.rmtree(out)


if __name__ == "__main__":
    main()
