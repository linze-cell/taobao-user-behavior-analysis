# 数据说明

原始数据**不提交到 Git**。本文件记录来源、本地校验结果和口径边界；`data/raw/`、`data/clean/` 下的 CSV、ZIP、Parquet 与 DuckDB 文件均被 `.gitignore` 忽略。

## 1. 来源与获取

- 原始数据集：阿里天池「淘宝用户购物行为数据集」<https://tianchi.aliyun.com/dataset/649>。
- 本次实际获取渠道：清单列出的 Kaggle 公开镜像 [`marwa80/userbehavior`](https://www.kaggle.com/datasets/marwa80/userbehavior)。Kaggle API 元数据标明的数据集总大小为 3,672,347,465 字节（归档内 CSV 的未压缩大小）；下载得到的是其压缩包。
- 获取日期：2026-12-23（本机时间）。归档为 ZIP，仅含一个成员 `UserBehavior.csv`，解压后放在 `data/raw/UserBehavior.csv`。
- 下载脚本：[src/download_data.py](../src/download_data.py)。它使用 Kaggle 公开下载端点的 HTTP Range，分成 32 个区间并行下载；中断后重启会从各分片的已有字节继续。归档与 CSV 均只写本地。

```powershell
.\.venv\Scripts\python.exe src\download_data.py
```

## 2. 校验值（对实际文件重新读取得到）

| 文件 | 字节数 | SHA-256 |
| --- | ---: | --- |
| `data/raw/UserBehavior.csv.zip` | 949,807,480 | `0fa6f4a0611113a2a7f6a4f1f5dfd58a4d65aaa65c7cfe98a0edf4b8c3403bee` |
| `data/raw/UserBehavior.csv`（解压后） | 3,672,347,465 | `46fdd7d389c1ddc7922eb7d9014af5573a4a3045da28c6c46197636873d8f1a9` |

- CSV 另算 MD5：`1b58a12404c9f1432c3f53166761ecfa`（便于与外部记录交叉核对）。
- CSV 以 LF 结尾；按换行逐行计数为 **100,150,807** 行，与 DuckDB `ub_raw` 的 `count(*)` 及清单预期一致。没有表头，也没有被跳过的坏行。
- 归档 SHA-256 是下载分片合并后的整个 ZIP 的哈希；CSV SHA-256 是解压并重新读取数据后计算的哈希。两者用途不同，不要混用。

PowerShell 复算 CSV：

```powershell
(Get-FileHash -Algorithm SHA256 -LiteralPath 'data\raw\UserBehavior.csv').Hash.ToLower()
```

## 3. 字段与原始质量

`UserBehavior.csv` 无表头，5 列，逗号分隔：

| 列 | DuckDB 类型 | 含义 | 单位 / 取值 |
| --- | --- | --- | --- |
| `user_id` | `BIGINT` | 用户标识 | 整数 |
| `item_id` | `BIGINT` | 商品标识 | 整数 |
| `category_id` | `BIGINT` | 商品类目标识 | 整数，无类目名称维表 |
| `behavior_type` | `VARCHAR` | 行为类型 | `pv` 浏览、`fav` 收藏、`cart` 加购、`buy` 购买 |
| `ts` | `BIGINT` | 行为时间 | Unix 秒；显式换算北京时间用 `timezone('Asia/Shanghai', to_timestamp(ts))` |

实测原始表的 5 列空值均为 0，`behavior_type` 只有四类合法取值。**但原始 `ts` 存在越界异常值**：直接换算北京时间的最小值为 `1902-05-08 06:32:46`、最大值为 `2037-04-09 13:22:35`，原始 100,150,807 行分布到 347 个日期。业务窗口采用左闭右开 `2017-11-25 00:00:00 ≤ dt < 2017-12-04 00:00:00`，窗口内原始极值为 `2017-11-25 00:00:00` 至 `2017-12-03 23:59:59`，共 9 个日期、100,095,231 行；窗口外 55,576 行在清洗阶段删除。详见 [数据画像](../reports/01_data_profile.md)。

## 4. 本地清洗产物

由 `src/build_db.py` 生成、被 Git 忽略的本地文件：

- `data/clean/ub.duckdb`：含原始表 `ub_raw` 与分析表 `ub`。
- `data/clean/ub.parquet`：`ub` 的 ZSTD 压缩 Parquet，6 列 `user_id, item_id, category_id, behavior_type, ts, dt`；`dt` 为显式换算后的北京时间 `TIMESTAMP`。
- 清洗后 **100,095,182 行**，覆盖 2017-11-25～2017-12-03 共 9 个北京时间日期。相对原始减少 55,625 行：完全重复的冗余副本 49 行、去重后窗外 55,576 行、窗口内非法行为 0 行。详见 [清洗报告](../reports/02_data_cleaning.md)。
- Parquet 约 1.48 GB；不同 DuckDB/Parquet 版本、并行写出与重复构建可能令文件字节数略有差异，因此不把 Parquet 字节数当固定验收值。验收以行数、列类型、时间范围、查询结果和原始 CSV 的固定 SHA-256 为准。派生文件不提交、不再分发。

## 5. 许可与使用边界

- 天池原始数据集页面标注为 **CC BY-NC-SA 4.0**（署名—非商业性使用—相同方式共享 4.0；清单简写为 CC BY-SA-NC）。Kaggle 上传镜像的 API `licenseName` 返回 `Unknown`，不是原始条款出处。本项目仅作个人非商业学习与作品集展示，保留来源署名，不把数据或派生数据文件作为自有内容再分发。
- 本仓库**代码**采用 MIT（见 [LICENSE](../LICENSE)）；该 MIT 许可不覆盖原始数据。上游开源分析仓库也采用 MIT，见 [NOTICE](../NOTICE)。
- 原始数据不提交到 GitHub；如需商用、再分发或公开完整派生数据，请先核对原始数据页面的最新条款并取得相应许可。
