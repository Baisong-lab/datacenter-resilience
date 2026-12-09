# 全球数据中心设施级数据集 v0.1（2026-12-07）

## 文件
| 文件 | 内容 |
| --- | --- |
| output/global_dc_facilities.csv | 全部 23,340 条设施（ATLAS 为底表，合并多个公开来源；2026-12-09 并入 Data Center Map 导出表后重跑） |
| output/global_dc_facilities_with_coords.csv | 其中有坐标的 21,135 条 |
| output/geocode_candidates.csv | 需要地理编码的地址查询串（build.py 8g 步导出，scripts/geocode.py 的输入） |
| output/coverage_report.json | 字段覆盖率、合并统计、分布 |
| raw/ | 各来源原始快照，来源与许可见 raw/SOURCES.md |
| scripts/build.py | 可复现的合并脚本：`python -I scripts/build.py raw output [review/dedup_decisions.csv]` |
| review/ | 重复记录人工审核网页及其数据、审核结果（见“人工审核重复记录”） |

## 字段
| 字段 | 含义 |
| --- | --- |
| dc_id | 本数据集 ID |
| name, operator, operator_raw | 名称；标准化运营商（合并别名，如 AWS→Amazon）；原始写法 |
| address, city, admin1, country_iso3 | 地址；国家为 ISO3，缺失时由坐标反查 |
| lat, lon, coord_precision, coord_source | 坐标及精度：建筑轮廓（OSM）/ 建筑级（PeeringDB 等）/ 建筑级（地址编码）/ 近似 / 近似（地址编码）/ 近似（区域）/ 城市中心点 / 未知精度 |
| it_capacity_mw, capacity_type, capacity_source | 来源给出的容量（MW）、原文口径描述、来源及编号 |
| capacity_basis, capacity_scope, capacity_year, capacity_confidence | 容量口径归一（IT 负载 / 总电力 / 电网接入容量 / 规划容量 / 未区分 / 估算）、范围（单栋/单站、园区合计）、数据年份、置信度（高=官方登记或运营商逐站披露；中=第三方数据库；低=估算）。见“IT 容量补全” |
| it_capacity_est_mw, _low_mw, _high_mw, _basis, _method, _confidence | 面积法估算的 IT 负载（仅给没有任何来源值的设施），区间为 P25–P75，置信度一律“低” |
| building_area_m2, building_area_type | 建筑面积：建筑占地（OSM 轮廓）或总建筑面积 |
| land_area_m2 | 用地面积（OSM 地块、Compute Atlas 英亩换算、日本 site area） |
| facility_type, facility_type_basis | 普通数据中心 / 云计算相关 / AI相关，及判断依据 |
| status, status_source | 运营中 / 部分运营 / 在建 / 规划中 / 已取消 / 未知 |
| cooling_type, cooling_raw | 风冷 / 水冷 / 混合冷却 / 液冷，及原文 |
| pue, pue_source | PUE 及来源 |
| climate_temp_c, climate_precip_mm, elevation_m, climate_zone, climate_source | 气候与海拔（目前仅中国 SciData 记录有值） |
| sources | 该记录合并了哪些来源 |

## 已知问题
- 设施类型中“普通数据中心”多为默认值，只有 9% 有明确依据。
- PeeringDB 新增的 2,980 条中包含部分电信机房/交换局，不全是数据中心。
- “运营中”中有一部分是推定（OSM 已测绘或 PeeringDB 在册）。
- 去重基于门牌号、站点代码和 50 米内同运营商，仍可能残留重复或误合并。
- 中国记录 1,719 条（有坐标 1,311 条，建筑级 1,153 条）。其中 954 条来自 SciData 2024 中国大型数据中心 POI（CC BY 4.0，doi:10.57760/sciencedb.32970）：有精确坐标和运营主体类型（`operator_category`），但没有名称和运营商。ATLAS 中约 400 条无坐标的中国记录可能与这些 POI 是同一设施，暂无法去重，中国总数可能偏高。
- 2026-12-08 中国数据补充：用户提供的 `1 china_datacenter_POI.csv` 经核对就是同一 SciData POI 的完整原文件（同 1,004 个 ID、坐标一致，没有新设施），存为 raw/china_scidata_poi_2024_climate.csv。新增字段 `climate_temp_c`（年均气温 ℃）、`climate_precip_mm`（降水，原文单位，量级为日均 mm）、`elevation_m`、`climate_zone`、`climate_source`，995 条中国记录有值。
- 中国重复问题（build.py 8b-CN）：SciData 点没有名称和运营商，无法高置信自动合并；改为生成候选对进入审核网页（共 167 对）：(a) SciData 点与其他来源有坐标记录相距 150 m–1 km 且类型相容（36 对）；(b) 无坐标的中国记录（多为 ATLAS）从地址识别城市，该市类型相容的 SciData 点不超过 3 个时逐一列出（131 对）。另有 303 条无坐标记录所在城市候选太多、37 条识别不出城市，需先把地址地理编码成坐标才能比对。
- 新字段 `operator_category`：目前只有 SciData 中国记录有值（电信运营商、第三方 IDC、互联网企业、企业自用、政府/国企专用等）。

## 地址地理编码（2026-12-08）`raw/geocode_2026-12-08/`
- 目的：给“有地址、无坐标”的设施补坐标（主要是 ATLAS 记录），并把只有城市中心点、但地址里有门牌号的记录升级为门牌级坐标；有了坐标后这些记录才能参与去重比对。
- 流程：`build.py` 第 8g 步（在 8b 去重之前）把候选记录的“地址 + 城市 + 州 + 邮编 + 国家”拼成查询串，写出 `output/geocode_candidates.csv`；
  `python scripts/geocode.py <geocode_candidates.csv> raw/geocode_<日期>` 在能联网的电脑上运行（只用标准库，可中断续跑）：
  美国用 US Census Geocoder 批量接口，其他国家及 Census 未匹配的用 Nominatim（单线程、1.1 秒/次、遇 429/403 即停）；
  结果 `geocode_results.csv` 放在 `raw/geocode_<日期>/`，有多份时按日期叠加。云端容器访问不了这两个接口。
- 回填规则：门牌级 → `建筑级（地址编码）`；街道级 → `近似（地址编码）`；区域级 → `近似（区域）`；城市级 → `城市中心点`。
  原本只有城市中心点的记录，只在得到门牌或街道级结果时才替换。编码点落在别的国家的丢弃（30 条）。`coord_source` 为 `Geocode:Census` 或 `Geocode:Nominatim`。
