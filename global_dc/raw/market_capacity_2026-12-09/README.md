# 市场级（城市/集群）数据中心 IT 容量（人工整理，2026-12-09）

用途：单栋容量覆盖率低（来源值约 16%），而房地产咨询机构和官方统计按“市场”（城市、都市圈、州或集群）公布 MW。
本文件夹把这些市场总量转录成表，供 `scripts/market_capacity.py` 做 市场→设施 映射、自上而下分摊、与单栋值/面积估算对比。

## 文件
- `markets.csv`：市场定义。每个市场 = 国家 + 若干圆（`centers` 为 “纬度,经度,半径km;…”）。`alloc=1` 参与分摊（互不重叠，
  重叠时按 距离/半径 最小归属）；`alloc=0` 是只用于核对的另一口径（CBRE 的 Northern Virginia、Hillsboro、Charlotte-Raleigh，
  以及爱尔兰、德国全国官方值）。边界是按报告文字和已知集群人工画的近似范围，不是报告方的精确边界。
- `market_capacity.csv`：每行一个数值。`metric`：operational（运营中）、under_construction（在建）、planned（规划）、
  colo_inventory（托管库存）、available（空置 MW）、upcoming（在建+已宣布，不拆分）、avg_load（年用电折算平均功率）。
  每行带 口径 `capacity_basis`、范围 `capacity_scope`、时点 `period`/`year`、来源、网址、置信度、备注。

## 来源与口径
| source_id | 来源 | 时点 | 口径 |
|---|---|---|---|
| CW_GDCMC26 | Cushman & Wakefield《2026 Global Data Center Market Comparison》“Top Markets by Operational IT Load”图（前 30 市场）及正文 | 2025 年末 | 运营中 IT 负载，含托管 + 超大规模自建，不含企业自用/ICT |
| CW_EMEA_H225 | C&W《EMEA Data Centre Market Overview H2 2025》各市场 Key Indicators | 2025Q3 | 同上（运营/在建/规划） |
| CW_APAC_H126 | C&W《APAC Data Centre Market Overview H1 2026》IT Load Evolution 图与 Key Indicators | 2026H1 | 运营中 IT MW（运营/在建/规划） |
| CBRE_NA_H126 | CBRE《North America Data Center Trends H1 2026》Fig 1/2/6/7 | 2026H1 | 托管库存 MW（批发+零售托管，不含超大规模自建）；报告未明示 IT/总电力 |
| CBRE_GL26 | CBRE《Global Data Center Trends 2026》Fig 2 | 2026Q1 | 同上，含欧洲、亚太、拉美主要市场 |
| CBRE_APAC26 | CBRE《2026 Asia Pacific Data Centre》Key Stats | 2026Q1 | 运营中容量（未注明 IT/总电力）；upcoming = 在建+已宣布 |
| CSO_IE25 | 爱尔兰中央统计局《Data Centres Metered Electricity Consumption 2025》 | 2025 | 全国年用电 7,663 GWh ÷ 8,760 h = 平均总功率（不是装机容量） |
| BITKOM25 | Bitkom《Rechenzentren in Deutschland 2025》新闻稿 | 2025 | 全国 IT 连接功率 2,980 MW；Frankfurt“占三分之一以上”→ ≥1,000 MW（推算，置信度低） |
| EDB_SG24 | 新加坡 EDB/IMDA Green DC Roadmap 发布稿 | 2024 | “1.4 GW computing capacity”，未区分 |

读取方式：CBRE 与 C&W 网页上的图表是 Infogram 嵌入，数值从图表公开数据中读出；C&W 的 FlippingBook 报告从阅读器自带的
全文检索文本中读出；CBRE APAC 为公开 PDF。均为无需注册的公开页面。数字是事实性数据，引用须注明出处。
未收录：Knight Frank《Data Centres Global Forecast 2026》（约 40 个市场的 Live IT Capacity，含自建）声明未经许可不得部分转载，
只在 README 中提及；JLL、datacenterHawk、DC Byte、451 Research 的市场明细需注册或付费。

## 已知局限
- C&W 与 CBRE 口径不同：C&W 含超大规模自建（Virginia 11,275 MW），CBRE 只算托管（Northern Virginia 4,497 MW）。分摊优先用 C&W。
- C&W 的 Virginia、Oregon、Carolinas、Iowa 是州级/多集群市场；CBRE 的 Northern Virginia、Hillsboro 是其中一部分。
- Johannesburg 的 Key Indicators 框显示 21MW，与正文 “~207MW” 不符，取正文值。
- 市场边界为人工近似圆，边缘设施可能归错或漏归。
