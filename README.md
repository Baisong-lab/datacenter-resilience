# 数据中心行业服务韧性（datacenter-resilience）

研究目标：整理全球数据中心设施数据，建立“数据中心 → 企业 → 行业”的服务依赖关系，再用投入产出方法分析某个数据中心停摆时受影响的行业、影响程度和可替代的数据中心。

每天的进展记录在 [CHANGELOG.md](CHANGELOG.md)。

## 目录
| 目录 | 内容 |
| --- | --- |
| `global_dc/` | 全球设施数据集与服务关系（主线）。详细说明见 [global_dc/README.md](global_dc/README.md) |
| `global_dc/scripts/` | 合并、去重、覆盖范围、服务关系、下载脚本 |
| `global_dc/output/` | 结果表（设施表、去重候选、转租关系、服务依赖表等） |
| `global_dc/viz/` | 成果图（PNG/HTML）及绘图脚本 |
| `global_dc/review/` | 重复记录人工审核网页（直接用浏览器打开 `index.html`） |
| `global_dc/raw/` | 仅包含许可明确允许再分发的原始数据；全部来源与许可见 [raw/SOURCES.md](global_dc/raw/SOURCES.md) |
| `cambridge_pilot/` | 英国剑桥试点（最早的流程验证） |

## 未上传的文件
为遵守第三方数据条款并控制仓库大小，以下文件不在仓库中，需要时按说明重新获取：

| 文件 | 原因 | 获取方式 |
| --- | --- | --- |
| `raw/datacenters_rs_2026-12-07/world.json` | DCWMap（map.datacente.rs）条款无法核实，原始快照不上传 | 见 SOURCES.md；建议先向 DCWMap 申请书面许可 |
| `raw/peeringdb_*`、`raw/service_2026-12-07/peeringdb/` | PeeringDB AUP 只明确允许研究使用，未明确允许再分发全量快照 | `scripts/fetch_global_service.py` |
| `raw/service_2026-12-07/caida/` | CAIDA AUP 限制再分发 | 在 CAIDA 网站同意 AUP 后下载，或用 `fetch_global_service.py` |
| `raw/service_2026-12-07/cloud/` | 云厂商 IP 段属官方公开文件，但未声明再分发许可，且每天更新 | `fetch_global_service.py` |
| `raw/atlas_datacenters*.json`、`japan_dc_watch.json`、`tedngai_ai_campuses.csv`、`philippemiron.json`、`zer0_datacenters.json`、`countries.geojson` | 来源仓库许可不明确（只要求署名或“见仓库”） | 从 SOURCES.md 列出的 GitHub 仓库按对应 commit 下载 |
| `output/service/dc_dependency.csv`、`output/facility_coverage.csv` | 未压缩版本较大（65 MB、28 MB），内容与同名 `.csv.gz` 相同 | 解压仓库内的 `.csv.gz` |
| 所有 `.old*` 备份、`__pycache__` | 备份和缓存文件 | — |

已上传的原始数据：OpenStreetMap（ODbL）、Compute Atlas（CC BY 4.0）、中国大型数据中心 POI（Science Data Bank，CC BY 4.0，须引用原文）、iptoasn（PDDL）、Wikidata 企业表（CC0）、企业域名 DNS 观测结果（自行采集）。

注意：`output/` 中的合并结果表包含由上述未上传来源（含 DCWMap、PeeringDB）派生的字段。本仓库为私有仓库；如果将来公开，需要先确认这些来源的条款或剔除相应字段。