- 2026-12-08 结果：10,495 个查询串（对应 11,267 条去重前记录），Census 匹配 3,740/4,633（门牌 3,239），Nominatim 匹配 4,685/6,755（门牌 1,758、街道 891、区域 264、城市 1,772）。
  去重后主表 22,098 条（原 23,174 条，多合并 1,076 条），有坐标 19,888 条（66.1% → 90.0%），其中门牌级地址编码 2,385 条；仍无坐标 2,210 条。
- 去重中的权重：编码坐标误差常有几十到上百米，所以只给弱证据（一方是建筑级/轮廓坐标、一方是门牌级编码时，<100 m +1.5，<300 m +0.5，>5 km −3）；
  两方都是编码坐标时距离只是地址的重复证据，不加分。簇冲突检查（>1 km）只看建筑级/轮廓坐标。
- 待审核记录对因此从 2,583 增加到 4,330（网页数据已更新）。
- 顺带修正：ATLAS 中新加坡城市中心点纬度符号写反（-1.3521 → 1.3521），原始文件 74 条、去重后 21 条。
- 局限：Nominatim 对中国、日本、印度等地址的门牌匹配率低，多数只到城市级；中国大陆 OSM 坐标为 WGS84，与部分国内来源（GCJ-02）可能有几百米偏移。

## 跨来源去重（实体匹配，2026-12-07）
- 位置：`scripts/build.py` 第 8b 步。同一国家内按城市、邮编、1 km 网格、运营商+街道分块生成候选对，逐对打分：
  建筑级坐标距离（仅两边都是建筑级/轮廓坐标时使用）、街道+门牌号、邮编、城市、运营商、名称核心词、站点代码（如 LD10、IAD1-A）、
  同一精选来源（OSM / SciData / PeeringDB / Compute Atlas）内部记录扣分。
- 得分 ≥ 5 自动合并；3–5 写入 `output/dedup_review_candidates.csv` 待人工复核；自动合并的记录对在 `output/dedup_auto_merged_pairs.csv`，可抽查。
- 合并后一个簇内不允许出现两个相距 > 1 km 的建筑级坐标、两个不同门牌地址，或同一运营商的不同站点代码。
- 合并粒度是“同一建筑/门牌地址”：同一地址下的托管商、转售商、云租户记录会合并为一条（运营商取信息最全的一条，其余来源保留在 `source_ids`）。
- 新字段：`postcode`、`source_ids`（全部来源记录 id）、`dedup_note`（合并条数与最低匹配分）。
- 各国去重前后数量：`output/dedup_country_counts.json`。

## 人工审核重复记录（审核网页，2026-12-07）
- 网页：https://claude.ai/artifact/G4whtxWBjMgXYt5DccCDZp （私有，仅本人可见；源文件 `review/index.html`，数据 `review/review_pairs.json`）。
- 用法：两条记录并排显示，有差异的字段整行标红、不同的词加红色下划线；右侧小地图标出 A（黑）、B（红）两点并给出直线距离和坐标精度，可点链接在 OpenStreetMap / Google 地图核对。
  按钮或快捷键：D/1 重复，F/2 不同，S/3 跳过，←/→（J/K）翻页，U 撤销，N 写备注。判定后自动跳到下一对未审记录。
  顶部显示进度，可按国家、分数区间、审核状态筛选，按分数或国家排序，按名称/运营商/地址搜索。
- 保存：每次判定立即存到该页面的云端数据库，换设备打开同一链接即可接着审。云端不可用时先暂存本机浏览器，恢复后自动上传。
- 多人协作：所有人写同一个数据库，每人的判定单独一行并署名（不会互相覆盖）。打开某一对后锁定 5 分钟，其他人翻页时自动跳过它。
  同一对两人判定不一致时标为“有分歧”（状态筛选可单独列出），页面所有者或编辑者可以点“裁定为重复/不同”给出最终结论。
  分享方式：在页面右上角 Share 里添加协作者。能写入判定的人：同组织成员且权限为 Contributor 及以上；组织外的人只有以 Editor 身份邮件邀请（菜单里有此选项时）才能写入；Viewer/Commenter 只能看不能判。所有人都要登录 claude.ai。
- 导出：点“导出 CSV”（或“复制 CSV”）得到 `dedup_decisions.csv`，列为
  `pair_key, decision(duplicate/different/skip), final(1=裁定), reviewer, reviewer_id, consensus, note, reviewed_at, score, country_iso3, a_name, a_source_ids, b_name, b_source_ids`，每位审核人的每条判定一行。
  也可以直接让 Claude 从页面数据库读出判定并写成这个文件。
- 生效：把文件放到 `review/dedup_decisions.csv`，重跑 `python -I scripts/build.py raw output`（也可用第三个参数指定其他路径）。build.py 第 8b 步：
  - `duplicate`：强制合并两边记录，不做簇冲突检查（`dedup_note` 会注明“人工判定重复”）；
  - `different`：两边记录永不进入同一簇，自动合并（≥5 分）也会跳过，且不再出现在待复核清单；
  - `skip`：不处理，下次仍在清单里。
  - 同一对有多行时：有 `final=1` 的裁定行就用最新一条裁定；否则全部“重复/不同”判定一致才采用；有分歧且未裁定的对不处理（统计为“分歧未裁定”）。只有一位审核人的旧格式文件照样能用。
  - 每一边按 `source_ids` 中任一 id 找回原记录，所以只要来源快照不变，重跑后判定依然有效；统计写在 coverage_report 的“人工审核：…”几项。
- 待复核清单更新后（例如加入新来源），运行 `python -I scripts/make_review_data.py .` 重新生成 `review/review_pairs.json`，再把它重新发布到网页（让 Claude 做即可）。已有判定按 `pair_key` 保留；记录的 source_ids 变了的对会以新的 `pair_key` 出现，需要重审。
- `output/dedup_review_candidates.csv` 和 `dedup_auto_merged_pairs.csv` 新增首列 `pair_key` = 两边 source_ids（各自用 `;` 连接）排序后以 ` || ` 连接。

## 设施—运营主体关系表（转租路径）`output/facility_operator_relations.csv`
- 设施表按楼合并；被合并的每个列名运营主体都在这张表里各占一行，用 `dc_id` 关联设施表。同一公司的不同写法（如 iomart / iomart Hosting Limited）归为一行，原写法在 `entity_raw`。
- `role` 与 `level`：
  - 0 = 产权方/房东（REIT、地产、基础设施基金）
  - 1 = 建筑运营商（只有一个主体时就是它；云/AI 自建标为“自建运营商（云/AI）”）；前运营商（并购/更名前，`parent_entity` 指向现名）；共同运营/另一运营商（待核：同址出现两个数据中心运营商，可能是分楼、并购或转租）
  - 2 = 托管/转售商、云服务租户、网络/电信租户（PoP）、租户/转售商（未分类，推定）
