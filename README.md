# 淘宝用户行为分析（Taobao UserBehavior Analysis）

用 DuckDB SQL 对阿里天池约 1 亿条淘宝用户行为日志做端到端分析：
清洗与数据质量检查 → 流量指标 → 转化漏斗 → 时间习惯 → 复购留存 → RF 分层 → 类目分析。

> 复现并改进自 [TurboWay/bigdata_analyse](https://github.com/TurboWay/bigdata_analyse)（MIT）。
> 原项目使用 Hive；本仓库以 DuckDB 单机重写，并针对口径问题做可复算的改进。
> 本项目定位为**个人项目 · 开源项目复现与改进**。

**当前状态：进行中（阶段 0–5 已完成）。** 原始数据已取得并建入 DuckDB；已完成去重、显式北京时间转换、时间窗过滤和行为校验，落成 `ub` 表与本地 Parquet。数据画像见 [reports/01_data_profile.md](reports/01_data_profile.md)，清洗规则、时区验证及去重敏感性见 [reports/02_data_cleaning.md](reports/02_data_cleaning.md)，流量与整体 KPI 见 [reports/03_kpi.md](reports/03_kpi.md) 及 [每日流量与购买趋势图](figures/01_daily_traffic.png)，事件级/用户级/严格时序漏斗见 [reports/04_funnel.md](reports/04_funnel.md) 及 [四种口径漏斗图](figures/02_funnel.png)，24 小时与星期分布见 [reports/05_time.md](reports/05_time.md)、[24 小时节律图](figures/05_hourly_pattern.png) 与 [星期节律图](figures/06_weekday_pattern.png)。后续专题分析与最终报告仍在进行，README 的亮点数字将在全部口径定稿后补充。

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
