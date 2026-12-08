# Data Center Map 爬虫使用说明

`dcm_scraper.py` 抓取 datacentermap.com 不登录就能看到的设施页面，整理成 CSV，再由 `build.py` 合并进全球设施表。
**用户在自己电脑上运行，条款与法律风险由用户自己承担。**

## 它怎么工作

- 设施页的 HTML 里内嵌了一段公开 JSON（`<script id="__NEXT_DATA__">`），页面上显示的名称、运营商、地址、坐标、状态、MW、面积、PUE 等信息都在里面。脚本只读这段 JSON，不解析版面。
- URL 清单来自站点公开的 `sitemap.xml`（`sitemap/dcs_1.xml` 到 `dcs_16.xml`，2026-12-08 共约 1.6 万个设施页）。
- 2026-12-08 查看的 robots.txt：对普通爬虫只禁止 `/ui/`、`/api/`、`/visit/`、`/as/`、`/legal/`，设施页和 `/ecosystem/` 页允许抓取；没有给通用爬虫设 Crawl-delay。

## 约束（代码里已写死）

| 约束 | 做法 |
|---|---|
| robots.txt | 开始前下载并解析，每个 URL 抓之前检查，不允许的直接跳过；robots 若设置了更长的 Crawl-delay，以它为准 |
| 低频 | 单线程，默认每请求间隔 6 秒（随机放大到 6–8.4 秒），`--delay` 不允许低于 3 秒 |
| 不绕过访问控制 | 不登录、不带 cookie；遇到 401/403、跳转到登录页、验证码/人机校验页，立即停止 |
| 出错退避 | 429/5xx 按 Retry-After 或指数退避重试；连续 5 个 URL 失败就停止 |
| 断点续爬 | 每页抓完立刻写入 `cache/pages/…json.gz`（原子写入）；重跑同一命令自动跳过已缓存页和已知 404 页 |
| User-Agent | `dc-research-crawler/0.1 (academic research; low-rate)`，不含个人信息 |

## 运行步骤（Windows / macOS 都行，只需 Python 3.8+，无第三方依赖）

```bash
cd "E:\NUS\NUS2026\科研记录\datacenter resilience\data\global_dc\scripts"
python dcm_scraper.py sitemap                                   # 1. 生成 urls.txt（约 17 次请求，2 分钟）
python dcm_scraper.py crawl --country united-kingdom --limit 20 # 2. 先试跑 20 页
python dcm_scraper.py parse                                     # 3. 生成 CSV，打开 dcm_data/dcm_facilities.csv 检查
python dcm_scraper.py crawl                                     # 4. 全量，约 1.6 万页 × 7 秒 ≈ 31 小时
python dcm_scraper.py crawl --ecosystem                         #    可选：再抓有服务商的设施的 ecosystem 页
python dcm_scraper.py parse
```

- 全量可以分多次跑：随时 Ctrl+C，下次运行同一命令接着抓。也可以按国家分批：`--country usa`、`--country germany,france`（国家写法与网址第一段一致，如 `united-kingdom`、`the-netherlands`）。
- `--ecosystem` 会给“有网络/服务商/云/IXP”的设施多抓一页，总请求数会相应增加（取决于有多少设施列出了服务商）。这一页是“设施 → 驻场企业”的直接来源，对服务关系分析最有用。
- 电脑休眠会中断，重跑即可续上。
- 跑之前可以先运行离线测试：`python tests/test_dcm_scraper.py`（本地模拟站点，不联网）。

## 多人协作爬取

全站约 1.6 万个设施页，一个人按 7 秒一页要跑约 31 小时。分给几个人同时跑，每人只抓自己那一份：

1. 下载脚本：<https://raw.githubusercontent.com/Baisong-lab/datacenter-resilience/main/global_dc/scripts/dcm_scraper.py>（右键另存为），或下载整个仓库 <https://github.com/Baisong-lab/datacenter-resilience/archive/refs/heads/main.zip>。
2. 先说好一共几个人（M）、自己是第几号（N），然后：
   ```bash
   python dcm_scraper.py sitemap
   python dcm_scraper.py crawl --part N/M --limit 20   # 试跑
   python dcm_scraper.py crawl --part N/M --ecosystem   # 正式跑，可随时中断、重跑续上
   python dcm_scraper.py parse
   ```
   `--part` 按网址哈希分份，各份互不重叠，和谁先下载 sitemap 无关。6 个人时每人约 2,650 页，约 5 小时（加 `--ecosystem` 会更久）。