- `parent_entity` 是上一层主体，`relation_path` 是完整路径，如 `Allied Properties REIT → Digital Realty → IBM`（属于谁 → 谁运营 → 转租/入驻给谁）。
- `basis` 写判定依据（规则类别、并购表或来源优先级），`confidence` 为 高/中/低：
  - 高：已知数据中心运营商且是该楼唯一或优先运营主体，或有多个来源佐证
  - 中：按名称类别（云厂商、电信、托管商、地产）推定的角色，或并购/更名表
  - 低：类别未知，仅因同门牌地址推定为租户；或同址两个运营商需人工核对
- 局限：角色由名称类别和“同门牌地址”推定，不是租约数据；转售商的下游客户不在任何公开来源里，需另行收集（如 PeeringDB 网络-设施关系、DNS/IP 归属）。

## 服务覆盖范围 `output/facility_coverage.csv`
由 `scripts/coverage.py <global_dc 目录> [ALL|GBR,DEU…]` 生成（默认全球；M1–M3 的 PeeringDB 数据目前只有英国、德国），依赖设施表、运营主体关系表和 `raw/peeringdb_gb_de_2026-12-07/`（PeeringDB 2026-12-07 的网络在场聚合与 IXP 列表，经内置浏览器从 PeeringDB API 获取，AUP 允许研究使用）。

每行 = 一个设施 × 一个覆盖地区。字段：
| 字段 | 含义 |
|---|---|
| dc_id / facility_name / operator / country_iso3 / city | 设施信息，与设施表一致 |
| coverage_level | 覆盖层级：全球、洲际/大区、跨境国家、国家、国家/区域（次国家）、多城市互联、城域、以及 M5 的服务层级名称 |
| region_type | 地区类型：global / continent / country / metro / radius / operator_footprint / unknown |
| region_code / region_name | 地区代码（ISO3、大区代码、IXP 所在国）与名称 |
| metric / value / share | 指标名、数值、占该设施在场网络总数的比例（M1、M2） |
| method | 方法代号，见下 |
| basis | 判定依据 |
| confidence | 高 / 中 / 低 |
| source | 数据来源与日期，含 PeeringDB 设施 id |

方法：
- **M1_网络服务地域**：设施内有接入的网络（PeeringDB netfac）按其自报服务地域（info_scope）计数。全球型网络占比高说明该设施服务全球流量；Regional 记为本国。置信度：中（网络自报）。
- **M2_网络来源国**：在场网络所属组织的国家；外国网络比例反映跨境服务/中转作用。置信度：中。
- **M3_IXP**：设施内的互联网交换中心及其覆盖城市（城域互联范围）。置信度：高。
- **M4_云区域**：设施属于云厂商（或有云厂商租户）时，覆盖本国（数据驻留，中）与欧洲大区（低延迟服务，低）。
- **M5_延迟半径**：按设施层级设服务半径（云/AI 1,500 km；互联枢纽 ≥50 个网络或 ≥3 个 IXP：1,000 km；一般托管 300 km；企业/小型 50 km；名称含 edge 50 km），列出半径内的国家及最近边界距离。往返时延按 1 ms/100 km × 1.5 估算。置信度：低（规则推定）。
- **M7_DCWMap**：Data Centers World Map 档案列出的 IXP、在场网络、云接入（on-ramp）、CDN、光纤接入商；名单写在 basis 列，可直接用于下游服务对象分析。置信度：中（数据可能较旧）。
- **M6_运营商市场**：该设施运营商在本数据集中覆盖的国家（不是这个设施本身的客户范围）。置信度：中。

`output/facility_coverage_summary.csv` 每设施一行：PeeringDB 设施 id、在场网络数、IXP 数、全球型网络占比、外国网络占比、服务层级、半径、运营商覆盖国家数、使用到的方法。

局限：一个设施合并了多个 PeeringDB 设施时，网络数为相加（同一网络可能重复计数，视为上限）；PeeringDB 只覆盖有对等互联的设施（英德约 1/5 的设施），其余设施只有 M5/M6 推定值；组织国家缺失的网络未计入 M2。

## Data Centers World Map（map.datacente.rs）合并说明
- 快照：`raw/datacenters_rs_2026-12-07/world.json`（条款无法核实，见 raw/SOURCES.md）。build.py 第 8e 步合并：坐标（被 ≥2 个设施共用的坐标视为城市中心点）、`gross_max_power`（kW，总电力，写入 it_capacity_mw 并标“总电力（非 IT 负载）”）、`m2`（白空间，写入 building_area_m2）、投产日期推定运营状态；来源 id 记为 `DCWMap:<id>`。
- 6,421 个设施中 6,244 个与已有记录匹配（大部分是 ATLAS 已有的同一设施），177 个为新增。

## 服务对象关系（数据中心 → 企业 → 行业，v0.1，2026-12-07）
由 `scripts/service_relations.py <global_dc 目录>` 生成（约 30 秒），依赖 `scripts/sector_map.py`（行业映射规则）、`scripts/cloud_regions.py`（云区域城市表）。
原始数据 `raw/service_2026-12-07/` 由 `scripts/fetch_global_service.py` 在用户电脑上下载（云端访问 PeeringDB/Wikidata 被拦截），来源见 raw/SOURCES.md。

输出 `output/service/`：
| 文件 | 内容 |
| --- | --- |
| dc_dependency.csv | 依赖边：企业 → 设施（沿用剑桥试点字段，并加 company_name、via_node、weight、行业列） |
| company.csv | 企业：PeeringDB 组织（`PDBORG:id`）、Wikidata 企业（`WD:Qid`）、仅有名称的主体（`NAME:标准化名`），含 ISIC Rev.4、ICIO 部门、行业依据与置信度 |
| network_entity.csv | 网络（ASN）→ PeeringDB 组织 → 企业 → ICIO；含 CAIDA as2org 组织名、在场设施数 |
| cloud_region_facility.csv | 云区域节点（如 `CLOUD:Amazon:eu-west-2`）→ 设施表中该云厂商的设施及权重 |
| facility_service_summary.csv | 每设施一行：直接/间接企业数、涉及 ICIO 部门数、非电信/IT 企业数、前 5 部门（按权重） |
| facility_sector_exposure.csv | 设施 × ICIO 部门 × 直接/间接：边数与权重和（投入产出分析的输入） |
| service_coverage_report.json | 覆盖率统计 |

