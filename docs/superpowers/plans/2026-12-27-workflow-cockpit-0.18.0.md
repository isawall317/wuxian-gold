# 经营流程驾驶舱 0.18.0 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在不改销售、库存和 Journalator 核心口径的前提下，将原四模块界面编排为今日经营、选品、备料、生产、销售、复盘六阶段。

**Architecture:** 主窗口保留原制造/商人控件和库存子 frame；`Workflow.lua` 只负责六阶段导航、只读经营摘要、今日/生产/复盘页面和选品子标签。`BusinessUI.lua` 保留原有手工成交和显式导入逻辑，将输入区移到按需显示的右侧抽屉；所有数字仍来自 `GetBusinessReport()` 与 `GetInventoryReport()`。

**Tech Stack:** Lua 5.1 / WoW Frame API / Python unittest + Lupa / 离线合成报告与 Journalator 发票。

---

### Task 1: 六阶段路由、全局状态与空态（RED → GREEN）

**Files:** Create `AddOns/WuxianCraft/Workflow.lua`, `tests/test_workflow_cockpit.py`; modify `WuxianCraft.lua` and `.toc`.

- [ ] 写真实 Lua 失败测试：首次无参打开进入 `today`，已显示时无参仅开关；`今日|home|today`、`选品|pick`、`制造|craft`、`商人|vendor`、`库存|inventory|备料|stock`、`生产|produce`、`销售|经营|business|sales`、`复盘|review` 路由到六阶段及正确选品子标签。
- [ ] 写几何失败测试：六个阶段下标题、六按钮、三 AH 按钮、子说明和状态条不重叠且都在 1010×546 内；中文标签完整。
- [ ] 实现 `ns.SetMode` 的旧模式别名映射和 `ns.pickTab`；选品子标签只调用原 craft/vendor 渲染路径。库存 frame 的布局、输入、行点击和悬停代码不改。
- [ ] 写合成报告失败测试：状态条展示今日净回款/1000金目标、完整利润或已知利润+成本未完整、已知库存占用/未知和待办数；任何 nil 不得变成 0，长文本必须截断。
- [ ] 实现今日页：可推导的待办为账实待盘点与数据质量复盘；无生产计划、无待记销售队列证据时显示 `—` 和明确说明，不生成数字。空态入口只切阶段，其中记成交入口显式打开原抽屉。

### Task 2: 生产与复盘只读页面（RED → GREEN）

**Files:** Modify `AddOns/WuxianCraft/Workflow.lua`; test `tests/test_workflow_cockpit.py`.

- [ ] 写失败测试：无 crafted 批次时生产页明确空态并提供去选品；有 crafted 批次时只列真实 itemID、剩余/原数量、记录时间、已知/未知成本，不生成制作计划或调用制作 API。
- [ ] 写失败测试：复盘展示今日/7日/累计、SKU、库龄/周转及未知成本/样本不足数据质量提醒；无输入控件、无写库按钮，未知为 `—`。
- [ ] 实现固定行高、固定列宽、Fit 截断的只读页面；复用现有报告，不修改 `Business.lua` 的算法或 expose 签名。
- [ ] 检查非表格阶段隐藏底部分页及旧控件，切回选品/备料/销售恢复；没有 OnUpdate、Ticker、延时重试或自动窗口动作。

### Task 3: 销售主表与按需抽屉（RED → GREEN）

**Files:** Modify `AddOns/WuxianCraft/BusinessUI.lua`, `tests/test_business_ui.py`.

- [ ] 写失败测试：销售页默认无可见输入；工具栏「记成交」「导入卖家成交」和状态存在，主表保留原字段及分页。SKU/库龄/周转长文不在销售页。
- [ ] 点击「记成交」打开右侧抽屉，展示物品ID/数量/总价/单价/AH/实际费/备注/操作ID、记成交、带入库存选中和默认手续费说明；逐行布局保留 0.17.1 完整标签宽度，不重叠、不越界。
- [ ] 成功提交关闭抽屉，失败保留抽屉和值；原自动操作 ID 续号、未修改双击去重、总价/单价二选一均不变。重新打开可再记一笔。
- [ ] 行点击仅填 itemID 并打开抽屉，不调用搜索；导入只由显式按钮触发且状态保留扫描/新增/重复/忽略/跳过及原因。
- [ ] 保留 `_businessVer` 热加载重建守卫；ASCII `实现利润=净回款-已匹配FIFO成本` 移至复盘，不用 U+2212。

### Task 4: 版本、文档与全套离线验证

**Files:** Modify WuxianCraft Lua 文件版本头/UI 常量、`WuxianCraft.toc`、`skills/wuxian-craft/SKILL.md`、`docs/business-ledger.md` and existing version assertions.

- [ ] 全部当前版本同步为 0.18.0，toc 增加 `Workflow.lua`，加载顺序为 main → Inventory → Business → BusinessUI → Workflow。
- [ ] 文档说明六阶段、默认首页、待办口径、销售抽屉、复盘只读和旧命令/接口兼容；明确没有 SavedVariables 新字段、核心算法未改、没有实机验证。
- [ ] 更新旧 0.17.x 版本断言，但保留标签完整、ASCII 负号、版本重建守卫和库存原交互回归。
- [ ] 运行 `py -3.12 -m unittest discover -s tests -v`、`py -3.12 tools/check_repo.py`、`git diff --check` 和 worktree `AddOns/WuxianCraft` 的 `mcp__wuxian__check`；所有 Lua 0 errors/0 warnings。
- [ ] 检查 diff 不含 `.bak`、`__pycache__`、`pages_cache.json`、临时文件或真实玩家数据。推送 `isawall317/workflow-cockpit-0.18.0`，创建 `Closes #41` PR，列出离线证据与未实机验收项，不合并 PR。
