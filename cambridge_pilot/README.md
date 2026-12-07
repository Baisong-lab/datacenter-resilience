# 剑桥试点：数据中心服务依赖数据（v0.1，2026-12-07）

## 文件
| 文件 | 内容 |
| --- | --- |
| dc_facility.csv | 设施节点：剑桥本地 6 个数据中心 + 企业实际依赖的云/CDN/SaaS 逻辑节点 |
| company.csv | 9 家剑桥代表机构，含 ISIC Rev.4 与 OECD ICIO 部门代码 |
| dc_dependency.csv | 企业 → 设施/云 的依赖边（19 条），含证据、来源、可信度 |
| companies_input.csv | pipeline.py 的输入样例 |
| pipeline.py | 可在本机批量运行的收集脚本（DNS → CDN/云/ASN → PeeringDB 设施） |

## 工作流
1. 设施底表：PeeringDB + 公开目录（btmdata、datacenterplanet、colo.exchange）+ 运营商/新闻披露。不抓取 datacentermap.com（条款禁止）。
2. 企业名单：按地区选企业（后续可用 Companies House 按注册地址 + SIC 批量筛选）。
3. 间接依赖（自动）：域名 → DNS（www 的 CNAME/A，根域 MX/SPF）→ CDN/云/SaaS 提供商 → IP → ASN（RIPEstat）→ PeeringDB 设施。
4. 直接依赖（人工）：大学、医院、政府、上市公司年报/新闻中披露的自有或托管数据中心。
5. 行业映射：ISIC Rev.4 → OECD ICIO 部门，供投入产出模型使用。

## 运行脚本
```
pip install dnspython requests
python pipeline.py companies_input.csv out
```
可选：设置环境变量 PEERINGDB_API_KEY 以提高 PeeringDB 限额。脚本每次外部 API 调用间隔 1 秒。

## 试点发现
- 剑桥本地数据中心少而小；除大学 WCDC 外，本地托管设施均未公开客户名单。
- 9 家机构的对外网站全部在 CDN 后面（Cloudflare、Akamai、CloudFront、Fastly），网站 IP 只能识别 CDN，无法定位源站数据中心。
- 邮件 MX 是更好的 SaaS 依赖信号：4 家用 Microsoft 365，1 家用 Google，3 家经 Proofpoint/Mimecast 网关，1 家自建。
- 云/SaaS 节点到具体物理设施的映射可信度低，需要提供商披露的区域信息（推测：微软英国租户位于 UK South 伦敦 / UK West 卡迪夫）。
- 唯一高可信度的“设施-机构”直接边来自披露：WCDC 承载剑桥大学 IT/HPC 与 Cambridge University Press & Assessment。
