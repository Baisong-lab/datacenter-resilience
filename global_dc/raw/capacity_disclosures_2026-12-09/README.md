# 运营商官方容量披露（人工整理，2026-12-09）

capacity_disclosures.csv 每行一个站点或园区的容量数值，build.py 8i 步按 operator_regex（匹配 operator/operator_raw/name）+
site_regex（匹配 name/address；园区合计还匹配 city）+ country_iso3 找到主表记录并写入（园区级数值会写到园区内每条记录）。

列：capacity_type_detail 原文口径；capacity_basis 归一口径（IT 负载 / 规划容量 等）；capacity_scope 单栋/单站 或 园区合计；
status 披露时状态；year 数据年份；source_type、source_url 出处；confidence 高=运营商财报或官网逐站数值，中=官网市场级或无日期快照。

本批：Iron Mountain（22 站，Q3 2026 补充报告，截至 2026-09-30 的可租赁 IT 容量）、NEXTDC（28 站，官网规划满建容量）、
Scala（21 栋，官网 IT 容量，页面为旧快照）、Vantage 北美 7 个单园区市场与 STACK 2 个（官网市场合计）、Virtus 米兰。
可按同样格式继续追加（例如运营商季报、新闻稿、各州空气许可中的发电机容量——后者口径写“备用发电机容量”）。
