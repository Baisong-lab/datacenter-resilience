# 进展记录

## 2026-12-08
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
