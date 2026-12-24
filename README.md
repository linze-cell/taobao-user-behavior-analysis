# 淘宝用户行为分析（Taobao UserBehavior Analysis）

用 DuckDB SQL 对阿里天池约 1 亿条淘宝用户行为日志做端到端分析：
清洗与数据质量检查 → 流量指标 → 转化漏斗 → 时间习惯 → 复购留存 → RF 分层 → 类目分析。

> 复现并改进自 [TurboWay/bigdata_analyse](https://github.com/TurboWay/bigdata_analyse)（MIT）。
> 原项目使用 Hive；本仓库以 DuckDB 单机重写，并针对口径问题做可复算的改进。
> 本项目定位为**个人项目 · 开源项目复现与改进**。

**当前状态：进行中（阶段 0–8 已完成）。** 原始数据已取得并建入 DuckDB；已完成去重、显式北京时间转换、时间窗过滤和行为校验，落成 `ub` 表与本地 Parquet。已完成并推送的报告：

- 数据与质量：[数据画像](reports/01_data_profile.md)、[清洗与去重敏感性](reports/02_data_cleaning.md)。
- 流量与转化：[整体 KPI](reports/03_kpi.md)（[趋势图](figures/01_daily_traffic.png)）、[三套漏斗口径](reports/04_funnel.md)（[漏斗图](figures/02_funnel.png)）。
- 时间与复购：[24 小时与星期节律](reports/05_time.md)（[小时图](figures/05_hourly_pattern.png)、[星期图](figures/06_weekday_pattern.png)）、[复购与 cohort 留存](reports/06_retention.md)（[留存热力图](figures/03_retention_heatmap.png)）。
- 用户分层：[仅含 R、F 的四象限与运营建议](reports/07_rf_segments.md)（[RF 分层图](figures/04_rfm_segments.png)）。
- 类目维度：[购买 Top10、PV≥1000 的事件比值与局限](reports/08_category.md)（[类目排行图](figures/07_category_analysis.png)）。

最终整合报告、项目 README 亮点与复跑验收仍在进行。

## 口径改进（已落地）

- **时区显式化**：时间戳用 `timezone('Asia/Shanghai', to_timestamp(ts))` 转北京时间并单列 `dt`；用换算锚点与 04 时低谷、21 时高峰验证，而不是依赖服务器时区。
- **去重不是静默删除**：主口径全五列去重，同时给出去重/不去重对照；49 条冗余副本对 PV 只差 17 条、购买只差 32 条，不改变去重用户数。
- **漏斗不混口径**：事件级 `buy/pv` 只用于与原文对账；主口径按去重用户且不要求先后，另给严格 `pv < fav/cart < buy` 与首次 PV 后 24h 敏感性，不把事件比值叫用户转化率。
- **复购分事件与购买日**：购买次数 ≥2 为 66.01%，购买天数 ≥2 为 55.07%；73,584 人同一天有多笔购买，说明只用事件次数会高估跨日复购。留存与复购间隔均明确观察窗、去重和时间截断。
- **只做 RF，不虚构 M**：没有金额字段，因此不计算客单价、营收、利润或 ROI；高/低层是 Recency 与 Frequency 的经营标签。
- **直接分位打分，不做二次排名**：在用户级 R、F 原始值上用 `quantile_cont` 取 20/40/60/80% 阈值直接映射 1–5 分，不先 `dense_rank` 再对排名 `ntile`。相同 R/F 保留同分，所以分数段人数**不强制各占 20%**；这是处理离散并列值的主动选择，且各群人数、购买次数贡献与指标均衡均可复算。
- **类目不伪造名称或小分母冠军**：只有 `category_id`，不猜类目名、不编造价格或利润；事件比值榜先要求 PV≥1000（覆盖 97.22% 购买事件）并公开阈值敏感性。`buy/pv` 始终标注为事件次数比而非用户转化率，反例中未过滤比值可超 10,000%。

## 目标

- 将无表头原始日志整理为口径明确、可重复构建的分析表。
- 用 SQL 完成用户级与严格时序漏斗、两种复购口径、cohort 留存及仅含 R、F 的分层。
- 所有报告数字由脚本和 SQL 生成，保留数据质量、假设与局限说明。

## 数据来源

- 阿里天池「淘宝用户购物行为数据集」：<https://tianchi.aliyun.com/dataset/649>
- 原始文件 `UserBehavior.csv` 不随仓库分发；下载方式、校验值与字段说明已记录在 `data/README.md`。
- 数据权利归原权利人所有，使用范围以其发布条款为准；代码采用 MIT 许可，许可不延伸至数据。
- 上游项目与本仓库的 MIT 许可见 [LICENSE](LICENSE)，上游署名见 [NOTICE](NOTICE)。

## 目录结构

```text
taobao-user-behavior-analysis/
├── README.md
├── LICENSE / NOTICE
├── requirements.txt
├── .gitignore
├── data/                 # 数据说明；raw/ 与 clean/ 下的大文件不提交
├── sql/                  # 画像、清洗及各项专题 SQL
├── src/                  # 数据构建与报告/图表生成脚本
├── notebooks/            # 可选探索
├── figures/              # 图表
├── reports/              # 数据画像、清洗记录、分析报告
└── docs/                 # 指标口径字典
```

## 待补充

复现命令、关键图表、指标口径、发现与建议、局限和改进点将在后续阶段按实际产出更新。数据获取方式、实测 SHA-256、字节数和许可边界已记录在 `data/README.md`。
