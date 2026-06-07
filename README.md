# 美股量化观察系统

这是一个个人使用的轻量美股 / ETF 观察、持仓管理、信号分析和风险控制工具。系统可以使用买入、卖出、持有和观察等操作信号，但不会连接券商 API，也不会自动下单。

唯一主目录：

```text
C:\Users\Administrator\Documents\美股项目系统
```

## 核心能力

- 支持 ETF：QQQ、VOO、SMH。
- 支持个股：NVDA、HPE、GOOGL、ASTS、AVGO、MU、NOK、SNDK、TSM。
- 可搜索任意格式有效的 ticker，并只计算该 ticker。
- 行情缓存、并发计算、限频和旧数据降级。
- VPA 量价行为解释。
- Davis Double Play / Double Kill 接口与动态权重。
- 分层评分：趋势、动量、量价、戴维斯、风险健康和综合评分。
- 保留 BUY、SELL、HOLD、WATCH、DATA_ERROR 交易辅助信号，所有操作均需人工确认。
- 卡片式持仓增删改、分批止盈人工确认和 CSV 导入。
- 四个核心 CSV 保持兼容。

## 统一 ATR 持仓风控

持仓页使用最新信号中的日线收盘价自动计算当前参考价、市值、浮动盈亏和仓位占比。

- 全项目只有 `app/services/risk_exit.py` 负责计算退出价格。
- 初始止损：`max(持仓成本 - 2.2 × ATR, 持仓成本 × 92%)`。
- 风险单位 R：`持仓成本 - 初始止损`。
- 止盈 1 / 2 / 3：分别为 `1.5R / 2.5R / 4R`，建议卖出 `30% / 30% / 20%`。
- 盈利达到 1R 后启动动态止损：`持仓后最高价 - 2.8 × ATR`。
- 有效止损取初始止损与动态止损中的较高值，且动态止损只能上移。
- 风控动作优先级：有效止损 > 止盈 3 > 止盈 2 > 止盈 1 > HOLD。

三档止盈需要人工确认已执行，系统不会自动下单。

## 数据与价格说明

系统当前使用日线数据，页面明确显示数据源、价格日期和“最新收盘价”。日线价格可能与盘中延迟价、盘前盘后价格或券商实时成交价格不同。

本系统行情数据可能存在延迟，价格以券商成交系统为准。

## 启动

```powershell
cd "C:\Users\Administrator\Documents\美股项目系统"
python -m pip install -r requirements.txt
streamlit run streamlit_app.py --server.address 127.0.0.1 --server.port 8501 --server.headless true
```

打开：

```text
http://127.0.0.1:8501
```

## 环境变量

复制 `.env.example` 为 `.env`，按需填写：

```text
DATA_PROVIDER=tiingo
TIINGO_API_TOKEN=
CACHE_TTL_HOURS=12
REQUEST_MIN_INTERVAL_SECONDS=0.25
MAX_WORKERS=4
APP_PASSWORD=
```

API Key 不写入代码，也不会提交到 Git。

## Davis 基本面接口预留

当前版本不会因为缺少基本面数据而报错。没有 Davis 数据时，页面会显示“暂未纳入评分”，并按趋势 30%、动量 20%、VPA 25%、风险健康 25% 自动调整权重。

有 Davis 数据时，综合评分权重为趋势 25%、动量 15%、VPA 25%、Davis 20%、风险健康 15%。

后续基本面数据可缓存为 `fundamentals_cache/TICKER.json`，支持字段：

```text
revenue_growth
eps_growth
net_income_growth
gross_margin_trend
pe_ratio
ps_ratio
forward_pe
valuation_percentile
analyst_revision
```

## 核心 CSV

- `stock_signals.csv`
- `etf_signals.csv`
- `portfolio_positions.csv`
- `trading_journal.csv`

覆盖核心 CSV 前会先备份到 `backups/`。历史导入基线保存在 `backups/imported_baseline_20260606/`。

## 测试

```powershell
python -m compileall app streamlit_app.py
python -m pytest -q
```

本系统为个人交易辅助工具，信号仅用于辅助判断，不代表自动下单。实际交易需结合券商实时价格、仓位、风险承受能力和人工确认。