`relation_type`（关系类型）：
- 直接：`network_presence`（PeeringDB netfac：该企业的网络在该设施有接入，置信度高）、`network_presence_dcwmap` / `cloud_onramp_dcwmap` / `cdn_node_dcwmap`（DCWMap 列名，按名称匹配企业，中）、`tenant`（运营主体关系表中的租户，置信度沿用该表）、`operator` / `owner`（运营商、房东；是服务提供方，统计“服务对象”时不计入）。
- 间接（企业官网 DNS 推断，置信度均为低）：
  - `cloud_customer`：www 的 IP 落在 AWS/Azure/Google Cloud/Oracle 官方公布的区域 IP 段 → 云区域 → 该云厂商在区域城市 150 km 内的设施（没有则取该国全部设施），`weight` = 1/设施数，`via_company` = 云厂商。
  - `hosting_customer`：IP 的 ASN（iptoasn）是 PeeringDB 中的托管商/电信网络 → 该组织自己运营的机房（设施表运营商名一致）优先，否则取该 AS 的 PeeringDB 在场设施；优先限企业所在国。
  - `cdn_customer`：CNAME 或 IP 指向 Cloudflare/Akamai/CloudFront/Fastly/Azure Front Door 等 → 该 CDN 在企业所在国的 PeeringDB 设施（源站位置未知，`criticality=edge`）。
  - `saas_customer`：MX 指向 Microsoft 365 / Google Workspace 等 → 该厂商在企业所在国的设施（数据驻留推定）；邮件网关（Proofpoint 等）只记 `via_company`，不落到设施。
  - 未能定位设施时 `dc_id` 为空，只保留 `via_node`。

行业判定顺序（`sector_basis` 写依据，`sector_confidence` 写置信度）：
1. Wikidata 企业的行业（P452）标签 → ISIC（规则见 sector_map.IND）；PeeringDB 组织与 Wikidata 按官网注册域名一致匹配（中），仅名称一致时降为低。
2. PeeringDB 明确类型：NSP、接入 ISP、路由服务器 → J61；教育科研 → P；政府 → O（中）。
3. 名称关键词（银行、保险、大学、医院、政府、能源、媒体、游戏、电信、云/托管等，低）。
4. PeeringDB 缺省类型：Content、Network Services → J62_63；Non-Profit → S（低）。数据中心运营商本身归 J62_63（ISIC 6311）。
ISIC → ICIO 按 2 位大类对应 OECD ICIO 45 部门代码（D、E、K、L、M、N、O、P、Q、R、S、T 用字母码，其余如 C10T12、J62_63）。

v0.1 覆盖率（23,174 个设施）：有任意企业依赖 6,013（25.9%）；直接 4,691（20.2%）；间接 2,531（10.9%）；含非电信/IT 行业企业 2,924（12.6%）。
依赖边 203,256 条，涉及企业 34,512 家，行业已识别 27,014 家（中 19,531、低 7,483）。PeeringDB 5,914 个设施中 5,883 个能对应到设施表。

局限：
- 直接依赖只来自 PeeringDB/DCWMap，几乎都是网络运营商、云/内容商和大学；普通企业很少在 PeeringDB 登记，所以电信（J61）和 IT（J62_63）占绝大多数，其他行业主要来自间接推断。
- 约 68% 的设施（主要是 ATLAS、OSM、Compute Atlas、中国 SciData 来源、多为企业自用或超大规模园区）只有运营商关系，没有任何服务对象。
- DNS 推断只看企业官网和邮件，不代表核心业务系统所在；网站常在 CDN 后面，源站位置未知；云区域到具体楼栋按距离均分权重，不是真实分布。
- 企业样本是 Wikidata 中有官网的上市公司和 ≥1000 员工的企业（17,353 家），偏向大企业和欧美；中国企业的云（阿里云、腾讯云）没有官方带区域的 IP 段，只能按 ASN 落到设施。
- Oracle 等云厂商在设施表中缺少自有设施，部分区域（34/177）无法落到设施。
- 名称关键词分类有误判（如 “Ministry …”、“… Networks” 等），低置信度行业应抽查后再用于投入产出分析。

### 云官方专线接入点与 AI 园区使用者（2026-12-08）
由 `scripts/cloud_onramps.py` 匹配（service_relations.py 运行时自动调用，D5、D6 两步；也可单独 `python -I scripts/cloud_onramps.py .` 只出两张匹配表）。每次按当前设施表重新匹配，build.py 重跑、dc_id 变化后再跑一次 service_relations.py 即可。原始清单在 `raw/cloud_onramps_2026-12-08/`，来源见 raw/SOURCES.md。

| 文件 | 内容 |
| --- | --- |
| cloud_onramp_facility.csv | 官方清单的每个接入站点 → 设施表 dc_id（`relation`=onramp 清单所列楼；onramp_campus = AWS 写明“也可以从以下位置访问”的同园区楼），含匹配方式、置信度、权重 |
| ai_campus_facility.csv | Epoch AI 前沿 AI 园区 → 设施表 dc_id，含 Owner、Users（保留 Epoch 的 #confident/#likely/#speculative 标注）、匹配依据 |

新增 `relation_type`（都算直接依赖）：
- `cloud_onramp_official`：云厂商（AWS、Microsoft、Google，企业 ID 用其 PeeringDB 组织）在该楼有专线接入点，`via_node`=`ONRAMP:厂商:站点名`。置信度：PeeringDB 设施编号一致或“运营商+楼号”一致为高；“运营商+楼名关键词”或“运营商+城市且候选≤3 栋”为中；同城候选 4–12 栋时全部列出、权重均分，置信度低。通用楼号（DC1、Q1 等）必须城市也对上。
- `cloud_onramp_campus`：AWS 同园区可接入的其他楼（只取楼号对上的），中。
- `ai_campus_user`：Epoch Users 字段中的企业使用该园区算力。置信度取 Epoch 标注（confident 高 / likely 中 / speculative 低）与设施匹配置信度中较低者。
- `ai_campus_owner`：Epoch Owner 字段；与 operator 一样属于服务提供方，统计“服务对象”时不计入。
AI 园区匹配：同国家内按门牌号、邮编、城市、园区名关键词、所有者名、名称完全一致/包含打分，只保留最高分（并列时全部保留、权重均分）。

结果：Google 161 个站点匹配 157 个，AWS 152 个匹配 145 个，Azure 133 个匹配 119 个，共落到 616 个设施（高 275、中 171、低 227，按设施计可重复）。Epoch 101 个园区匹配 89 个（120 个设施），未匹配的 12 个多为新建或无地址的园区。
覆盖率变化：有任意企业依赖的设施 6,013 → 6,357（25.9% → 27.4%），有直接依赖 4,691 → 5,092；新增 358 个此前只有运营商关系的设施。
地理编码后重跑（22,098 个设施）：有任意企业依赖 6,403（29.0%），直接 5,065（22.9%），间接 2,594（11.7%），含非电信/IT 行业企业 3,015（13.6%）。

