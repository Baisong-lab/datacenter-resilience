# 进展记录

## 2026-12-09（12月9日进度）
- **市场级 IT 容量（城市/集群）**：转录 CBRE、Cushman & Wakefield 公开报告和爱尔兰/德国/新加坡官方统计的 62 个市场 MW（运营/在建/规划，223 行，每行标口径和时点，`raw/market_capacity_2026-12-09/`）。新增 `scripts/market_capacity.py`：设施→市场映射、市场总量扣除已知值后按面积估算占比分摊（新列 `it_capacity_mkt_*`，置信度低，不覆盖来源值），容量覆盖 46.0% → 55.6%。核对表 `output/market/market_capacity_check.csv` 显示 22 个市场的单栋已知值之和超过市场总量（园区满建/总电力/重复收录），面积估算总体偏高约 1.5 倍。
- **补全 IT 容量 MW**：新增德国联邦数据中心能效登记（323 座，IT 额定接入功率 + PUE，官方来源）和运营商官方披露 81 条（Iron Mountain 季报、NEXTDC、Scala、Vantage/STACK、Virtus），`build.py` 8i 步合并，口径更好时覆盖旧值（267 处）。每个容量值新增口径归一、范围、年份、置信度四列，并修好一直为空的 `capacity_source`。来源值覆盖 15.2% → 15.7%（明确 IT 负载 710 → 832）。新增 `scripts/capacity_estimate.py` 按面积估算 IT 负载（单列、置信度低、带 P25–P75 区间），含估算后覆盖 46.0%。已有设施编号不变，新增 14 条德国登记设施。
- **补全设施→企业→行业依赖（两层方案）**：第一层对 15,727 个重点企业域名查子域名 DNS、用 RIPE IPmap 定位服务器城市、检索 SEC 10-K 中的云/托管商披露，并人工核对 11 家交易所撮合/核心机房；第二层用 ILO 就业 × OECD 企业云使用率把 21,111 个运营设施的容量按国家×行业分配。依赖表每条边新增 `evidence_layer`（实测/半实测/推算）。有企业依赖的设施 27.8% → 29.9%，含非电信/IT 企业 13.6% → 15.9%。新增企业→地区依赖表 `company_region_dependency.csv`：精确不到楼的记到城市/云区域/州/国家，能定位到国家以下的非电信/IT 企业 1,245 → 4,136 家。新增脚本 `layer1_measured.py`、`sector_allocation.py`、`fetch_layer1_layer2.py`，输出 `output/service/sector_allocation/`。
- **电网关联（变电站/输电线）**：从 OSM（经 Overture 官方发布）取全球变电站 88.5 万、输电线 137.6 万段，新增 `scripts/grid_links.py`，给 21,006 个有坐标设施推定接入变电站并分级（高 4,258、中 12,304、低 4,390、无 54），找出共用同一变电站的设施群 3,025 个（覆盖 10,703 设施）。**这是空间推断，不是电网公司公布的供电关系**，依据和距离逐条写在 `output/grid/facility_grid_link.csv`。
- **评估三个新来源**：OSM 导出压缩包（有用）、Book1.xlsx（只有国家级汇总，不并入）、opengridworks.com（用户已获书面许可）。评估见 `global_dc/source_scan_2026-12-09/`。
- **OSM 2026-09 导出**：925 个新 OSM 编号清洗后保留 817（新增脚本 `scripts/osm_extract_clean.py`），`build.py` 2b 步合并；新增楼层、高度、建成日期、OSM 类别、运营商 Wikidata 列。
- **OpenGridWorks 数据中心图层**：ORNAQ 欧洲数据中心 1,093、Epoch AI 园区 96、Megaprojects 349（`raw/opengridworks_2026-12-09/`），`build.py` 8h 步合并。
- 主表 22,098 → 23,217；PUE 94 → 517；明确 IT 负载 MW 139 → 710，任意口径 MW 2,681 → 3,521；面积 4,233 → 4,704。重跑了面积估算、服务关系、覆盖范围和审核数据。

## 2026-12-08（12月8日进度）
- **补全坐标（地址地理编码）**：对 10,495 个“有地址、无坐标或只有城市中心点”的地址做地理编码（美国用 US Census 批量接口，其他国家用 Nominatim，在用户电脑运行，新增脚本 `global_dc/scripts/geocode.py`，结果在 `raw/geocode_2026-12-08/`），`build.py` 新增 8g 步回填。坐标覆盖率 66.1% → 90.0%（19,888 条有坐标，其中门牌级地址编码 2,385 条）。编码后能比对的记录多了，去重多合并 1,076 条，设施总数 23,174 → 22,098；待人工审核的疑似重复对 2,583 → 4,330（审核网页已更新）。
- 修正 ATLAS 新加坡记录纬度符号写反（21 条）。
- 编码后重跑了面积估算（补上 8,010 条，含估算的面积覆盖率 55.4%）、服务关系（有企业依赖的设施 29.0%）和覆盖范围表。
- **建筑面积估算**：新增 `global_dc/scripts/building_footprints.py`，用 Overture 建筑轮廓给有点坐标、无面积的设施估算占地面积，补上 6,095 条（高 2,792、中 1,372、低 1,931），面积覆盖率 18.3% → 44.6%。结果见 `output/facility_building_footprint.csv`，新增列 `building_area_est_*`，不覆盖已有面积。
- **云和 AI 客户关系**：用 AWS Direct Connect、Azure ExpressRoute、Google Cloud Interconnect 的官方接入点清单（共 446 个站点，匹配 421 个），以及 Epoch AI 前沿 AI 园区的使用者字段（101 个园区，匹配 89 个），给依赖表新增“云厂商在该楼有专线接入点”和“AI 公司使用该园区”两类直接关系。有企业依赖的设施从 25.9% 升到 27.4%（+344 个），新增脚本 `global_dc/scripts/cloud_onramps.py`，匹配表见 `global_dc/output/service/cloud_onramp_facility.csv`、`ai_campus_facility.csv`。Oracle 不公开楼级清单，未纳入。
- **Data Center Map 爬虫**：新增 `global_dc/scripts/dcm_scraper.py`（用户本机运行；遵守 robots.txt、单线程低频、断点续爬、遇访问控制即停）与运行说明 `DCM_SCRAPER.md`；`build.py` 新增 8f 步，读取 `raw/datacentermap_*/dcm_facilities.csv` 合并。
- 爬虫新增多人分工：`--part N/M` 按网址哈希分份、`--country usa/<州>`、`countries` 子命令；说明里加了协作步骤。
- `build.py` 同步为项目文件夹最新版（含中国 SciData 气候字段、中国候选对复核）。

## 2026-12-07
- **全球设施表**：合并 11 个来源，得到 23,174 个设施，覆盖 189 个国家/地区。
- **跨来源去重**：完成自动去重，另有 2,416 对疑似重复待人工审核（审核网页见 `global_dc/review/`）。
- **转租关系表**：建立设施—运营商链条表（业主 → 托管商 → 转租商 → 租户），见 `global_dc/output/facility_operator_relations.csv`。
- **服务覆盖范围**：从英德试点推广到全球（`global_dc/output/facility_coverage*`）。
- **企业依赖表 v0.1**：约 20.3 万条“数据中心 → 企业”边，涉及 34,512 家企业，已映射到 ICIO 行业（`global_dc/output/service/`）。
- **英德跨境发现**：在德国数据中心出现的网络中，外国网络占 42%；英国为 35%。
