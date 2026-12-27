# 销售回款账本 0.17.0 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** 在保留三个既有模式的前提下，新增手工/可验证 Journalator 卖家成交账本、FIFO 成本匹配、真实回款与库存复盘。

**Architecture:** `Business.lua` 负责按角色隔离的 `business.version=1` 存档、原子销售提交和只读聚合；它复用 `Inventory.AllocateFIFO`，失败前不改任何批次。现有主窗口只扩展第四模式、翻页和斜杠命令，不改三个旧模式的计算与操作链。

**Tech Stack:** Lua 5.1 / WoW Frame API / Python unittest + Lupa / 离线合成 Journalator 发票。

---

### Task 1: 锁定 Journalator 卖家口径

- [x] 只读检查 `Source/Monitor/AuctionMail.lua`、`AuctionPosting.lua` 和 SavedVariables 字段，游戏仅做字段名/计数读取。
- [x] 确认 `Invoices` 的 seller 记录含 `invoiceType/itemLink/itemName/count/value/consignment/deposit/time/source{character,realm,faction}`；`Failures` 的 expired/cancelled 不是成交，`Posting` 的 buyout 是挂价。
- [x] 在 `docs/business-ledger.md` 记录净回款=`value-consignment`、去重键、角色过滤和仍未实机验证的导入边界；不把原始玩家数据写入仓库。

### Task 2: 销售核心与原子 FIFO（RED → GREEN）

**Files:** Create `AddOns/WuxianCraft/Business.lua`, `tests/test_business_sales.py`; modify `.toc` and mode routing only after core tests.

- [x] 先写失败测试：`Business.RecordSale(state,args)` 接受 itemID/正整数 quantity、总价或单价、horde/alliance/neutral、operationID、可选实际 fee/备注；默认 fee 四舍五入为铜，net=gross-fee，显式 operationID 防双击。
- [x] 实现纯 `RecordSale`：用现有 FIFO 分配，写 `sales[]`、`sale_out` 和批次扣减。已知成本按分配累计；未知批次与缺口计入 unknownQuantity，knownCOGS 不把未知当 0，不产生负批次。
- [x] 添加失败测试：非法值/NaN/Inf/重复 operationID、损坏批次、写入异常均不改 lot/entries/sales/counters/imported；实际 fee=0 合法且 `feeSource=actual`。
- [x] 用 `state.sales` 的 `__newindex` 异常验证提交回滚；实现写入前完整校验、暂存旧值、pcall 提交与失败还原。
- [x] 加入 `EnsureBusinessDB/GetBusinessChar/Peek` 和 `RecordManualSale`，保留旧 inventory，expose 使用 peek 不初始化存档。

### Task 3: 显式 Journalator 卖家导入（RED → GREEN）

- [x] 先写合成 seller 测试：itemID 从 itemLink 读取；value 为整批成交价、consignment 为整批费用；`feeSource=journalator_consignment`；time 保留为 mail_processed；source.character/realm/faction 必须与当前角色及所选 AH 一致。
- [x] 去重键固定为 `journalator:character:realm:time:itemID:count:value:consignment:deposit`；缺 deposit 时稳定标记 unknown，不借用挂单成交。
- [x] buyer、其他角色/realm/faction、缺链接、非法 count/value/fee/time、同批重复均计数跳过；fee 为负或大于 value 拒绝，未知字段不按 0。
- [x] 仅实现「导入卖家成交」按钮触发的 `ns.ImportJournalatorSales()`，只读 State.Logs.Invoices 或 Archiving.GetRange；不注册新事件、不加 timer、不写第三方插件。
- [x] 返回 ok/scanned/added/duplicates/ignored/skippedReasons；逐条通过同一原子销售提交，失败记录原因并继续其他合法候选。

### Task 4: 聚合、SKU、库龄与周转（RED → GREEN）

- [x] 先写日/7日/累计测试，固定 now：日界用 `date("*t")` 与 `time{...}`，按销售 time 过滤；数量/gross/fee/net/knownCOGS/unknownQuantity/knownProfit 汇总，costComplete 时 profit=net-knownCOGS，未知时保留 knownProfit 且 profit=nil。
- [x] marginPct 只在 costComplete 且 net>0 时计算，否则 nil；零成交返回实际 0 数量/金额和 nil 利润，不编造利润率。
- [x] SKU 返回 name/itemID/quantity/net/knownCOGS/knownProfit/profit/avgGross/costCoveragePct；未知/缺数据用 nil。
- [x] 库龄按 lot.time 用 `difftime` 得 floor(days)；knownCostOccupied 累计 remainingCost；有效销售历史 ≥3 个自然日才给 dailySold/turnoverDays，staleDays=30 常量，缺时间/样本显示 nil。

### Task 5: 第四模式 UI 与旧功能回归（RED → GREEN）

- [x] 先写几何测试：1010×546 不变；四按钮从左到右 x=14/104/194/284、宽 84，右侧三个 AH 按钮不变；`/zzlr 销售|经营|business|sales` 显式显示，加载不自动开窗。
- [x] 摘要三个 tile 位于 y=49..105；两行输入带 y=111..165，字段含物品ID、数量、总价、单价、AH、实际fee、备注、operationID；独立「记成交」「导入卖家成交」按钮，不自动执行。
- [x] 状态行 y=169..187，成交流水表头 y=193、8 行自 y=213 起 20px 行距，字段为时间/物品/数量/净回款/COGS/利润/覆盖/AH；复用现有底部翻页并单独 `businessView`。
- [x] 右侧/下方复盘区固定展示 SKU 及批次库龄、周转摘要；每列用 `Fit` 截断，未知 `—`，无重叠溢出；销售行点击只填物品ID与选行，不调用搜索/制作/交易。
- [x] 修改 `SetMode/Render` 和底部分页，旧 craft/vendor/inventory 全保留；更新 toc 加载 Data→main→Inventory→Business，版本头/UI_VER/WINDOW_VER 为 0.17.0。

### Task 6: 文档、全套验证与交付

- [x] 更新 SKILL.md 的 0.17.0 摘要、命令、expose 和实机边界，链接 `docs/business-ledger.md`；更新所有旧版本断言。
- [x] 静态扫描新模块禁止 C_Timer、OnUpdate、NewTicker、hooksecurefunc、ChatEdit_InsertLink、交易/聊天/邮件/制作/挂单/购买 API。
- [x] 跑 `py -3.12 -m unittest discover -s tests -v`、`py -3.12 tools/check_repo.py`、`git diff --check`、`mcp__wuxian__check`；修复全部失败。
- [x] 检查 git diff/隐私/临时文件，提交推送 `isawall317/business-sales-0.17.0`，创建含 `Closes #35` 的 PR，确认 CI 与未实机验证清单。
