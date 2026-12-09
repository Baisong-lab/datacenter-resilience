# 原始快照来源（获取于 2026-12-07）
| 文件 | 来源 | 版本/日期 | 许可 |
| --- | --- | --- | --- |
| atlas_datacenters*.json | github.com/Ringmast4r/Global-Data-Center-Map | 7c1c6f3 2026-09-16 | 署名 |
| peeringdb_fac.json | PeeringDB /api/fac 快照，经 github.com/Longquan-Li/global-dc-master | dbd5dcd 2026-11-01 | PeeringDB AUP（研究用途） |
| compute_atlas.json | Compute Atlas（美国），经 global-dc-master | 同上 | CC BY 4.0 |
| japan_dc_watch.json | Japan Data Center Watch，经 global-dc-master | 同上 | 署名/研究用途 |
| osm_*.json | OpenStreetMap telecom=data_center 等要素（Overpass），经 global-dc-master | 同上 | ODbL |
| overture_buildings_2026-11-18/ | Overture Maps buildings 主题，s3://overturemaps-us-west-2/release/2026-11-18.0/theme=buildings/type=building/（匿名读取）；只保留设施点 65 米内的 15.3 万栋轮廓（id、class、高度、层数、轮廓来源、WKB 几何），见 META.json | 2026-11-18.0，2026-12-08 获取 | ODbL 1.0（© Overture Maps Foundation、OpenStreetMap contributors 等） |
| geocode_2026-12-08/ | 地址地理编码：geocode_candidates.csv（build.py 8g 步导出的 10,495 个查询串）与 geocode_results.csv（结果）。美国用 US Census Geocoder 批量接口（Public_AR_Current），其他国家及 Census 未匹配的用 Nominatim（nominatim.openstreetmap.org，单线程 1.1 秒/次）；nominatim_log.txt 为运行日志 | 2026-12-08，scripts/geocode.py 在用户电脑运行，Census 匹配 3,740/4,633，Nominatim 匹配 4,685/6,755 | Census：公有领域；Nominatim 结果：ODbL 1.0（© OpenStreetMap contributors） |
| tedngai_ai_campuses.csv | github.com/tedngai/datacenter-efficiency-study | aa7f5f0 2026-11-08 | 见仓库 |
| philippemiron.json | github.com/philippemiron/datacenters | fd205a0 2026-10-13 | 见仓库 LICENSE |
| zer0_datacenters.json, countries.geojson | github.com/Zer0codestuff/datacenter-map | 04a6275 2026-10-01 | 见仓库 |
| china_scidata_poi_2024.csv | Science Data Bank doi:10.57760/sciencedb.32970 V4（Yang, Zhou, Niu 2026，《2024 年中国大型数据中心空间分布及环境属性数据集》）中 Dataset.zip 内 `POI records data/china_datacenter_POI.csv` | 2026-12-07，经用户内置浏览器按 HTTP Range 仅解压此 129 KB 文件（整包 85 GB）；1,005 行，校验一致 | CC BY 4.0，使用须引用原文 |
| china_scidata_poi_2024_climate.csv | 同上数据集 `POI records data/china_datacenter_POI.csv` 的完整原文件（https://doi.org/10.57760/sciencedb.32970）：与 china_scidata_poi_2024.csv 同 1,004 个 Object-ID、坐标完全一致，另含 temp_C、precip_mm、elevation_m、climate_zone_CN 及原始类型写法 | 2026-12-08 由用户放入 E 盘 data 文件夹（另有同内容 .xlsx），129,480 字节 | CC BY 4.0，使用须引用原文 |
| peeringdb_gb_de_2026-12-07/ | PeeringDB API（fac、netfac、net、org、ixfac、ix；country=GB,DE），经用户内置浏览器获取后在浏览器内聚合：每设施在场网络数、按 info_scope/info_type/组织国家计数、IXP id；ix.txt 为 IXP 名称与城市 | 2026-12-07 | PeeringDB AUP（允许研究使用，需注明来源） |
| datacenters_rs_2026-12-07/world.json | Data Centers World Map（map.datacente.rs，DCWMap/ColoResearch）地图公开接口 `/api/geo/world`，GeoJSON，6,421 个设施 | 2026-12-07，经用户电脑单次请求下载（未逐个抓取设施页面），3,095,459 字节 | **条款无法核实**：站点 robots.txt 不存在（404），注册页引用的条款链接 coloresearch.com/terms-of-service 跳回地图首页，网页存档不可访问；属商业机构整理的数据库。用户 2026-12-07 决定采集并自行承担法律风险。使用前建议向 DCWMap 申请书面许可 |
| service_2026-12-07/peeringdb/ | PeeringDB API 全量 fac、org、net、ix、ixfac、netfac（depth=0），每对象一次请求 | 2026-12-07，经远程控制在用户电脑下载 | PeeringDB AUP（允许研究使用，需注明来源） |
| service_2026-12-07/caida/ | CAIDA AS Organizations 20261201（as-org2info.jsonl） | 2026-12-01 版 | CAIDA AUP（学术研究） |
| service_2026-12-07/ip2asn/ | iptoasn.com ip2asn-v4 | 2026-12-07 | PDDL |
| service_2026-12-07/cloud/ | AWS ip-ranges.json、Google Cloud cloud.json、Azure Service Tags、Oracle public_ip_ranges.json、Cloudflare ips-v4（官方公布） | 2026-12-07 | 官方公开 |
| service_2026-12-07/wikidata/ | Wikidata SPARQL：有交易所上市(P414)或员工≥1000(P1128)、有官网(P856)的企业及行业(P452)、国家 | 2026-12-07（查询服务限流中，重试后成功） | CC0 |
| service_2026-12-07/dns/ | 对 18,036 个 Wikidata 企业官网域名的 www A/CNAME、根域 A、MX 查询结果 | 2026-12-07，用户电脑本地 DNS | 自行观测 |
| cloud_onramps_2026-12-08/google_interconnect_colo.csv | Google Cloud 文档 “All colocation facilities”（docs.cloud.google.com/network-connectivity/docs/interconnect/concepts/choosing-colocation-facilities）表格：都市区、位置代码、设施名、PeeringDB 设施编号、低延迟区域；每栋楼保留一行（zone1/zone2 合并） | 2026-12-08，经用户内置浏览器读取页面表格后转录，161 个设施 | 官方公开文档 |
| cloud_onramps_2026-12-08/aws_directconnect_locations.csv | AWS Direct Connect 站点页（aws.amazon.com/directconnect/locations/，按浏览器语言显示中文版）：站点名、城市、国家、关联区域、“也可以从以下位置访问” | 2026-12-08，经用户内置浏览器读取后转录为英文城市名，区域名对应为区域代码，152 行 | 官方公开文档 |
| cloud_onramps_2026-12-08/azure_expressroute_locations_providers.md | Azure ExpressRoute “Locations and connectivity providers” 文档原文（github.com/MicrosoftDocs/azure-docs articles/expressroute/expressroute-locations-providers.md，ms.date 09/16/2026），含商业云、美国政府云、中国区 | 2026-12-08 云端直接下载 | CC BY 4.0（MicrosoftDocs 文档内容） |
| cloud_onramps_2026-12-08/epoch_ai_data_centers_subset.psv | Epoch AI Frontier Data Centers（epoch.ai/data/data_centers/data_centers.csv）中 Name、Current power (MW)、Owner、Users、Project、Country、Address 七列，竖线分隔 | 2026-12-08，经用户内置浏览器读取 CSV 后转录，101 个园区 | CC BY 4.0，使用须注明 Epoch AI |
| osm_extract_2026-09/ | 用户提供的“世界数据中心数据集2.zip”：OpenStreetMap 数据中心要素导出（data_centers.csv 4,802 条，含楼层、高度、建成日期、运营商 Wikidata、facility_kind；country_summary.csv；reported_totals.csv = Data Center Map 各国总数，经 Visual Capitalist 2026-02/03）。data_centers_clean.csv 为 scripts/osm_extract_clean.py 清洗结果（keep、keep_reason 列） | OSM 最后编辑 2026-09-13；2026-12-09 用户提供 | ODbL 1.0（© OpenStreetMap contributors）；reported_totals 为二手引用 |
| opengridworks_2026-12-09/ | opengridworks.com（Merit Order Energy, LLC）地图数据中心图层：ogw_ornaq_europe（ORNAQ 欧洲数据中心 1,093，datacenters_ornaq.v2026-11-25c）、ogw_epoch（Epoch AI Data Centers 96，v2026-11-25）、ogw_megaprojects（OpenGridWorks Megaprojects 349，只有坐标，v2026-05-04c）。经用户内置浏览器读取地图已加载的图层要素后导出为 CSV（方法同 scripts/ogw_export_snippet.js） | 2026-12-09 | 站点条款默认禁止自动抓取与再分发；**用户已获书面许可**（2026-12-09 确认许可覆盖自动收集与放入公开仓库）。Epoch 部分另为 CC BY 4.0；ORNAQ 坐标注明 © OpenStreetMap contributors (ODbL) |
| osm_power_2026-11-18/ | OpenStreetMap 电力要素 power=substation、power=line、power=cable、power=plant，经 Overture Maps base 主题 infrastructure 类型（s3://overturemaps-us-west-2/release/2026-11-18.0/theme=base/type=infrastructure/，subtype=power，匿名读取）；列 id、class、name、osm_id、tags（原始 OSM 标签 JSON）、WKB 几何。不经 opengridworks 等二次转载 | Overture 2026-11-18.0，2026-12-09 获取；变电站 885,090、线路/电缆 1,376,194 段、电厂 154,402 | ODbL 1.0（© OpenStreetMap contributors） |
