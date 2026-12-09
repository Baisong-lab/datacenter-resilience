# 德国数据中心能效登记（RZReg）公开年报，2026-12-09 读取

来源：https://rechenzentrumsregister.bund.de/de/annual-reports/ （联邦经济和能源部，依据《能源效率法》EnEfG §13 第 1 款、§14 公开）。
EnEfG 要求非冗余额定接入功率 ≥300 kW 的数据中心每年公开附件 3 规定的信息；网站显示“最新报告年”，未标年份，推定为 2025 报告年。

列：betreiber 运营方 / name 数据中心名称 / eigentuemer 产权方 / plz 邮编 / gesamtnutzflaeche_m2 总使用面积 /
nal_it_kw IT 额定接入功率（Nennanschlussleistung IT，非冗余）/ nal_rz_kw 数据中心总额定接入功率 / gesamtverbrauch_kwh 年总耗电 / pue。
空值 = 网站写“n.v.”（未提供）。BER12、FRA21 的 NAL 填报为 1 kW，属填报错误，build.py 不采用（<10 kW 忽略）；PUE 只采用 1.0–3.0。

获取方式：网站数据接口与“Herunterladen”下载在本会话里不可用，改为在内置浏览器里逐页（33 页）读取两个表格页签，按行拼接后转录；
NAL-IT、NAL-RZ、耗电、PUE、面积五列的合计与网页端计算一致（593,380 kW / 984,000 kW / 2,628,656,424 kWh / 514.49 / 1,112,665 m²）。
注意：大型托管商（Equinix、Digital Realty、NTT、e-shelter 等）大多不在这份公开表里（法规允许通过其他渠道公开）。