局限：
- Oracle FastConnect 官网只公开“合作伙伴 → 区域”，没有楼级清单，未纳入。
- 设施表仍有未合并的重复楼（如同一栋 Equinix SV5 有两条），这时一个站点会落到两条记录上，权重均分。
- AWS 页面按浏览器语言显示为中文版，区域代码按页面上的区域名对应（如“亚太地区（台北）”→ ap-east-2）。
- 间接依赖设施数比 2026-12-07 版少 15 个（2,531 → 2,516）。去掉本次新增步骤后重跑结果相同，说明与本次改动无关，来自此前设施运营主体关系表的更新。

覆盖范围 M1–M3 已推广到全球：`coverage.py` 优先读取 `raw/peeringdb_global_2026-12-07/`（由 service_relations.py 从 PeeringDB 全量快照生成，格式同英德试点），4,092 个设施有在场网络（M1、M2），1,925 个有 IXP（M3）；英、德结果与试点逐条一致。
图：`viz/service_relations_overview.png`（`viz/make_service_overview.py` 生成）。

## 建筑轮廓估算面积（Overture，2026-12-08）`output/facility_building_footprint.csv`
- 目的：给有点坐标、但没有面积的设施补“建筑占地面积”。脚本 `scripts/building_footprints.py`，在 build.py 之后运行：`fetch`（从 S3 取设施周围 65 米内的建筑轮廓，缓存到 `raw/overture_buildings_2026-11-18/`）→ `match`（写本表）→ `apply`（把估算列并入 `global_dc_facilities*.csv`）。build.py 重跑后只需再跑一次 `apply`；坐标变了的设施不会套用旧匹配。
- 来源：Overture Maps buildings 2026-11-18.0（ODbL；融合 OSM、Microsoft/Google 机器识别轮廓等），云容器可匿名读 S3。
- 匹配规则：候选为设施点 30 米内的轮廓；排除住宅、温室、车库、学校、宗教等类别和面积 < 300 m² 的楼；点在合理轮廓内取该楼，否则取最近的合理轮廓。
- 置信度：高 = 点在轮廓内且坐标为建筑级；中 = 点在轮廓内但坐标精度较低，或 10 米内最近楼；低 = 其余。轮廓 > 15 万 m²（多为园区/仓库合并轮廓）或 ≥3 个设施共用同一栋楼时降一级。
- 新增列（不覆盖已有 `building_area_m2`）：`building_area_est_m2`、`building_area_est_type`（建筑占地（轮廓估算））、`building_area_est_source`（Overture 版本 + 轮廓来源）、`building_area_est_method`（点在轮廓内 / 最近轮廓（N 米））、`building_area_est_confidence`（高/中/低）。
- 结果：可补对象 9,808 条（坐标非城市中心点、无面积），补上 6,095 条（高 2,792、中 1,372、低 1,931）；1,343 条 30 米内只有不合理的楼，2,370 条 30 米内没有轮廓。面积覆盖率 18.3% → 44.6%（只算高/中为 36.2%）。
- 地理编码后重跑（2026-12-08 晚）：重新取了 Overture 轮廓（17,470 个设施点周围 17.8 万栋），补上 8,010 条（高 2,771、中 1,894、低 3,345），面积覆盖率（含估算）55.4%。地址编码坐标不算高精度，所以新增的多为“低”。
- 校验：已有 DCWMap 白空间面积的 810 个设施，轮廓占地/白空间比值在 0.5–5 倍之间的比例：高 66%、中 68%、低 51%（中位数 1.8、1.5、0.9）。比值偏离不一定是匹配错，也可能是多层楼或园区。另有 2,924 个设施本来就是 OSM 轮廓坐标，估算面积与原面积 99% 一致，这只说明程序没错，不能当作准确率。
- 注意：面积是占地面积，不是总建筑面积，也不是白空间；多层楼的机房面积可能大于占地。共用一栋楼的多个设施（如电信楼里的多个机房）面积是整栋楼，`note` 列已标出。低置信度的记录建议只作参考。

## 新来源（2026-12-09）：OSM 2026-09 导出与 OpenGridWorks
- **OSM 2026-09 导出**（`raw/osm_extract_2026-09/`，用户提供）：4,802 条中 3,877 条已在旧 OSM 快照里，只补字段；925 个新编号经 `scripts/osm_extract_clean.py` 清洗（剔除 Akshaya/公共服务中心、培训、商店、机柜等非数据中心，以及无名称无运营商的点），保留 817 个。`build.py` 2b 步合并。新增列：`building_levels`、`height_m`、`osm_start_date`、`osm_facility_kind`、`operator_wikidata`；`osm_facility_kind=hyperscale` 且无其他类型依据的设施标为“云计算相关”。
- **OpenGridWorks**（`raw/opengridworks_2026-12-09/`，用户持书面许可）：`build.py` 8h 步（在 DCWMap 之前，让 IT 负载 MW 优先）。ORNAQ 欧洲数据中心补 IT/总电力 MW（`capacity_type` 注明口径）、PUE、设施/白空间面积、用地、状态、类型；Epoch AI 园区补当前/规划 IT MW、状态，类型标为 AI 相关；Megaprojects 只有坐标，名称记为 “Datacenter Megaproject (OpenGridWorks)”。重新导出可用 `scripts/ogw_export_snippet.js`（在浏览器控制台运行）。
- 用户给的 Book1.xlsx 是国家级汇总（无设施级数据），未并入；评估见 `source_scan_2026-12-09/`。

## 依赖证据分层与补全（两层方案，2026-12-09）

逐个设施查清租户不现实（大多数合同不公开），所以分两层：重点企业尽量“实测”落到设施，其余按国家×行业做统计分配。`dc_dependency.csv` 新增 `evidence_layer` 列：

| evidence_layer | 含义 | 关系类型 |
| --- | --- | --- |
| 实测 | 设施级直接观测、官方清单或公开披露 | network_presence(_dcwmap)、cloud_onramp_*、cdn_node_dcwmap、tenant、operator、owner、ai_campus_*、disclosed_tenant |
| 半实测 | 测得服务器所在城市（RIPE IPmap），再推断到该网络在同城（≤50 km）的设施 | hosting_customer_located |
| 推算 | 只知道托管商/云区域/城市或只有文字提及，具体楼按规则平分 | cloud/hosting/cdn/saas_customer、cloud_customer_subdomain、hosting_customer_subdomain、located_city_candidate、cloud/colo_customer_disclosed |

