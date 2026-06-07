# 美股自用量化系统代码审计

## 审计基线

当前项目目录最初只有 `.git`。本次从历史美股系统目录选择性迁入四个核心 CSV、账户状态和 12 个行情缓存，并保留只读备份。没有读取或修改 A 股商用看板代码。

历史美股系统是 Streamlit 应用，主要包含：

- 8 个标签页：操作清单、ETF、个股、股票搜索、持仓、截图导入、数据质量、说明。
- 数据源：Tiingo EOD 优先，Yahoo 日线备用，本地 CSV 缓存降级。
- 核心数据：`stock_signals.csv`、`etf_signals.csv`、`portfolio_positions.csv`、`trading_journal.csv`。
- 计算：EMA20、EMA50、SMA200、RSI、收益率、相对强弱、波动率和简单排名。
- 持仓能力：手动编辑、CSV 导入、OCR 预览、覆盖前备份。

## 发现的问题

1. Streamlit 页面和 README 存在大面积乱码。
2. `streamlit_app.py` 与 `display_utils.py` 重复维护字段映射和表格清洗。
3. ticker 校验、资产类型识别和 CSV 读写逻辑分散。
4. 单 ticker 搜索额外请求 QQQ、VOO、SMH，增加延迟。
5. 旧评分只有 `stock_score` / `etf_score`，缺少统一分层解释。
6. 没有 VPA 量价行为模块和 Davis 中期逻辑模块。
7. 强制刷新按钮会重新请求全部 12 个标的，是主要耗时来源。
8. `.env.example` 中存在疑似真实 API Token，已从新项目彻底排除。
9. `app/` 下的 FastAPI + Excel webhook 记录器未被 Streamlit 主程序调用，属于旧的独立入口。
10. 旧目录包含安装包、部署压缩包、缓存产物和历史报告，不适合作为新项目代码基线。

## 瘦身决策

新项目未迁入以下内容：

- 未调用的 FastAPI + Excel webhook 记录器。
- `signals.xlsx`、示例 webhook JSON。
- 旧部署压缩包、Python 安装包、虚拟环境和编译缓存。
- 三份过期重构报告。
- 乱码旧 UI 和重复展示工具。

## 性能结论

- 历史系统使用本地缓存完成全量计算约需 0.16 秒。
- 实际慢点来自强制刷新时的网络请求。
- 新系统的“计算新信号”优先使用有效缓存，只有缓存过期才请求数据源。
- 单 ticker 搜索只请求该 ticker。
- 全股票池仍使用并发任务，单 ticker 失败不会中断其他标的。
- 数据源失败时回退最近一次缓存，并标记“数据未更新”。

