# 0.20.0 Chart Cockpit Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将六阶段经营驾驶舱升级为“结论先行 → 核心 KPI → 图表证据 → 行动/风险”，且不改变账本、FIFO、未知成本和各项经营口径。

**Architecture:** `Business.lua` 提供对现有销售、SKU、批次的纯派生函数；`Workflow.lua` 提供固定容量、只建一次的 WoW 图表控件并绘制今日/生产/复盘。`BusinessUI.lua`、`Inventory.lua` 与主窗口通过已加载的共享接口加入紧凑摘要，复用每轮 Render 的报告或评估缓存，不增加文件、轮询、建链或扫描。

**Tech Stack:** WoW retail Lua 5.1、Python unittest + Lupa、真实字体几何桩、GitHub Actions。

---

### Task 1: 共享派生模型

- [ ] 在 `tests/test_chart_cockpit.py` 写日历分桶、自然日与前 7 日、无成交/达标/未达标结论、目标超额与过高目标钳制、费用构成、成本覆盖、正负排行与稳定并列、库龄 7/30/60 边界、未知成本排除的失败测试。
- [ ] 用 `py -3.12 -m unittest discover -s tests -p test_chart_cockpit.py -v` 确认因接口缺失失败。
- [ ] 在 `Business.lua` 导出 `Business.DayStart`、`Business.CalendarReport(sales, now, 7)`、`Business.GoalProgress(net, target)`、`Business.TodayConclusion(today, target)`、`Business.ProfitComposition(sales)`、`Business.SKUProfitRanking(skus, 6)`、`Business.AgeDistribution(lots)`。
- [ ] 日历桶用 `[当日 00:00, 次日 00:00)`，返回 `start`、每日 `summary`、`week`、`previousWeek`；滚动 `report.week` 不改名、不改值。所有空汇总保留 `profit=nil`，未知数量不按零成本。
- [ ] 进度模型保留真实百分比和差额，绘制比例另行 `min(1,max(0,net/target))`；目标线只有不压扁柱体才绘制，否则输出副标题。排行按已知利润降序、`itemID` 升序，未知成本 SKU 单独计数；占比按绝对值总和绘制，标签仍显示真实有符号利润。
- [ ] 库龄分为 `0–7 / 8–30 / 31–60 / 61+`，只汇总 `knownCost`；未知成本批次计数且金额不补零。年龄 `nil` 单列未知计数，不纳入有年龄金额分母。
- [ ] 同一测试文件跑至全绿。

### Task 2: 固定容量共享控件

- [ ] 写失败测试验证一次创建、重复 Render 无新增 frame/texture/font、空态隐藏图形、图形带文字/图例、真实 RGB 语义常量与参数化非颜色断言。
- [ ] 在 `Workflow.lua` 建立并导出 `ns.DashboardUI`：`Metric(parent,x,y,w,h)`、`Progress(parent,x,y,w)`、`Conclusion(parent,x,y,w)`、`DailyBars(parent,x,y,w,h)`、`RankBars(parent,x,y,w,h)`、`StackedBar(parent,x,y,w)`、`AgeBars(parent,x,y,w,h)`。
- [ ] 每个工厂只在 UI 版本重建时分配控件；Render 只重设点、尺寸、颜色、文本和可见性。柱宽最小 1px、数据端留 2px 表面间隔；高亮今日并在副标题注明，目标过高时不把目标塞进比例尺。
- [ ] 颜色采用已验证暗色序列 `#3987e5 / #d95926 / #199e70`；状态色带“达标/未达标/风险/未知”等文字。单序列以标题命名，多序列显示图例，柱/排行有金额或占比标签，并提供现有文本报告供核对。
- [ ] 运行图形测试和 `test_workflow_real_geometry.py`，确保 1010×546 内无溢出且动态字段不会造成静态截断断言误报。

### Task 3: 今日经营与生产