### 第一层：重点企业（`scripts/layer1_measured.py`，由 service_relations.py 的 D7–D9 调用）
- 重点企业 = Wikidata 企业中关键行业（金融 K、电力燃气 D、供水 E、运输 H、电信 J61、卫生 Q、公共管理 O、教育 P、采矿 B05_06、炼油 C19、制药 C21）全部 + 其他上市公司，共 15,727 个域名（`raw/service_2026-12-09/key_domains.csv`）。
- 原始数据由 `scripts/fetch_layer1_layer2.py` 在用户电脑下载（云端和设备 VM 都连不上这些站点）：
  - D7 子域名 DNS：关键行业查 16 个标签（api/app/online/login/secure/my/portal/mobile/m/pay/payments/ebanking/netbanking/ib/auth/services），上市公司查 7 个；先探测通配符。6,621 个域名有子域名解析。
  - RIPE IPmap（基于 RIPE Atlas 探针时延、众包和反向 DNS 的基础设施 IP 定位）：9,121 个非 CDN 公网 IP，1,043 个有城市级结果，但其中 932 个只靠反向 DNS 命名匹配，会把 mobile./eu./central. 这类主机名误认成 Mobile、Central 等城市，已全部弃用；只用有时延/众包/IXP 依据的 111 个。候选楼 ≤3 栋时置信度“中”，否则“低”。没有自己发起 Atlas traceroute（需要账号和积分）。
  - D8 SEC EDGAR 全文检索：2025-12 至 2026-12 的 10-K 中提到 AWS/Azure/Google Cloud/OCI/Equinix/Digital Realty/CyrusOne 等的申报公司。剔除 IT/电信公司本身和商业抵押贷款证券化信托（数据中心是贷款抵押物，不是用户）。“提及”可能是使用、合作或竞争，置信度一律“低”。云厂商→该厂商在美设施平分；托管商→该运营商在公司总部所在州的设施平分。
  - D9 公开披露（`raw/disclosures_2026-12-09/public_disclosures.csv`，人工核对）：11 家交易所的撮合引擎/核心机房（德交所 Equinix FR2、Euronext Aruba IT3、纳斯达克 Equinix NY11、CME CyrusOne Aurora、Cboe Equinix NY5、NYSE Mahwah、ICE Basildon、LSEG Docklands、HKEX 将军澳、ASX ALC、CSE Equinix TR2），每条带原文和出处。可按同格式继续追加银行、支付、政府云合同。
- 结果（主表 23,231 设施）：有企业依赖的设施 27.8% → 29.9%，含非电信/IT 企业的设施 13.6% → 15.9%。半实测边只有 315 条（52 个设施），说明公开测量能精确到楼的很少，其余仍是推算。

### 企业 → 地区依赖（精确不到楼时记到地区）`output/service/company_region_dependency.csv(.gz)`
每家企业记录它的服务器能确定到的最细地区，`region_level` 标粒度，`evidence_layer` 标实测/半实测/推算，`n_facilities_in_region` 和 `dc_ids_sample` 给该地区内的候选设施：

| region_level | 来源 | 证据分层 |
| --- | --- | --- |
| 楼 | 依赖表中实测边（PeeringDB、DCWMap、专线接入点、AI 园区、公开披露）和只指向 ≤3 栋楼的半实测边 | 实测/半实测 |
| 城市 | IPmap 时延/众包定位到的城市（半实测）；或企业所用托管商/SaaS 在本国的设施都在同一都市圈（≤50 km，推算） | 半实测/推算 |
| 云区域 | 官网或子域名 IP 落在 AWS/Azure/Google/Oracle 官方公布的某区域 IP 段（区域级实测；“global”段不计） | 实测 |
| 州/省 | 10-K 提到托管商，取总部所在州 | 推算 |
| 国家 | 托管商/SaaS 在本国有设施但分布在多个城市；10-K 提到云厂商 | 推算 |

按最细粒度计的企业数：楼 15,023、城市 3,491、云区域 1,984、州 20、国家 4,011。非电信/IT 企业：楼 1,245、城市 1,770、云区域 1,107、州 14、国家 2,301，即能定位到国家以下的非电信/IT 企业从只算楼时的 1,245 家增加到 4,136 家。

### 第二层：国家×行业统计分配（`scripts/sector_allocation.py`，输出 `output/service/sector_allocation/`）
- 份额 = 就业人数（ILOSTAT EMP_TEMP_SEX_ECO_NB_A，ISIC 门类，最近年份）× 企业购买云服务比例（OECD ICT Access and Usage by Businesses 指标 G3_B，≥10 人企业，37 国含欧盟各国；欧盟数据即 Eurostat 企业 ICT 调查），按国家归一化。未调查的国家/门类依次用：本国全行业值×OECD 行业倍数 → 本国全行业 → OECD 汇总，`country_sector_weights.csv` 逐格注明。
- 有第一层非电信/IT 企业的设施做融合：α = min(0.5, n/(n+20))，n 为非电信/IT 企业数。
- 设施容量（`facility_capacity_est.csv`）：主表 MW → 主表 `it_capacity_est_mw`（若有）→ 建筑面积×同类型中位功率密度（普通 1.42、云 3.35、AI 6.15 kW/m²）→ 同类型按面积估算值的中位数；只分配运营中/状态未知的设施（21,111 个）。总量约 229 GW，混有总电力和规划口径，偏大，只宜看相对份额。
- 局限：就业权重会高估农业等劳动密集行业（如印度、中国）；做投入产出分析时建议把就业换成 ICIO 的分国家分行业产出或增加值（脚本里替换 E 即可）。家庭和政府的直接使用（消费互联网）没有单列。
- 全部标为“推算”，不是实际合同。

## 电网关联：推定接入变电站与共用变电站/线路的设施群（2026-12-09）`output/grid/`

> **这是空间推断，不是电网公司公布的真实供电关系。** 全球没有公开的“哪个数据中心由哪个变电站供电”的数据，这里用 OSM 电力要素的位置、电压、名称做推断，并逐条标出依据、距离和置信度。用于断电情景和替代能力分析时，应把“高”当作较可靠的假设，“中/低”只作敏感性分析。

- 原始数据：`raw/osm_power_2026-11-18/`，OpenStreetMap 的 power=substation（88.5 万）、power=line/cable（137.6 万段）、power=plant（15.4 万），通过 Overture Maps base/infrastructure 官方 GeoParquet 取得，原始 OSM 标签（voltage、operator、substation 类型等）原样保存在 `tags` 列。许可 ODbL 1.0，使用须注明 “© OpenStreetMap contributors”。parquet 太大（线路 436 MB）不进 GitHub，用 `python -I scripts/grid_links.py fetch raw/osm_power_2026-11-18` 约 6 分钟可重取。
- 脚本：`scripts/grid_links.py`（`fetch` 取数，`match` 匹配；在 build.py 和 building_footprints.py 之后运行，约 1 分钟）。
- 设施几何：有中/高置信 Overture 建筑轮廓的用轮廓量距离（8,196 个），其余用点。
- 不参与匹配的变电站：substation=minor_distribution（杆上/箱式配变，39.8 万中的大部分）和 traction（铁路牵引）。线路只用 power=line 和 ≥33 kV 的电缆，不含 minor_line（配电线）。