3. 想按地区分工也可以用 `--country`，例如 `--country germany,france` 或 `--country usa/virginia,usa/texas`。`python dcm_scraper.py countries` 会列出各国家和美国各州的页数（2026-12-08：美国 6,587，其中弗吉尼亚 939、得州 781；英国 731，德国 645，中国 537）。
4. 跑完把整个 `dcm_data` 文件夹压缩发回给项目负责人。`cache/` 里是原始数据，合并时会重新 `parse`，所以请连同 `cache/` 一起发。

请不要调低 `--delay`，也不要同一个人开多个窗口并行跑：几个人分开跑时，每个人仍然各自限速。

## 输出

默认在 `./dcm_data/`：

| 文件 | 内容 |
|---|---|
| `dcm_facilities.csv` | 设施主表，一行一个页面（含园区页）。字段见下 |
| `dcm_ecosystem.csv` | 设施 → 驻场企业（网络、云、托管商），含服务类型 colo/cloud/net（需 `--ecosystem`） |
| `dcm_relations.csv` | 园区 → 子楼，以及页面给出的业主 owners / 租户 tenants |
| `crawl_log.csv` | 每次请求的时间、URL、HTTP 状态 |
| `not_found.txt` | 404 的 URL（续爬时跳过） |
| `cache/` | 原始 JSON 缓存，`parse` 只读这里，可重复运行 |

`dcm_facilities.csv` 主要字段（与 `global_dc_facilities.csv` 对齐）：

- 名称、运营商：`name`、`operator`、`operator_link`
- 位置：`address`、`address_details`、`postcode`、`city`、`admin1`、`country`、`market`、`lat`、`lon`
- 状态：`status`（由站点 `stage` 推定：2=运营中，1=在建，0=规划中）、`year_operational`
- 容量：`it_capacity_mw`（依次取 mw_live → mw_builtout → mw_referenced，`capacity_type` 写明取的是哪个），以及原始 `mw_*` 各列
- 面积：`building_area_m2`（没有建筑面积时用白空间，`building_area_type` 注明）、`whitespace_m2`、`footprint_building_m2`。页面单位为英制时已按 1 sqft = 0.0929 m² 换算
- 类型：`listing_type`（Facility/Campus）、`capacity_type_dcm`（Colocation/Hyperscale/Enterprise…）、`tags`，以及推定的 `facility_type`
- 能效与冷却：`pue`、`cooling_raw`、`ups_redundancy`、`cooling_redundancy`、`tier_designed`
- 关联：`parent_dcm_id`/`parent_name`（所属园区）、`peeringdb_id`、`provider_site_code`、各类驻场数量 `n_*`
- `meta_json`：页面其余全部规格字段（认证、安保、楼层、承重等）原样保留

## 合并进全球设施表

把 `dcm_facilities.csv` 复制到 `global_dc/raw/datacentermap_<日期>/dcm_facilities.csv`，再运行：

```bash
python scripts/build.py raw output
```

`build.py` 第 8f 步会读取日期最新的一份：跳过有子楼的园区汇总记录，其余按名称/运营商/地址/坐标与已有记录匹配；匹配上的只补空字段（坐标、MW、面积、状态、PUE、冷却、类型），匹配不上的新增。来源标记为 `DCM:<站内 id>`。

## 已知局限

- 2026-12-08 抽查的页面里，MW 和 PUE 只在部分大型设施页出现，冷却方式基本只有冗余等级（如 N+1），没有风冷/水冷类型。
- `stage` 到状态的对应是根据页面文字与投产年份推断的，未见官方说明。
- 站点若改版（`__NEXT_DATA__` 结构变化），crawl 会提示“页面里没有找到设施 JSON”，需要更新解析代码。
- 测试只在本地模拟站点上跑过，页面 JSON 取自 2026-12-08 的真实页面；云端无法直连该站，首次在本机运行时请先用 `--limit 20` 试跑并检查 CSV。
