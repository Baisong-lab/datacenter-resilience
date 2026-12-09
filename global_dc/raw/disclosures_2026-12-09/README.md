# 公开披露的企业→设施关系（人工整理，2026-12-09）

public_disclosures.csv：每行一条由官方新闻稿、交易所文档或行业资料明确写出的“企业系统运行在某设施”的关系。
- dc_ids：人工核对后对应主表 global_dc_facilities.csv 的设施编号；多个编号是主表里尚未合并的同一栋楼（权重平分）。
- quote：原文要点；source_url/source_date：出处。
- confidence：高=官方明确写出撮合引擎/主平台所在楼；中=只写托管/核心系统或为第三方资料。
本批只做了交易所（金融市场基础设施）。可按同样格式继续追加：银行、支付、政府云合同等。service_relations.py 的 D9 步读取本文件。