推定规则（从强到弱，命中即停），`link_code` / `link_basis` 记录依据：

| 置信度 | 代码 | 依据 | 设施数 |
| --- | --- | --- | --- |
| 高 | A | 变电站名称/运营商与设施名称/运营商共享专有词（≤2 km，地名、国家名、常见词已剔除），如 “Subestação Ascenty-Jundiaí”、运营商 Meta 的 Flash Substation；或变电站名称含“数据中心”字样（≤300 m） | 310 |
| 高 | B | 变电站紧邻设施（≤300 m，设施坐标为建筑级） | 3,355 |
| 高 | C | ≤500 m 内有用户专用变电站（substation=industrial/customer） | 343 |
| 高 | D | 某条高压线的真终点（不是两段线的拼接点）在设施 200 m 内，取终点 1 km 内变电站；附近没有已标注变电站时只记线路 | 314 |
| 中 | E | 3 km 内：大型（≥20 MW）/云/AI 设施取最近输电级变电站（≥110 kV 或 substation=transmission），其他设施取最近变电站 | 14,343 |
| 低 | F | 只是 20 km 内最近的变电站 | 2,287 |
| 无 | | 20 km 内没有 OSM 变电站 | 54 |

设施坐标为城市中心点/区域近似的一律降为“低”。最终：高 4,258、中 12,304、低 4,390、无 54（共 21,006 个有坐标设施）。推定接入变电站距离中位数 814 m。

输出：
- `facility_grid_link.csv`：每设施一行。`link_*` = 推定接入变电站（OSM 编号、名称、运营商、电压 kV、类型、距离）；`nearest_sub_*`、`nearest_hv_sub_*` = 最近任一/输电级变电站；`nearest_line_*`、`nearest_hv_line_*` = 最近输电线/≥110 kV 线路；`term_line_*` = 终点进园区的线路；`n_sub_10km`、`n_hv_sub_10km` = 10 km 内变电站数（替代能力的粗指标）；`sub_group_id`、`hvline_group_id` = 所属共用群。
- `facility_substation_candidates.csv`：每设施 10 km 内最近 5 个变电站（`is_link` 标出推定那个），用于替代分析。
- `shared_grid_groups.csv`：共用同一推定接入变电站（3,025 群，覆盖 10,703 设施）或同一条最近输电级线路段（≤3 km，2,612 群，10,969 设施）的设施群，只用高/中置信关联。含设施数、高置信数、国家、已知 IT MW 合计、云/AI 设施数、运营商、dc_id 列表。
- `grid_coverage_report.json`：统计。

已知局限：OSM 电网覆盖不均（欧洲、北美较全，部分国家缺电压/运营商：变电站有电压 19.8 万/48.7 万、有运营商 13.9 万）；OSM 线路按“段”存，一条线路常被切成多段，所以“共用线路”群偏小、偏碎；主表里坐标相同的近似点会被归进同一群；没有用地下电缆走向和配电网拓扑。

## IT 容量补全（2026-12-09）
- 目的：提高容量 MW 覆盖。允许不同口径，但每个值都标口径、范围、年份、置信度和来源。
- 新来源（`build.py` 8i 步，在所有来源之后、地理编码与去重之前）：
  - 德国联邦数据中心能效登记 RZReg（`raw/rzreg_de_2026-12-09/`）：323 座 ≥300 kW 数据中心的 IT 额定接入功率（NAL-IT）、总接入功率、PUE。按邮编 + 名称/站点编号 + 运营商匹配，匹配到 357 条记录，新增 14 条；多座登记设施对应同一条园区记录时求和，范围标“园区合计（登记 N 座求和）”。ORNAQ 欧洲数据里约 240 座其实就来自这份登记，现在改标官方来源与“高”置信度。
  - 运营商官方披露（`raw/capacity_disclosures_2026-12-09/`）：Iron Mountain 季报逐站可租赁 IT 容量、NEXTDC、Scala、Vantage/STACK（单园区市场）、Virtus，共 81 条，写入 128 条记录。
  - 官方值在“口径更好或置信度更高”时覆盖原值（共 267 处，例如 Iron Mountain VA-3 原为 Compute Atlas 的 96 MW“未区分”，改为季报的 44 MW 可租赁 IT 容量）。
- 修正：此前 `setf` 写入容量/面积/用地时找的来源列名不对，`capacity_source`、`building_area_source`、`land_area_source` 一直为空，现已填上。
- 去重合并时容量字段整组取口径/置信度最好的成员；主记录的选择按改动前的字段数计算，所以已有 23,217 条的 dc_id、名称、坐标都没有变，新增记录排在最后（DC023218–DC023231）。
- `capacity_basis` 由 `capacity_type` 归一：含“估算”→估算；含“规划/planned/设计”→规划容量；“非 IT/gross”→总电力；“电网/utility/grid”→电网接入容量；“IT 负载/白空间”→IT 负载；其余→未区分。
- 面积法估算 `scripts/capacity_estimate.py`（在 `building_footprints.py apply` 之后运行）：用主表里“IT 负载 + 单栋 + 有面积”的 781 条做样本，按面积类型（建筑占地再分普通/AI，云样本不足并入占地总体）求 IT 功率密度（MW/千 m²）中位数和四分位数，只给没有任何来源值的设施估算。校准表 `output/capacity_estimate_calibration.csv`：占地普通数据中心中位 1.51（P25–P75 0.60–3.06），AI 8.64，白空间 1.95，设施面积 0.50；留一法中位误差约 1.6–2.6 倍。面积超过 25 万 m²（占地）/10 万 m²（白空间）的多为园区或用地边界，不估算。网络节点等租户记录得到的是所在整栋建筑的估算。
- 结果（`output/capacity_coverage.json`）：来源值 3,521 → 3,649（15.7%），其中明确 IT 负载 832（3.6%）、官方高置信度 360；加上面积估算 7,039 条后共 10,691（46.0%）。
- 没做的：美国各州发电机空气许可（弗吉尼亚 DEQ 公开清单不含容量，需逐份读许可 PDF）；Equinix、Digital Realty、NTT 等大型托管商官网不按楼公布 MW；CyrusOne、Aligned、AirTrunk 等官网只给地点或平台总量。若学校图书馆有 451 Research / datacenterHawk 等商业库的学术授权，可显著提高“来源值”覆盖。
- 重跑顺序：build.py → building_footprints.py apply（坐标变了才需要 fetch/match）→ capacity_estimate.py → 其余（service_relations、coverage、grid_links）照旧。