- [ ] 写固定优先级与行动跳转失败测试：无成交优先于达标；有成交达标、超额、差额；成本未知附注；4 KPI；无待办空态；生产只汇总剩余大于 0 的 crafted 批次。
- [ ] 今日布局：结论条 y=56；四张 KPI y=96；自然日回款图 y=164；四个原业务待办 y=306–436；数据口径状态 y=462。保留 `去备料/去生产/去记销售/去复盘` 全部按钮和抽屉行为。
- [ ] 今日 KPI 顺序为净回款/目标、已知利润/覆盖、已知库存占用/保守估值或风险、待办/首项。待办仍为实盘或账实异常、无生产计划保持 —、无推导销售队列保持 —、复盘质量提醒。
- [ ] 生产标题下加批次数、剩余数量、预计保守回款（有值才合计）、已知成本/未知批次四个摘要；保留去选品与表格，缺价或未知成本不补零。
- [ ] 运行驾驶舱、生产、几何回归。

### Task 4: 复盘仪表盘

- [ ] 写空样本、成本未知、前 7 日有无记录、≥30 天成本占比、最老批次周转少于 3 日样本、SKU 无已知利润、年龄空态等失败测试。
- [ ] 布局：结论 y=56；四 KPI y=96；自然日回款/已知利润与利润构成/覆盖 y=164–280；SKU 正负 Top6 与库龄分布 y=288–398；质量、口径、说明 y=410/432/454。
- [ ] KPI 使用自然日 7 日净回款及日均；仅 `previousWeek.count > 0` 显示环比，否则明确“前7日无记录”。累计已知利润附成本覆盖；长库龄占已知批次成本；周转显示报告最老批次并保留跨 3 个自然日要求，不跨 SKU 发明加权周转口径。
- [ ] 利润构成只汇总 `costComplete=true` 的销售，图例标出成本/费用/已知利润；未知成本销售不混入构成，另画数量覆盖条。完整利润为负时明确亏损，不创建负宽纹理。
- [ ] 保留累计、SKU、库龄等原数据质量文案与只读注释；暴露派生日桶供既有只读报告/测试核对，不改变 Expose 原字段。

### Task 5: 选品、备料、销售紧凑摘要

- [ ] 为制造当前缓存最佳行、保守日利/利润率/可试数量，库存已知成本/保守估值/完整性/账实风险，销售目标进度与自然日小柱图写失败测试。
- [ ] 制造使用本轮 `GetEval` 返回值一次派生，不再次 `EvalAll`、不建链；摘要仅占现有副标题/边距，不移除专业签、筛选、排序、15 行、悬停、点击和分页。
- [ ] 备料用操作带右侧空区加入健康摘要，保留两条操作带、状态、原坐标表格、悬停、点击搜索与分页；仅消费 `skipChain=true` 快照。
- [ ] 销售保留工具栏按钮与主表，摘要放原汇总位置并提供目标/自然日说明，重排时将表格和抽屉整体下移但保持 compact=690px 与列隐藏规则。
- [ ] 运行经营、库存、制造、compact、Expose 和结构性能回归。

### Task 6: 版本、验证与交付

- [ ] 全部提升为 0.20.0：`.toc`、`WINDOW_VER`、各 `UI_VER`、文件头、测试版本断言；更新 `docs/business-ledger.md` 和 `skills/wuxian-craft/SKILL.md`。
- [ ] 执行 `py -3.12 -m unittest discover -s tests`、`py -3.12 tools/check_repo.py`、`git diff --check`、worktree `mcp__wuxian__check`，并修至 0 errors / 0 warnings / 0 notes。
- [ ] 在真实 28 关注/2301 配方快照测量今日、复盘、库存、制造冷与失效后 Render，保持零建链并报告 0.19.3 对照；几何用真实字体桩逐页断言无交叠/溢出。
- [ ] 提交 `feat/chart-cockpit-0.20.0`，只推送该分支，PR 目标 `main` 且正文 `Closes #53`；等待 CI SUCCESS。绝不合并、push main、同步 AddOns 或操作游戏。