## 市场级 IT 容量（城市/集群，2026-12-09）
- 目的：单栋 MW 公开得少，改用咨询机构和官方按“市场”公布的总量，自上而下补到设施，并用来核对单栋值和面积估算。
- 数据 `raw/market_capacity_2026-12-09/`（说明见该目录 README）：CBRE（北美 H1 2026、全球 Q1 2026、亚太 Q1 2026）、Cushman & Wakefield（全球 2026 前 30 市场、EMEA H2 2025、APAC H1 2026）、爱尔兰 CSO 2025 用电、Bitkom 2025、新加坡 EDB，共 223 行、62 个分摊市场 + 5 个对照口径。每行标口径（含不含超大规模自建、IT 负载/托管库存/用电折算）、时点、置信度。
- 脚本 `scripts/market_capacity.py raw output`（在 capacity_estimate.py 之后运行）：
  1. 按近似地理边界（国家 + 若干圆）把设施归到市场；
  2. 参考总量优先用 C&W 运营 IT 负载（含自建），没有时用 CBRE；
  3. 剩余量 = 总量 − 市场内已知来源值（IT 负载/未区分/估算，总电力按 PUE 折 IT；同值、<5 km、不同来源的记录视为重复只算一次），按面积估算值占比分给没有来源值的设施，无面积的按本市场 P25 占位；
  4. 新列 `market_id`、`market_name`、`market_it_mw`、`market_ref_source`、`it_capacity_mkt_mw`、`it_capacity_mkt_method`、`it_capacity_mkt_confidence`（低）。不覆盖 `it_capacity_mw` 和 `it_capacity_est_*`。
- 核对表 `output/market/market_capacity_check.csv`（每市场：各来源总量、已知值合计（其中明确 IT 负载/未区分）、面积估算合计、覆盖比、缩放系数 = 剩余量/面积估算）、`market_capacity_sources.csv`、`market_report.json`。
- 结果：7,839 个设施落入市场（运营/未知状态 7,186），3,974 个获得分摊值；含来源值 + 面积估算 + 市场分摊的容量覆盖 46.0% → 55.6%。
- 核对发现：
  - 22 个市场的“已知值之和 ≥ 市场总量”（如 Phoenix 3,923 vs 2,341、Johor 2,374 vs 1,110、London 1,489 vs 1,295），主要因为 ATLAS/Compute Atlas/Epoch 的“未区分”值多为园区满建或总电力、园区合计与单栋重复收录。这些市场不分摊，说明单栋来源值在这些地方系统性偏高，建议用于投入产出分析时以市场总量为上限。
  - 有剩余量的市场里，缩放系数中位数 0.68：面积×密度估算总体偏高约 1.5 倍（纽约、南加州、约翰内斯堡尤其高，多为大楼里的小机房）；北京、上海、首尔、孟买、台北偏低（主表在这些城市漏设施或缺面积）。
  - 官方对照：爱尔兰全国 2025 平均用电功率 875 MW（总电力）vs C&W Dublin 运营 IT 1,264 MW，折合利用率约一半，量级一致；德国全国 IT 连接功率 2,980 MW vs 主表德国已知值 2,032 MW。
- 局限：市场边界是人工近似圆；C&W 与 CBRE 口径不同（Virginia 11,275 含自建 vs Northern Virginia 4,497 仅托管）；未覆盖的市场（中国二线、非洲大部、拉美其他）没有分摊值。

## Data Center Map 导出表（美国，2026-12-09）
- 来源：用户提供的 datacentermap.com 设施导出表 `data_centers_full.csv` 两份（亚特兰大 30 行；美国 5,003 行，其中 56 行为 "Unmapped" 汇总行），按 dc_id 去重后 4,949 栋。只有约 330 行带详情（状态、运营商、MW、白空间等），其余只有名称、地址、坐标、类型（Colocation/Hyperscaler/Enterprise/Neocloud）和一句话简介。
- **条款**：datacentermap.com 禁止抓取和再分发。用户 2026-12-09 决定并入并自担风险。原始文件只放在 `raw/datacentermap_upload_2026-12-09/`（项目共享文件夹与 E 盘），**不进公开仓库**（.gitignore）。
- 转换：`python -I scripts/dcm_upload_convert.py raw/datacentermap_upload_2026-12-09 <导出表...>` → `dcm_upload_facilities.csv`。容量优先 cap_mw_builtout（建成满载，未注明是否 IT）> cap_mw_referenced > power_total_mw（总电力）；都没有时从简介抽 “36MW” 一类数字，口径记为“多为园区合计或规划容量”（归入“规划容量”，置信度低，市场分摊不算已知值）。有子楼的园区汇总行（296）跳过。
- 合并：build.py 8f-2 步（8g 地理编码之后、8b 去重之前）。规则（用户：特别近的视为主表的分拆；主表信息较全就以主表为准；分拆能让数据更有效就按分拆）：
  1. 同一设施（<100 m，或门牌+街道相同，或名称相似且 <500 m）→ 只补主表空字段；
  2. 分拆楼（<300 m，或 <1 km 且名称相似/名称含主表运营商）→ 并入主表那条；例外按分拆单独成行：两边运营商都已知且不同；或这栋自带 MW 而主表那条已从同园区另一栋 DCM 楼拿到 MW（主表自身已有 MW 时不分拆）；
  3. 其余新增。主表坐标为城市中心点/近似/未知精度时换成 DCM 楼坐标（建筑级）。OpenGridWorks Megaprojects 无名点补上名称。
  单栋分拆行在 dedup_note 写明“DCM 导出：…”；随后 8b 去重仍会把同楼记录按既有规则合并。
- 步骤统计：并入主表 4,180（同一设施 3,664、分拆楼 516），新增 473（附近 1 km 无主表记录 256、自带 MW 分拆 90、运营商不同 65、附近有记录但不像同园区 62），粗坐标替换 725，补 MW 375（其中文本抽取 302），补状态 157、补类型 492。
- 结果（全表）：23,231 → 23,340 条（去重又多合并约 360 条同楼记录）；美国 8,344 → 8,453。美国建筑级坐标 2,835 → 3,870，粗坐标 3,624 → 2,817；美国有来源 MW 2,006 → 2,255。全球来源容量值 15.7% → 16.7%，含估算与市场分摊 55.6% → 56.3%；Atlanta 加入“已知值 ≥ 市场总量”名单。企业依赖覆盖基本不变（导出表只有网络/云数量，没有租户名称）。
- 下游已全部重跑：building_footprints（重取轮廓）、capacity_estimate、market_capacity、service_relations、sector_allocation、coverage、grid_links、make_review_data（待审对 4,972）。
