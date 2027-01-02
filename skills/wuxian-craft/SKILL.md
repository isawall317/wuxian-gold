# wuxian-craft — 无限千金（已学专业 × 游戏内实时价）

用「配方结构 + 游戏内实时价」算全部 14 个专业（炼金术 171 / 制皮 165 / 裁缝 197 / 锻造 164 / 工程学 202 / 附魔 333 / 烹饪 185 / 急救 129 / 毒药 40 / 采矿 186 / 草药学 182 / 剥皮 393 / 钓鱼 356 / 理解 3012）制造配方的利润表，生成游戏内插件 `WuxianCraft`（显示名「无限千金」，内部名/文件夹仍 WuxianCraft）。0.9.0 起全部专业；角色已学 5 个专业且技能全部 300/300：炼金术、制皮、急救、钓鱼、烹饪（「只看我会做」按 IsPlayerSpell 过滤；`build_craft.py` 的 KNOWN_PROFESSIONS 只列需要专精过滤的 171/165/185）。

## 数据可信度与今日机会卡（0.25.0，Issue #68，基于 0.24.0）

- **统一价格可信度**：新鲜 = 自己搜索/浏览/扫描 ≤24h，或咕咕静态快照按 `WuxianCraft_Data.lua` 的 `observedCst` ≤24h；缺时间戳视为旧价。旧价（>24h）仍显示参考，但不生成可降本/可补货/可倒卖/今日机会/可信最赚信号，并标 `旧价 N 天前`；有 7 日 `ref` 时价格 >3×ref 或 <ref/3 判为异常价，不参与目标/利润/机会计算。年龄统一为 `刚刚 / N 分钟前 / N 小时前 / N 天前`，库存/选品/商人/今日行卡与页眉显示来源、年龄、快照时间与旧价刷新提示（`先开拍卖行刷新行情/更新数据`）；空态给快照年龄与下一步。`PriceQuality`/`UsablePrice`/`PriceAgeText`/`PriceSourceLabel` 为统一入口，按拍卖行缓存。
- **备料目标与独立信号**：`ComputeTargets` 排除下游产物旧价/异常价的配方，目标封顶为原料自身参考的 1.5 倍（优先 7 日 `ref`，否则加权成本），超限异常目标排除出可买单；`craftTarget`/`resaleTarget` 分开并带来源；可降本（新鲜价低于综合成本且省 ≥1 铜，持平显示不降本）、可补货（新鲜价 ≤ `craftTarget` 自制目标；高于成本标 `补货·抬成本 X%`，不出现裸可买）、可倒卖（≤ 扣费后 resaleTarget）独立，仅 resaleTarget 达标不会混出可补货；旧价/异常价/缺价/成本未知降级；筛选/KPI 分开计数，不再有混合旧价/抬成本行的「可买 N 项 / M 页」。回归覆盖月布、亚麻布、瑟银锭、水晶瓶异常目标与旧快照。
- **今日三段**：① 今日机会最多 3 条，跨已学专业，只用产物与“未被库存完整成本覆盖的原料/缺料”价格新鲜非异常、扣 5% 后盈利的配方；已跟踪且成本完整的库存覆盖部分直接用库存成本，不要求该原料市价新鲜；任一原料市价不可用时 `marketReplacementCost` 为 nil/—；库存可做优先，稳定排序不按不可靠的小时成交/`consDaily`；低置信度仅作「试单」填充；卡片含可做 N 件、现有库存成本/市价替换成本、单件与批量扣费后利润、价格/年龄、缺料/未跟踪名称、`看配方/去备料`（`focusItemID` 优先第一条缺料/未跟踪原料，其次第一条已跟踪库存原料，最后产物 itemID；只选中跳转，不自动搜索/开制作面板）；空态显示快照年龄与旧价/异常/缺价原因。② 今日进度显示净回款/目标、已知利润/成本覆盖，目标可输入持久化（默认 1000 金，非法/过小拒绝；输入框聚焦时 Render 不覆盖输入）。③ 待处理合并 138 条银行核对为一条 `打开银行完成实盘核对（138 项）`，并列待复盘与未知成本 SKU Top3（标成本未知），计数为真实可执行动作数。
- **选品与商人**：制造悬停新增库存可做 N 件与缺料/未跟踪名、最近完整 FIFO 制作成本与年龄、最近销售；成本高于当前扣费净价或销售亏损显示成本/亏损警告；最新商店售价与日期；「全部职业」切换；今日 Top3 跨专业；「最赚」只取可信新鲜非异常且有正保守日利的配方；低置信统一 `数据不足/试单`。商人显示 `种子待实测·估算` 与最近实测年龄/`实测 N/M`，旧价/异常价不生成机会。
- **口径与销售可观测性**：今日=本地自然日；近 7 日=含今日 7 个自然日（与复盘/销售一致）；趋势图仍是真实 `7×24h` 采样窗口，文案称「近7天趋势」并保留扫描次数；静态 7 日参考称「7日参考」。销售/复盘显示最近自动同步时间、结果、来源与成本覆盖，未知成本 SKU Top3；修复界面 `⚠`/`▾` 缺字（改稳定字符/文字）。FIFO、成本分配、Journalator/TSM、自动同步算法不变。
- **安全与验证**：`WB:Expose`/报告字段只增不破坏；无新增定时器、`OnUpdate`、轮询、受保护调用、自动买卖/聊天/邮件/交易或外部网络；机会/库存匹配/悬停洞察缓存或懒算。新增 `tests/test_trust_today_025.py`（12 个场景）并全套 339 项 unittest 通过，`tools/check_repo.py` OK，`git diff --check` 通过，worktree 静态 `mcp__wuxian__check` 通过。未同步 AddOns、未触碰游戏/未 load/reload；完整重启与实机验收由 coordinator/玩家完成。P1 非目标：跨 AH 套利、完整倒卖/资金/售罄天数页、自动执行。完整口径见 [docs/business-ledger.md](../../docs/business-ledger.md)。

## 页面逻辑规整与复盘生产子页签（0.24.0，Issue #66，基于 0.23.0）

- **统一壳**：移除全局 `workflowStatus` 双行状态条及其专用摘要构建，顶部只留标题、六页导航、AH 选择器与关闭；左短副标题、中紧凑 AH 异常提示（仅自动识别失败/回退/未识别时显示）、右单行页面摘要（完整口径在悬停 tooltip）；高度归还各页，功能页不再为旧状态条额外生成库存报告。热键、命令、拖动、关闭、AH 切换与刷新保留。
- **功能页工作台**：选品制造表 8 决策列（物品/成本/售价/利润/利润率/在售/活跃/保守日利），商人表保决策/操作列；点击行只选中高亮并显示选中行操作条，搜索/看配方只在真实按钮点击回调中调用（保留未开 AH/未学/无配方/失败/未解析物品名提示）。备料移除结论与 4 KPI，改单行摘要 `库存 N 件 · 占用 X`（原保守估值/浮盈/成本覆盖进摘要悬停/更多），保留 0.23.0 五列两行主表、chips、排序、抽屉与核对，行数提到 12 行。生产移除结论/4 KPI/图表，改单行摘要 `近7日已知制作成本 X · 在库制作成本 Y`，7 列批次表提到 12 行；原 7 日成本柱图与原料 Top5 迁入复盘新增的「经营 / 生产」子页签，生产签只读 `GetProductionReadOnlyReport`，不读经营/库存报告、不建链、不写库。
- **销售**：顶部「记成交」「导入卖家成交」「更多」，移除今日/7日/累计条与小图；自动同步状态与摘要压缩到状态行/更多（内存 `businessAutoSyncText` 保留最近同步文本，不落盘）；主表 9 列，时间完整日期时间、长名省略悬停全名、关键数值不 `…`，operationID/备注/TSM 手续费推导进悬停卡；行点击仍只选中并打开抽屉，不搜索不写库。
- **只读与安全边界**：`Get*ReadOnlyReport` / `Get*Report` / `WB:Expose` 字段数值、FIFO/成本/目标/Journalator/TSM/批次匹配算法、自动同步事件链、SavedVariables/DB 与第三方文件不变；无新增事件、定时器、`OnUpdate`、受保护调用、自动聊天/邮件/交易/制作/开拍卖行。全部页面、子页签、抽屉、菜单与卡片在 1010×546 真实字体下无重叠/溢出。
- **验证**：新增 `tests/test_functional_workbench_024.py`（8 个 0.24.0 场景 + 继承真实字体几何回归）并更新既有测试；全套 327 项 unittest 通过，`tools/check_repo.py` 为 OK，`git diff --check` 通过，worktree `mcp__wuxian__check`（目标 `WuxianCraft`）为 0 errors / 0 warnings / 0 notes。本 worker 未合并 PR、未 push main、未同步 AddOns、未 load/reload 或操作游戏；完整重启后的客户端目视与真实存档验收仍需 coordinator/玩家完成。完整口径见 [docs/business-ledger.md](../../docs/business-ledger.md)。

## 备料页清晰化（0.23.0，Issue #64，基于 0.22.2）

- **只改备料展示**：今日经营、选品、生产、销售、复盘、报告字段/数值、FIFO/成本/目标/Journalator/TSM 算法与 `WB:Expose("inventory")` 全部不变；无新增 SavedVariables/DB 字段、事件、定时器、`OnUpdate`、聊天、邮件、交易或受保护调用。
- **派生信号解耦**：买入（`current <= target` 且价/目标有效为 `可买`，否则 `观望`；缺现价 `缺价`、缺目标 `无目标`）、库存（`physical==nil` / `difference==nil` / `difference~=0` 为 `待核对`，否则 `已盘`）、成本（`costComplete~=true` 或 `holdingCost==nil` 或 `unknownCostQuantity>0` 为 `成本未知`）三组信号可同时出现，chips 计数/筛选、排序与结论统一使用派生谓词，不再按旧 `status` 文本。
- **主表五列两行**：`原料 | 库存数量 | 综合成本 | 目标买价 | 当前价`。原料列星标+品质色+买入徽标，长名称像素截断 `…` 并悬停显示完整名称；库存列主行 `台账 N 件`、副行 `实盘未观测[·短原因]` / `实盘 N · 平` / `实盘 M · 差 ±D`，实盘未知永不为 0；综合成本列主行 `weightedAverage/件`（未知/部分未知）、副行 `占用 X` 或 `占用未知`，`CellMoney` 完整显示金/银/铜（金后银为 0 且仍有铜时省略 `0银`）；目标列主行目标价、副行 `低于综合成本 X%·可降本`（绿）/ `等于综合成本·不降本` / `高于综合成本 X%·追价抬成本`（橙）/ `成本未知，无法判断降本` / `缺目标价`；当前价列副行 `低于目标 X%` / `等于目标` / `高于目标 X%` / `缺价` / `无目标价`。原「可做」列移出主表，保留在悬停卡与计数中。
- **分页取舍**：1010×546 真实字体下两行单元格行高 29.62px，加结论、4 KPI、两条工具栏、状态栏与共享脚注后每页 **10 行**（不是任务初稿的 12–13 行）；10 行实测不重叠/不溢出，关键数值列与副行无 `…`。五列均可排序，nil 最后，默认注意力顺序保持待核对→可买→未知→其他。
- **顶部与悬停**：4 KPI 压为 `库存数量`、`库存占用`（成本完整/不完整，悬停提示承接原保守估值/浮盈/成本覆盖口径，未知 `—`）、`可买`、`待核对`；结论条优先可行动机会且不编造数字，保留「核对下一项」、工具栏/chips/选中条/更多菜单/抽屉/操作。库存悬停首行结论改用同一派生规则（如 `可买 · 现价低于目标 79% · 按目标买会抬高综合成本`、`观望 · 待核对(实盘未观测·银行未载)`），其余卡片内容保留，卡片高度仍 ≤700px。
- **回归与边界**：`tests/test_inventory_clarity.py`（9 项）、`tests/test_inventory_reorg.py`、`tests/test_inventory_ux.py` 与 `tests/test_workflow_real_geometry.py` 新增真实字体五列/样例/长名称/大数值/10 行几何用例；全套 307 项 unittest 通过，`tools/check_repo.py` 为 OK，`git diff --check` 通过，worktree `mcp__wuxian__check`（目标 `WuxianCraft`）为 0 errors / 0 warnings / 0 notes。冷渲染/筛选/排序/分页/核对无建链或报价扫描。本 worker 未同步 AddOns、未 load/reload 或操作游戏；真实客户端五列目视、10 行密度、长名称悬停与真实存档数值需 coordinator/玩家验收。完整口径见 [docs/business-ledger.md](../../docs/business-ledger.md)。

## 生产悬停卡原料成本条数值截断修复（0.22.2，Issue #62，基于 0.22.1）

- **问题与实机证据**：0.22.1 实机复核 480 宽生产悬停卡「本次原料成本构成」时，右侧数值栏固定 88px，批次 `#308`（自由行动药剂）显示 `11银80铜 · …`、`1银55铜 · 1…`，占比丢失。实机 `fonts.body` 测量 `11银80铜 · 58.1%` 101.74px、`1银55铜 · 11.3%` 95.18px、`2金35银 · 100.0%` 103.38px、`9金99银 · 9.9%` 91.08px。
- **修复**：共享 `bar()` 新增 `valueWidth`（默认 88），track 宽度改为 `CARD_INNER - labelWidth - valueWidth - 8`，数值栏宽度与 `Fits` 共用该值；生产记录原料行传入 `labelWidth=150`、`valueWidth=118`（track 172），标签/轨道/数值栏互不重叠且不超出卡片。其他卡片保持默认 52/88。`%` 文本格式、成本口径、投料匹配（0.22.1 operationID=0 规则）、筛选排序分页、只读入口与安全约束不变，无新增事件/定时器/SavedVariables/受保护调用，版本统一为 0.22.2。
- **回归与验证**：`tests/test_workflow_real_geometry.py` 使用 `黑口鱼油 ×2` / `11银80铜 · 58.1%`、`1银55铜 · 11.3%`、`2金35银 · 100.0%`、`9金99银 · 9.9%` 及长名称多位数量夹具，断言生产卡片所有显示 `bars[i].lbl`/`bars[i].val` 不含 `…`、宽度不超各自 `_w`、标签/轨道/数值栏均在卡内且不重叠；`tests/test_inventory_ux.py` 断言非生产卡片仍为 52/88。全套 297 项 unittest 通过（6.764s），`tools/check_repo.py` 为 OK，`git diff --check` 通过，worktree `mcp__wuxian__check` 为 0 errors / 0 warnings / 0 notes；这些只是离线回归，未同步 AddOns、未 load/reload 或操作游戏，实机复核需 coordinator/玩家验收。完整口径见 [docs/business-ledger.md](../../docs/business-ledger.md)。

## 生产投料 operationID=0 匹配修复（0.22.1，Issue #60，基于 0.22.0）

- **问题与修复**：0.22.0 的 `Business.ProductionOperation` 把 `0` 当有效操作键，导致同配方/产物/数量的 `operationID=0` 投料跨批次被第一个批次吞并。现在数值 `<= 0`、`nil`、空串/纯空白、去空白后为 `"0"` 的字符串一律返回 `nil` 视为缺少操作键；正数保留，非空且不为 `"0"` 的非数值字符串沿用 128 字符长度限制保留。有效操作键的批次仍必须 `operationID + recipeID + outputItemID + outputQuantity` 全匹配；缺操作键的批次仅与缺操作键的投料按 `time + recipeID + outputItemID + outputQuantity` 同秒回退；一条 consume 只归一个 run，未匹配 consume 仍进入全局原料构成。其余 0.22.0 口径、UI、卡片、排序、分页、只读入口与安全约束不变，版本统一为 0.22.1。
- **实机证据与离线模拟**：真实存档 65 次制作、166 条投料中 47 个批次与 119 条投料的操作键为 `0`；旧逻辑下仅 25 个批次匹配、40 个批次误报「未关联投料」，`#226` 吞并 40 条投料（明细 36419 vs 真实成本 1829，差 -34590），`#308` 的 3 条同秒投料（1180+155+40=1375）显示 0 条。仅把 `0` 视为缺失后按同秒回退模拟：65/65 批次全部匹配、166/166 条投料唯一归属、0 未匹配、0 差额、每批次最多 5 条投料。
- **回归与验证**：`tests/test_production_dashboard.py` 覆盖多个 `operationID=0` 批次按同秒隔离匹配（3 批各 2–3 条同秒投料 + 1 个不同秒批次，逐批 `materialsMatched`/`materialsSum`/`materialsCostDelta == 0`/`unmatchedConsumeCount == 0`）、`"0"`/负数/空串/空白/`nil` 视为缺失、正数与有效字符串键跨秒匹配、`#226` 形态 40 条 legacy 投料不被吞并、`#308` 3 条同秒合计 1375 差额 0，以及 300 个 `operationID=0` runs + 900 consumes 的报告加视图 `os.clock < 100ms`。全套 297 项 unittest 通过（7.469s），`tools/check_repo.py` 为 OK，`git diff --check` 通过，worktree `mcp__wuxian__check` 为 0 errors / 0 warnings / 0 notes；这些是离线回归，未同步 AddOns、未 load/reload 或操作游戏，实机存档复核与客户端看门狗仍需 coordinator/玩家验收。

## 生产页制作成本与历次记录（0.22.0，Issue #58，基于 0.21.1）

- **全部历史只读归档**：生产页不再只列 remaining>0 的 crafted 批次和四个剩余 KPI，改为「结论 → 4 KPI → 成本图表 → 筛选/排序/7 行分页」。当前角色所有有效 crafted 批次都可查，含剩余为 0、旧无 evidence、成本未完整、暴击和多产记录；只读「去选品」，不生成计划或自动制作。
- **独立数据路径**：`ns.GetProductionReadOnlyReport()` 只取 `ns.PeekInventoryChar()`，`Business.ProductionReport` 与后续派生均不改 lots/entries。生产记录本体不调用 `GetInventoryChar()`、库存报告、价格表或产业链；全局顶部状态栏仍使用原有轻量经营/库存摘要，不属于生产数据源。没有新增 SavedVariables 字段或 DB 初始化。
- **投料关联**：优先按 `operationID + recipeID + outputItemID + outputQuantity` 匹配 `craft_consume`；双方缺 operationID（`<= 0`、空串、去空白后的 `"0"` 均视为缺失，见 0.22.1）才回退同秒及相同配方/产物/数量。run 按 time/id、entry 按 id 贪心匹配，一条 consume 只归一次。未匹配 consume 仍计入全局近 7 日原料构成；材料明细合计与批次成本不一致只提示差额，以批次为准。
- **未知与加权口径**：`costComplete = totalCost ~= nil and evidence.costComplete ~= false`，`knownCost = totalCost or knownConsumedCost or 0`。未完整 run 没有有效单件成本，不按 0，也不参加同产物上一条完整 run 的涨跌或单件趋势。近/前 7 自然日沿用 `CalendarReport.DayStart`，趋势只取完整 run，按 `ΣtotalCost/Σquantity`；样本不足或前期为 0 保持「—」。在库 KPI 只汇总 remaining>0 的 remainingCost，未知批次另计。
- **图表与表格**：近 7 日 7 柱按 knownCost 汇总，未完整日标 warning 色；原料构成取窗口内全部 consume，按金额降序、ID 破并列，Top 5+其他，总额为 0 不伪造条。全部/近 7 日/未完整/在库计数不随筛选变化；时间、单件、总成本、剩余可排序，nil 永远最后，主值并列按 time desc、id desc。每页 7 行，切筛选/排序回首页，数据变少夹紧页码，空态仍显示 1/1。
- **生产悬停卡**：复用 480 宽 `WuxianCraftCardV5` 和现有对象池，显示品质标题、完整/未完整与暴击/额外、首行结论、总/已知成本、单件、剩余/产出、剩余成本、匹配材料 Top 5+其他、缺明细与差额，以及时间、配方和批次脚注。翻页、切筛选/模式、离开行与关窗清旧卡；hover 不搜索、不写库、不发聊天或调用保护 API。
- **固定控件与安全**：日柱、构成条和 7 行表均预建，Render 只改属性/显隐；不新增事件、轮询、`NewTicker`、`OnUpdate`、受保护调用、`.toc` 文件或自动动作。账本/FIFO/定价、其他页面及 `WB:Expose` 语义不变，版本自 0.22.0 起统一（当前 0.25.0）。
- **验证与边界**：`tests/test_production_dashboard.py` 用真实 Lua 覆盖关联/旧回退（含 0.22.1 的 `operationID <= 0`/`"0"` 缺失回退与 `#226` 形态回归）、consume 唯一归属、全部历史、未知成本、日界、加权趋势、Top 5、筛选排序分页、结论/KPI、只读入口、卡片生命周期、静态安全，以及 300 runs + 900 consumes（正数键与 `operationID=0` 两种形态）报告加视图 `os.clock < 100ms`。真实字体夹具以 65 条合成 run 覆盖四位 chips、箭头、暴击/额外、各列、图表/KPI/脚注和卡片槽位，重复 Render 不增加 frame/font/texture。最终全套 297 项 unittest 通过（7.469s），`tools/check_repo.py` 为 OK，`git diff --check` 通过，worktree `mcp__wuxian__check` 为 0 errors / 0 warnings / 0 notes；这些只是离线回归，不是客户端看门狗实测。本 worker 未同步 AddOns、未 load/reload 或操作游戏；真实 65 次制作/166 条投料、屏幕目视、交互和看门狗仍需 coordinator/玩家验收。完整口径见 [docs/business-ledger.md](../../docs/business-ledger.md)。

## 备料页四层渐进披露（0.21.0，Issue #55，基于 0.20.0）

- **只改备料与库存悬停**：今日经营、选品、生产、销售、复盘不变；复用 `DashboardUI` 和 `Dashboard.InventoryHealth`，不改账本、FIFO、定价、未知成本、报告或 `WB:Expose("inventory")`，不新增 DB 字段。
- **L0 行动**：结论按「空库存 → 待核对 → 成本/估值不完整 → 可买 → 健康」；4 KPI 是已知占用、保守估值/浮盈、成本覆盖、待核对。「核对下一项」仅在当前筛选/排序中循环选中并翻页，不搜索、不写库、不开抽屉、不建链；无可核对项时禁用。
- **L1 决策表**：10 列压为原料、实盘/台账、状态、当前价→目标买价、可做、持仓成本 6 列，每页 12 行。全部/待核对/可买/成本未知 chips 只筛只读报告并重置页码；默认「置顶 → 待核对 → 可买 → 成本未知/缺价 → 其他」，同级按报告原顺序稳定排序。六列均可排序，nil 始终放后，可显式回注意力排序。可买/高价空间分别以 target 为分母，缺价/未知不按 0。
- **L2 悬停结论**：库存卡标题下首行显示待核对、成本未知、缺价、可买或不建议追价；原指标、批次、价源、估值、产业链和脚注保留。首屏/筛选/排序/翻页/核对不建链，仅单行悬停继续走 `Inventory.EnsureChainFields`；制造和商人卡不变。
- **L3 抽屉与菜单**：选中条提供记采购、期初/盘点、置顶、移除。右侧抽屉打开时主表 compact 至 690，确认直接调用 `RecordManualPurchase` / `StocktakeInventory`，参数和错误原因与直接调用一致；成功关闭刷新，失败保留且不写库，取消/Esc/切阶段/关窗清瞬态。光标填入与 Journalator 导入收进「更多 ▼」，只在显式点击执行；光标操作只读，不使用、移动或清空物品。
- **0.21.1 实机字体修正**：ARKai_T 15px 下为四个激活 chips 的计数和 ` ●` 留足宽度，覆盖 114/9999 两种计数；「可做(次)」缩为「可做」以容纳升降箭头，次数仍由单元格和 tooltip 表达；采购/盘点全部 hint 使用不超过 250px 的短文案并保留 18px 控件余量。「更多 ▼」仍在 x=918，版本号统一升级以让热加载重建旧 frame。
- **验证与实机边界**：专项真实 Lua 回归覆盖筛选排序、分页核对、直接写库逐字段等价和固定对象复用；真实字体桩检查 1010×546、六列、长名称/大数值、抽屉和菜单。真实 2699 节点/2301 配方/28 关注快照的 Lupa 离线中位数为冷开 28.267ms、热 Render 25.612ms、失效后 25.002ms，动作组无建链/搜索且 UI 对象数不变；这不是客户端看门狗实测。未同步 AddOns、未 load/reload 或操作游戏；coordinator/玩家需完整重启后验收真实字体、遮挡、AH 行点击、采购/盘点持久化、光标只读行为与看门狗。

## 图表化经营驾驶舱（0.20.0，Issue #53，基于 0.19.3）

- **信息层级**：今日与复盘统一为「结论 → 4 KPI → 图表证据 → 行动/风险」；选品、备料、生产、销售增加紧凑摘要，但原表格、筛选、排序、分页、悬停、点击搜索/选品、记成交、抽屉和跳转全部保留，窗口仍为 1010×546。
- **共享派生**：`Business.CalendarReport/GoalProgress/TodayConclusion/ProfitComposition/SKUProfitRanking/AgeDistribution` 与 `Dashboard.InventoryHealth/ProductionSummary/CraftSummary` 只读本轮经营、轻量库存和现有评估。自然日 7 日与旧滚动 `week` 分开（0.25.0 起 `week` 统一为含今日 7 个自然日），前 7 日无记录不显示环比；周转仍要求至少跨 3 个自然日。没有新增 SavedVariables 字段或财务公式。
- **共享控件**：固定容量 KPI 卡、真实百分比进度条、自然日双系列柱图、零轴正负排行、100% 构成条、库龄条、结论条和销售小柱图。只在 UI 构建/`UI_VER` 重建时创建 frame/texture/font，Render 不创建新对象；空态后有数据会恢复全部标签。目标过高不压扁柱体，正负跨度共用绘图区内零轴，缺价/未知成本不补 0。
- **今日与复盘**：今日保留无成交优先结论、四个待办与真实空态，无时间依据不预测剩余时间；复盘显示自然日 7 日/累计表现、成本数量覆盖、Top 6、库龄与数据质量。构成仅使用成本完整成交，有亏损不画负宽；排行排除未知成本并显示排除数。
- **其他页面**：选品摘要各字段同属利润冠军行且不重跑 `EvalAll`；备料复用轻量报告且首屏零建链；生产只计真实 crafted 剩余批次，全缺价为「—」；销售保留 compact 抽屉与自然日小柱图。
- **验证**：共享模型/控件与页面测试通过 Lupa 执行真实 Lua；真实字体桩覆盖全阶段、抽屉、有数据页面和图表可见性，检查重叠、溢出、截断、负宽及空态恢复。暗色分类色板通过可计算 CVD/对比度校验。同一 28 关注/2301 配方快照五次 A/B 中，0.20.0 冷渲染约 28.35–53.53ms，低于 150ms 建议；制造热渲染较同脚本 0.19.3 约 +1.70ms，其余详细数值见 [docs/business-ledger.md](../../docs/business-ledger.md)。
- **边界**：不新增轮询、`NewTicker`、`OnUpdate`、受保护调用或自动动作；非库存页和库存首屏不建链，`EvalAll` 不逐配方建链。本 worker 未同步 AddOns、未 load/reload 或操作游戏；真实客户端字体、六行排行、图表、点击链、自动同步日界和看门狗需 coordinator/玩家完整重启后验收。

## 库存首屏、制造评估与悬停按需产业链（0.19.3，Issue #51，基于 0.19.2）

- **问题**：`Workflow.GetReports` 在库存模式仍调用完整库存报告，28 关注实测会物化 490 items / 592 requirements / 513 exposure；`EvalAll` 还会为全部 2301 条配方同步 `Chain.EvaluateRecipe`。0.19.2 的真实快照回归只有默认单关注，且旧测试明确要求库存模式建完整链，遗漏了这两条超时路径。
- **库存首屏零建链**：所有模式的状态栏与库存页统一使用 `ns.GetInventoryReadOnlyReport({ skipChain = true })`，`RenderInventory` 没有共享报告时也走同一路径；首屏和 `InvalidatePrices()` 后的下一次可见 Render 都不调用 `GetChain`。
- **悬停补水与缓存**：`Inventory.EnsureChainFields` 只对带运行时 `_chainPending` 标记的轻量行，在 `RowTooltip` / `ShowRowTooltip` 中调用 `Chain.Get` 与 `Chain.LeafShares(chain, id, 3)`；身份、下游数/示例、在售、纯自制、最佳取得、原因、替代路线、叶子占比与完整报告共用同一填充函数。弱键缓存按行 + 当前价格表身份复用，价格失效后自动重算；缺失纯链保持 `nil` / `—`。
- **EvalAll 不建链**：`EvalAll` 不再 `GetChain` 或逐配方 `Chain.EvaluateRecipe`，基础 `ev` 字段、顺序、`known` 重算和 `EvalResult` 不变；制造/选品悬停只对被悬停配方调用一次 `Chain.EvaluateRecipe` 并缓存于该评估行，`report/live/active/conservative` 冷启动与失效后都不做配方链。
- **公开接口**：无参 `ns.GetInventoryReadOnlyReport()`、`ns.GetInventoryReport()`、`WB:Expose("inventory")` 仍返回完整链字段，`Expose("inventory")` 忽略外部 `skipChain`。
- **离线证据（真实 2699 节点 / 2301 配方 / 28 关注，五次中位数，`os.clock`，仅供量级参考）**：库存冷整窗 75→17ms、失效后 39→17ms；制造冷整窗 121→28ms、失效后 98→32ms；库存首悬停约 32ms、失效后约 13ms；制造首悬停约 35ms、失效后约 13ms；重复悬停约 0–1ms。0.19.2 与 0.19.3 的 `EvalAll` 全部非 `chain` 字段及 `report/live/active/conservative/inventory` 输出逐字段 diff 为 0。
- **回归口径**：真实 28 关注固定覆盖共享下游 `13468`、多替代路线 `3577`、未知环 `7076` 与高频叶子/中间品；断言轻量/完整行非链字段相同、悬停链字段相同、重复悬停复用、失效重算、缺失值 `—`，并以 `GetChain` / `EvaluateRecipe` / `Chain.Get` / `LeafShares` 调用次数代替墙钟门槛。
- **边界与实机复验**：不新增轮询、`NewTicker`、`OnUpdate`、分帧、受保护调用、自动交易或 SavedVariables 字段；0.19.0/0.19.1 同步与会计口径不改。完整重启后的库存/制造首屏、失效后 Render 与各类悬停仍需 coordinator/玩家复验，本 worker 未同步 AddOns、未 load/reload 或操作游戏。

## 冷启动渲染预算与惰性产业链（0.19.2，Issue #49，基于 0.19.1）

- **问题与预算**：0.19.1 实测热加载后首次 `/zzlr 销售` 在 `BuildChain` 的 requirements 展开处 `script ran too long`，冷启动 `ns.ToggleWindow(true)` 在 `ChainNumber` 处超时；冷 `GetChain` 约 157.3ms（2699 节点）、冷报告约 187.2ms、冷 `GetPriceMap` 约 42.9ms，客户端看门狗约 200–250ms。目标是冷整窗 Render ≤100ms、热 ≤50ms，覆盖 `/zzlr 销售`、`/zzlr 今日`、`/zzlr 复盘`、`/zzlr 库存` 首次打开与 `InvalidatePrices()` 后的 Render。
- **按需计算**：`topology.exposure`、`chain.items`、`chain.requirements` 改为 `__index` 惰性构建并 `rawset` 缓存，只有被 `Chain.Get` / `Chain.LeafShares` / `Chain.EvaluateRecipe` / 库存报告查询的物品才展开；`recipeMetrics` 保持原有按行缓存。收敛循环仍一次算出 `costs/depths/selected`，`nodeCount/recipeCount/iterations/converged`、`Chain.Get` 全部字段、替代路线、叶子排序与 tie-break（成本→深度→配方序号）不变，requirements 改为显式栈迭代展开并保留 `depths[reagent] < depths[id]` 环防御（400 层深链回归覆盖），缺价不按 0。
- **非库存页面不建链**：`Workflow.lua` 的状态栏与今日/生产/复盘/销售页改用 `ns.GetInventoryReadOnlyReport({ skipChain = true })`，只取成本/实盘/批次字段，完全不调用 `ns.GetChain`；无参 `ns.GetInventoryReadOnlyReport()`、`ns.GetInventoryReport()` 与 `WB:Expose("inventory")` 仍返回完整报告，`Expose` 会忽略外部传入的 `skipChain`。
- **价格失效**：`InvalidatePrices()` 仍清空价格与产业链缓存，拓扑按数据引用保留；失效后只有被查询的物品才重建明细，非库存页面渲染不再触发任何建链。收敛循环的“输入未变则跳过”在离线 A/B 中无可测量收益，已回退，不引入额外复杂度。
- **离线证据（真实 2699 节点快照，`os.clock`，仅供量级参考）**：冷 `GetChain` 约 99→31ms，失效后约 29→12ms；冷整窗 Render 非库存页约 78–85→13ms、库存页约 77–81→46–49ms；失效后整窗 Render 非库存页约 39–41→11–12ms、库存页约 40–41→30–39ms；热 Render 约 10ms 不变。0.19.1 与 0.19.2 全量 2699 节点字段、requirements、叶子、替代路线与叶子占比逐字段 diff 为 0。
- **回归口径**：不用脆弱墙钟门槛，改断言 `GetChain` 调用次数与物化节点数（冷建链物化 0 个、完整报告只物化被关注物品及其叶子占比覆盖的产品、非库存 Render 调用 0 次）。既有 198 项随版本断言更新后须一起保持全绿；真实客户端是否落入预算、含环/多路线/共享原料物品的悬停卡数值仍需 coordinator/玩家复验，本 worker 未执行 load/reload 或实机计时。

## 自动同步性能与可取消去抖（0.19.1，Issue #47，基于 0.19.0）

- **seller 名称索引**：`Business.MapSellerInvoices` 不再对每张 seller 发票全表扫描 `WuxianCraftData.items`；首次需要按名称解析时只扫描一次，建立“归一化名称 → 唯一 itemID / 歧义标记”索引。模块级运行时缓存按 `items` 表引用 `rawequal` 失效，不写 SavedVariables、不改 `WuxianCraftData`。解析优先级仍是 `itemLink` → 显式 `itemID` → 唯一精确归一化名称；`item_link` / `item_id` / `unique_name`、`unresolved_item_name` / `ambiguous_item_name`、过滤顺序、去重键和计数语义不变，不做模糊或跨物品猜测。
- **真正可取消的尾随去抖**：`ScheduleJournalatorSync` 优先以 `C_Timer.NewTimer(0.5, callback)` 保存 `cbObject`，新事件先 `Cancel()` 旧对象再安排新回调；仅当 `NewTimer` 不存在时回退 `C_Timer.After`。真实客户端 `After` 返回 nil，不能作为取消句柄。回调触发先清空 `ns._journalatorSyncTimer`；被取消回调不执行 buyer/seller/TSM 同步。事件集合、0.5 秒延迟和 buyer → seller → TSM 顺序不变。
- **实测目标与非目标**：Issue #47 实测 0.19.0 重复同步约 985ms，其中 `MapSellerInvoices` 约 965.6ms，根因是 93 张 seller 发票 × 2000+ 物品逐张扫描。0.19.1 目标是消除该重复扫描，使一次映射最多建立一次物品索引；离线断言用 3000 物品与 26 张发票记录扫描次数，不以脆弱墙钟计时代替。`MapTSMSales`（实测约 9.6ms）和跨来源去重（约 2.1ms）不是本版重构目标；不修改 TSM/Journalator、不新增轮询/NewTicker/OnUpdate、延时重试、受保护调用或自动交易。
- **安全与回归**：版本 0.19.1；`business.version=1`、`inventory.version=1`、`SavedVariables: WuxianCraftDB` 与 `WB:Expose` 不变。专项回归覆盖索引一次扫描与引用失效、同名同 ID/歧义/未收录、链接和显式 ID 优先、其他 realm 过滤、去重、真实 `After=nil` 下六个事件只同步一次、取消回调不写库及 `NewTimer` 缺失回退；既有 196 项随版本断言更新后须一起保持全绿。真实客户端耗时与连续邮件/AH 事件时序仍需 coordinator/玩家复验。

## 自动销售同步（0.19.0，Issue #45，基于 0.18.1）

- **自动来源与触发**：复用 `Inventory.lua` 现有事件框和 `_journalatorSyncTimer`，在 `ADDON_LOADED`（WuxianCraft/Journalator）、`PLAYER_LOGIN`、`PLAYER_ENTERING_WORLD`、`MAIL_INBOX_UPDATE`、`MAIL_CLOSED`、`AUCTION_HOUSE_CLOSED` 后只保留一个 0.5 秒可取消尾随去抖。回调依次同步 Journalator buyer 入库、Journalator seller 成交、TSM Auction 成交，销售固定先 Journalator 后 TSM；手工「记成交」与「导入卖家成交」继续保留，手工导入与自动路径共用映射、`Business.CommitSale`、`business.imported` 去重。
- **安全与状态**：只读 `Journalator` 和当前 realm 的 `TradeSkillMasterDB`，第三方未加载、无记录、读取失败、角色/realm/阵营不可验证均安全跳过；不写第三方表/文件，不新增轮询、第二个销售计时器、延时重试链、安全链 hook、受保护 API、SavedVariables 字段或自动交易动作。销售页显示 `自动同步：Journalator +N · TSM +M · 重复 D · 跳过 S`；窗口可见才调度一次已有渲染，隐藏时不渲染、不自动打开窗口，今日与复盘下次渲染读取新流水。
- **TSM CSV 口径**：读取 `TradeSkillMasterDB["r@<realm>@internalData@csvSales"]`，字段为 `itemString,stackSize,quantity,price,otherPlayer,player,time,source`；有/无表头及 CRLF/LF/CR 均可。仅收当前角色、`source="Auction"`、合法 `i:<id>`、正整数 stackSize/quantity/price/time；其他 realm、角色、Vendor/Trade、坏行和非法字段逐条跳过。`price` 是每件净收入，`net=price×quantity`；聚合行的 `quantity` 是总件数，不用 `stackSize` 代替。
- **《无限》realm 映射**：`r@<realm>@internalData@csvSales` 的候选依次为库存身份、realm API、公开 GameRules、Journalator realm，且过滤 `unknown` / `unknown-realm` 占位；仅精确键读取，不枚举猜测。《无限》TSM 不用 `GetRealmName` 直接定域，而按 `C_GameRules.IsGameRuleActive(Enum.GameRule.*Ruleset)` 映射：Hardcore 优先 `Hardcore`，RP+PvP 为 `Roleplay PvP`，RP 为 `Roleplay`，PvP 为 `PvP`，均 false 为 `Normal`。只有公开 API、三个枚举与布尔查询全部可用时添加；缺失、异常或非布尔结果不添加，不调用 TSM 内部模块/全局 API。
- **TSM CSV 落盘时机**：只读核实 TSM `Accounting.lua` 仅在 `HandleLogout`（`Lifecycle.EVENT.LOGOUT`，登出或 `/reload`）调用 `Transactions.SaveData()` 把 `csvSales` 写回 `TradeSkillMasterDB`；会话新成交只进 TSM 内存，不即时更新 SavedVariables。Journalator seller 仍随邮件/AH 事件实时入账；TSM 要等下一次 `/reload` 或登录才读到落盘记录，之后与已入账 Journalator 流水跨来源去重。不新增轮询、不 hook/修改 TSM、不读取其内部内存流水。
- **推导而非实际收据**：TSM 不提供实际 gross/手续费/faction。按 `WuxianCraftData.feeRate`（缺省 0.05）从 net 反解整数 gross，优先满足 `fee=floor(gross×rate+0.5)`；取整边界无精确解时选误差最小值并强制 `fee=gross-net`，始终保住 TSM 净额。流水标 `source="tsm"`、`feeSource="tsm_inferred"`、`feeEstimated=true`，销售页显示 `TSM*`；AH 只在 `UnitFactionGroup("player")` 为 Horde/Alliance 时记为对应阵营，并标 `ahSource="character_faction"`、`ahInferred=true`，绝不标 actual 或按当前查看 AH 猜测。
- **双向去重**：来源内使用稳定 `journalator:` / `tsm:` 键；跨来源按同角色、同 itemID、350 秒含边界窗口、总净额每件最多 1 铜容差及精确数量匹配。一个 TSM 五分钟聚合行可匹配多条 Journalator 流水；反向时 TSM 聚合行提供一次性数量容量，Journalator 可部分/全部匹配，不允许同一流水或数量重复挡住其他候选。两方向重复扫描均幂等，只跳过新候选，不改写、删除或把已有 TSM 推导流水升级为 actual。
- **会计与未计项**：两来源都复用原子 FIFO、未知成本、不可变流水和失败回滚；未知库存成本不当作 0，完整利润仍保持 `nil`。押金/上架费仍不计；Vendor/Trade 不冒充 AH 销售；退款/冲正、跨服/跨阵营历史、无全局唯一交易 ID 导致的合法同键记录折叠仍未解决。推导 AH 是角色阵营证据，不等于实际成交位置证明。
- **回归与未验证项**：`tests/test_business_auto_sync.py` 24 项真实 Lua 回归覆盖 CSV、推导数学、过滤、《无限》真实探针与五种 GameRules realm、API 缺失/异常、占位 realm、FIFO/回滚、聚合数量、双向顺序与容差边界、无点击事件触发、失败安全、状态/今日/复盘更新、可见渲染和静态安全；其余版本/几何测试同步更新。本轮未同步游戏 AddOns，未 load/reload/操作游戏；真实 realm 键、角色阵营、TSM 五分钟聚合、真实 Journalator/TSM 数据下的双来源去重、持久化、1010×546 布局及完整重启仍需 coordinator/玩家只读验收。完整字段与验证清单见 [docs/business-ledger.md](../../docs/business-ledger.md)。

## 渲染性能修复（0.18.1，Issue #43，基于 0.18.0）



- **单次刷新只建一轮报告**：`ns.Render` 创建仅在本次调用内存活的本地报告上下文。`today/produce/review` 的全局状态栏与页面共享一次 `ns.GetBusinessReadOnlyReport()` / `ns.GetInventoryReadOnlyReport()`；`inventory/business` 阶段状态栏复用页面原 getter 的同一份报告。`SetMode`、`Render(true)`、版本重建各只执行一轮；下一次 Render 必定重建，不保存跨事件快照、不新增 SavedVariables。
- **库存目标按配方索引**：完整库存报告只扫描 `WuxianCraftData.rows` 一次，建立“解析后的原料 ID → 相关配方”关系，每个配方材料只解析一次，不再由 28 个关注原料各自全表扫描 2301 条配方。索引仍按原料原始键查价格、按原顺序累加其他材料成本；目标买价、保本价、保守净值、可做次数、跳过数、产业链、未知 `nil`/`—` 与 FIFO 口径不变。
- **兼容与安全**：公开 `Inventory.ComputeTargets` 保留原算法；非法/空目标 ID 仍走原扫描路径，带 `args.item` 的单物品报告继续按需计算。无写入、无轮询、无延时重试、无受保护调用、无自动交易/制作；`WB:Expose` 语义不变。
- **回归与边界**：`tests/test_workflow_render_perf.py` 用 spy 证明单次流程 Render 的经营/库存报告各只构建一次、下一次 Render 缓存失效，库存/销售状态栏与页面不重复构建，`SetMode` 只执行一轮，并验证 0.18.0 窗口热加载重建为 0.18.1。另以 28 个关注原料 × 2301 条配方、混合数字/字符串/非法 ID、原始字符串价格键、未知价格与材料顺序的有效/无效配方，对索引报告和旧 `ComputeTargets` 逐项深度比较，并用解析调用上限代替脆弱计时。全套 172 项通过；真实客户端耗时与热加载时序未在游戏内复验，本轮未同步或 load/reload 游戏。

## 六阶段经营流程驾驶舱（0.18.0，Issue #41，基于 0.17.2）

- **六阶段顶栏**：同一 1010×546 窗口顶部改为「今日经营 / 选品 / 备料 / 生产 / 销售 / 复盘」，左侧保留标题与当前拍卖行，右侧保留「部落/联盟/中立」选择器；点击只切换 UI。内部模式仍为 `craft/vendor/inventory/business`，新增 `today/produce/review`；「选品」页内以子签「制造配方 / 商人套利」完整复用原两种表格与点击链，「备料」原样复用原料库存页（布局、480 宽悬停卡、行点击搜索均不变）。
- **全局紧凑状态栏**：所有阶段顶部显示「今日净回款 / 目标1000金 ｜ 完整利润（或已知利润+成本未完整）｜ 库存占用（已知值，成本未完整时标注）｜ 待办数」。数据只来自 `ns.GetBusinessReadOnlyReport()` / `ns.GetInventoryReadOnlyReport()`（即 `WB:Expose("business"/"inventory")` 同一 peek 路径），空存档绝不初始化 `business`/`inventory`；未知不按 0，长文本按宽度截断。
- **今日经营首页**：`/zzlr` 无参数默认今日经营（窗口已打开时仍为开关），窗口不自动弹出。待备料=实盘未知或账实不一致的关注原料数；待生产与待记销售没有可推导数据源，恒显示「—」并说明，不伪造计划；待复盘=未知成本/无销售数据/周转样本不足提示数。各待办带「去备料/去生产/去记销售/去复盘」入口；最近成交只列已有流水。
- **生产骨架页**：只展示库存报告中 `source="crafted"` 且剩余>0 的真实批次（剩余/产出、时间、已知成本与完整性）；无批次显示明确空态与「去选品」。不生成生产计划、不自动制作、无受保护调用。
- **销售主表+按需抽屉**：默认只显示工具栏（记成交 / 导入卖家成交 + 状态）与 12 行主表；「记成交」打开右侧 296 宽抽屉，含物品ID/数量/总价/单价/AH/实际费/备注/操作ID、记成交、带入库存选中与默认手续费说明，标签完整不截断。抽屉打开时主表缩至 690 并隐藏 AH/来源/操作ID/备注列，关键列不被遮挡；成功记账关闭抽屉，失败保留输入。自动操作 ID 续成与双击去重不变；行点击只带物品并开抽屉，不搜索；Journalator 导入仍仅显式按钮触发并显示扫描/新增/重复/忽略/跳过计数。今日/7日/累计紧凑汇总保留。
- **只读复盘**：今日/7日/累计、SKU、库龄/周转与数据质量提醒集中在复盘页；未知字段保持 `—`，无输入框、无写操作；口径行保留 ASCII `-`：`实现利润=净回款-已匹配FIFO成本`。
- **命令路由**：`/zzlr 今日|home|today`、`选品|pick`、`制造|craft`、`商人|vendor`、`库存|inventory|备料|stock`、`生产|produce`、`销售|经营|business|sales`、`复盘|review`；`/zzlr 数据`、`/zzlr 同步` 与旧命令全部保留。
- **只读小改动（已测）**：`Inventory.lua` 新增 `ns.PeekInventoryChar`（原 expose 内部 peek 的具名只读入口）与 `ns.GetInventoryReadOnlyReport`；`Business.lua` 新增 `ns.GetBusinessReadOnlyReport`，且 `PeekBusinessChar` 改用库存 peek 快照——此前 expose 只保证不初始化经营存档，现在空存档时连 `inventory` 也不创建。`Business.lua` 销售/FIFO/导入计算语义与 Journalator 解析完全未改；无新 SavedVariables 字段。
- **真实字体重排**：按运行中客户端 `GameFontNormalSmall`（ARKai_T、size 15）实测字高 14.769 重排：状态条 y=-25、sub y=-40，所有子页内容顶不低于 -56；制造整体下移 4、商人输入区下移 6、库存操作区下移 7。「制造配方 / 商人套利」子签移到顶栏 x=616/704 的空隙（20 高），不再与筛选区争位置；静态标签按实测字宽补足，不缩小字号。今日待办按钮使用显式完整中文「去备料/去生产/去记销售/去复盘」，不按 UTF-8 字节截取。
- **回归与实机边界**：`tests/test_workflow_cockpit.py`（10 项）覆盖六阶段几何、命令路由、完整待办按钮及路由、空态不编造、状态/复盘未知值、生产只列真实批次、状态栏不写存档、热加载旧控件隐藏与静态安全；`tests/test_business_ui.py`（13 项）覆盖抽屉默认隐藏/标签完整/不重叠、操作 ID 续成去重、成功关闭失败保留、空表首笔成交列恢复、抽屉打开时翻页/Render 可见性、显式导入计数、主表与抽屉不遮关键列、版本重建、行点击不搜索；`tests/test_workflow_real_geometry.py`（2 项）用真实字高/字宽检查七阶段及打开抽屉的可见控件不重叠、不溢出。全套 165 项通过。本轮未同步、不 load/reload 游戏；六阶段与抽屉目视、实机交互和真实导入仍需玩家验收。

## 热加载界面版本重建修复（0.17.2，Issue #39，基于 0.17.1）

- **根因与修复**：热加载时主文件可能先在新窗口调用旧版模式入口，留下带旧 `_businessVer`/`_inventoryVer` 的子 frame；新版 Apply/Render 原先只检查 frame 是否存在，绕过 Make UI 内已有版本守卫。现 `ApplyBusinessMode`/`RenderBusiness` 与 `ApplyInventoryMode`/`RenderInventory` 均在 frame 缺失或版本不等于当前 `UI_VER` 时调用对应 Make UI，由其隐藏旧 frame 并重建。
- **保留行为**：0.17.1 经营输入标签布局与 ASCII `-` 不变，库存布局、销售/FIFO/采购/制作逻辑、Data 和第三方插件均不改；不新增轮询、受保护调用、自动动作或安全链 hook。
- **回归与实机边界**：真实 Lua 测试分别经经营/库存 Apply 与 Render 入口喂入旧版本 frame，检查旧 frame 隐藏、新 frame 与版本、经营完整输入标签及 ASCII 负号、库存 15 行。未同步或 load/reload 游戏；从已加载 0.17.0 热升级到本版的实际时序与玩家屏幕仍需合并同步后复验。

## 经营账本 UI 可读性修复（0.17.1，Issue #37，基于 0.17.0）

- **完整输入标签**：第一行 `物品ID/数量/总价/单价/AH/实际费/备注` 标签宽改为 `60/38/38/38/24/56/38`，覆盖客户端实测字宽并留余量，也完整通过离线 stub 的文本宽度检查。对应输入框宽为 `70/46/72/64/52/66/102`，标签与输入保持 4px、字段间保持 8px；标签 y=-117、输入 y=-111 不变。「记成交」仍在 x=858、宽 138，右缘 996；第二行操作 ID、导入、带入库存与默认手续费说明原位置不变。
- **字体兼容负号**：复盘第 3 行展示为 `实现利润=净回款-已匹配FIFO成本`，使用 ASCII `-`，不再使用客户端字体缺字的 U+2212。`Business.lua` 的销售、导入、FIFO、聚合逻辑和 Data 文件均未改动。
- **回归与实机边界**：真实 Lua 测试记录并检查第一行标签引用、完整文本、客户端实测宽度、输入可用宽度、两行控件无重叠/不越界及按钮右缘，同时检查 ASCII 负号与 0.17.1 版本。本轮不同步、不 load/reload 游戏；新布局和负号需在合并同步后由玩家目视复验。

## 销售回款账本与真实利润闭环（0.17.0，Issue #35，基于 0.16.0）

- **第四模式与手工成交**：同一 1010×546 窗口新增「经营账本」，`/zzlr 销售`、`/zzlr 经营` 或 `business|sales` 显式打开，不自动弹窗。物品/数量/总价或单价/部落·联盟·中立/可选实际手续费/备注/操作 ID 齐全后，点击「记成交」才写 `business.version=1`。默认手续费按数据费率四舍五入到铜，实际值优先；操作 ID 防双击重复记账。成功记账后不改任何成交字段时保留原 ID 供双击去重；修改物品/数量/总价/单价/AH/实际费/备注任一项后，仅在仍使用自动 ID 时续成未使用的新 ID，玩家手填 ID 不被覆盖。
- **Journalator 卖家显式导入**：阶段 0 的源码和字段只读核实见 [docs/business-ledger.md](../../docs/business-ledger.md)。按钮只读 seller 发票的 `itemLink/count/value/consignment/time/source`；纯金币 seller 邮件没有 `itemLink` 时，按 itemLink → 有效 `itemID` → `WuxianCraftData.items` 唯一名称的顺序解析，未收录或同名多 ID 跳过并计数。按当前角色与 Journalator realm 域过滤；`source.faction` 能映射部落/联盟时成交 AH 取该阵营，与当前查看的 AH 无关；无法映射（缺失/未知/中立）才跳过。缺字段、buyer、过期、撤单均不导入。无新事件、无轮询、不修改 Journalator，仍需玩家用一笔已知成交人工验收。
- **原子 FIFO 与未知成本**：复用 `Inventory.AllocateFIFO`，成交扣减相应批次并写 `sale_out`、不可变 `sales` 流水。库存不足只匹配已有批次，其余记未知；未知批次/缺口不按 0、不造负库存。全部写入先预检，真实表写入失败也回滚批次、计数器和流水。
- **真实利润与复盘**：今日/近 7 日/累计、SKU、库龄、已知成本占用、日均销量与简单周转。完整实现利润=净回款−FIFO COGS；有未知成本时展示「已知利润」并标成本不完整，不把部分值冒充完整净利。库龄≥30天标长期未售，周转至少跨 3 个自然日才估算，否则 `—`；押金/上架费未计。
- **只读 expose**：`WB:Expose("business")` 返回只读经营报告，不创建经营存档。旧 `inventory`、采购/制作自动归档、制造/商人计算、三拍卖行、库存点击搜索与图形悬停卡全部保留。
- **验证边界**：`tests/test_business_sales.py` 与 `tests/test_business_ui.py` 使用合成数据覆盖费用、去重、FIFO、原子失败、导入过滤/去重、聚合、库龄/周转、UI 几何和静态安全。没有 sync/load/reload 到游戏，没有点击真实导入/记账按钮；新增 `.toc` 文件需玩家完整重启，真实成交映射、持久化和屏幕目视仍待验收。

## 原料库存体验优化（0.16.0，Issue #33，基于 0.15.0）

- **行点击精确搜索**：原料行 `OnClick → ns.ClickInventoryRow → ns.SearchInAH`，只按该行原料名复用制造/商人现有 Auctionator `MultiSearchExact("WuxianCraft", {name})` 与原生购买页回退。选择当前行、失败/未开拍卖行同步提示；不走 `ClickRow`，不打开配方/制作面板，不买卖、不聊天，不新增 `C_Timer` 重试或轮询。
- **480 宽图形悬停卡**：库存报告带 `inventoryItem=true`，进入制造/商人共用 `WuxianCraftCardV5` 的 Tile/分区/条形/斑马纹/对象池。顶部突出实盘/台账差异、目标买价与可做次数；随后展示账实一致和成本完整条、价格/估值/目标网格、批次数量占比条及前两批明细、产业链下游与前两条叶子成本占比条。长名称和各列按自身宽度截断，脚注换行并夹紧屏幕；缺价、未知成本、未知占比显示 `—/未知`，不调用会把 nil 变 0 的格式化函数。
- **页面分区与对齐**：1010×546 不变，关注/操作输入分两条浅色操作带，状态文本独立一行且宽 610，表头下移并保持 10 列；15 行改为 20px 行高、21px 行距，数字右对齐、名称/状态左对齐。保留三拍卖行与三模式、添加/移除/置顶、光标填入、手工采购、期初盘点、手动 Journalator 导入和翻页。
- **兼容与安全**：库存 `inventory.version=1` 和 `WuxianCraft_Data.lua` 不变；0.15.0 Journalator 自动入库/制作 FIFO、0.14.0 浏览刷新与外部关注按钮继续走原路径。没有新增 hook、Blizzard 面板打开、受保护 timer 调用或第三方文件修改。
- **离线回归与实机边界**：`tests/test_inventory_ux.py` 用真实 Lua 覆盖 Auctionator/原生搜索、同步失败提示、无误触动作/无搜索 timer、图形区块与未知成本、长中文截断、480 卡内无重叠/溢出，以及 1010×546 控件几何和旧入口。现有产业链测试同步改查图形卡文本；本轮未同步或热加载玩家 AddOns，真实 AH 点击结果、玩家屏幕上的卡片/页面目视、完整重启无报错仍需协调者与玩家验收。

## 采购与制作自动记账（0.15.0，Issue #31，基于 0.14.0）

- **Journalator 自动入库**：保留原「导入 Journalator」按钮只导入已关注物品的手动口径；新增的 `SyncJournalatorPurchases` 自动路径允许未关注的新 buyer 物品入库并自动关注。只读 `Journalator.State.Logs.Invoices`（必要时沿用只读 `Archiving.GetRange`），从 `itemLink` 取 itemID，`count/value` 为整批数量/总铜价，`unitCost=floor(value/count+0.5)`，`time` 沿用邮件处理时间并标 `timeSource="mail_processed"`，永不修改 Journalator 表/文件。
- **回填、增量与归属**：`ADDON_LOADED`（WuxianCraft/Journalator）、`PLAYER_LOGIN`、`PLAYER_ENTERING_WORLD`、`MAIL_INBOX_UPDATE`、`MAIL_CLOSED`、`AUCTION_HOUSE_CLOSED` 后只安排一次可取消的 0.5 秒尾随去抖同步；没有 `NewTicker`/`OnUpdate` 轮询，不开面板。同步只入当前角色/服务器且要求 buyer source 中有角色证据，缺角色或角色不符跳过；本客户端 `GetRealmName/GetNormalizedRealmName` 可能为空，因此角色归属用 `UnitName` 第一/第二返回值组合出 Journalator 的 `角色 服务器`（例如 `盲眼 萨法`，空格/连字符归一化），realm 域优先对比当前 `Journalator.State.Source.realm`（如实测的 `PvE`），空值不伪造归属。去重继续使用 `imported[key]=lotID` 和现有 `角色:服务器:time:itemID:count:value` 键；同批重扫不重复建 lot，已导入的旧物品也不会因自动同步反复重新关注。
- **制作完成事件**：客户端手册已确认 `TRADE_SKILL_CRAFT_BEGIN(recipeSpellID)` 与 `TRADE_SKILL_ITEM_CRAFTED_RESULT(data)` 可用。begin 时只读 `C_TradeSkillUI.GetRecipeSchematic(recipeID,false)` 并缓存当前配方；result 的 `itemID/quantity` 是实际产出，保存 `itemGUID/operationID/isCrit/bonusCraft/multicraft` 和 `outputExact=true`，不拿默认配方产量冒充实际产量。无 begin 时只读当前已打开配方面板回退；`TRADE_SKILL_CLOSE` 清缓存。连续制作按每个 result 分别处理，`recipeID+operationID+itemGUID+itemID+quantity` 有完整证据时去重。
- **必需材料与原子 FIFO**：沿用 `CollectRequiredReagents`，只处理必需、Basic、唯一选择槽位；可选材料跳过，多选/无效必需槽位跳过并把产出标成成本不完整。相同 itemID 跨槽位先合并总需求，再检查所有材料已关注且 FIFO 数量足够，最后统一提交扣料；任何材料缺量、未关注、无配方/读配方失败、产出 itemID/quantity 无效都跳过本次入账，不扣其他材料、不把 lot 扣成负数，库存状态区显示原因。
- **消耗和产出归档**：每种材料写 `craft_consume` 流水（含逐 lot FIFO 分配、已知成本/完整性）并减少 `remaining/remainingCost`；产物自动关注并新增 `source="crafted"` lot，写 `craft_output` 流水。成本完整时 lot 成本等于本次全部必需材料成本，总产量按 result 实际数量，不把暴击/多产再乘一次成本；任一批次成本未知或必需槽位被跳过时，产物的成本保持 `nil`，`knownConsumedCost` 和各项 skipped 计数留下保守证据，未知不按 0。库存现有估值/做实次数/低可信口径继续复用，打开库存页时由现有调度重绘。
- **兼容与安全**：`inventory.version` 仍为 1，旧 `watch/lots/entries/imported/nextLot/nextEntry` 存档原样可用；手工采购、盘点、手动关注/取消、0.14.0 浏览刷新及外部面板自有按钮全部保留。新增路径没有 hook、聊天发送、贸易/邮件动作、自动制作/购买/出售、保护 API 或定时轮询；不修改 Auctionator/Journalator/暴雪/平台插件。
- **离线回归与实机边界**：`tests/test_inventory_auto_accounting.py` 覆盖真实 Journalator 字段模型、首次回填/增量/重复/角色与服务器过滤、自动关注、旧存档、事件去抖、FIFO/多槽聚合、多件与连续制作、重复 result、暴击字段、缺料/未关注/无效配方原子跳过、未知成本和静态安全。真实游戏仅只读确认了 Journalator 0.173 数据/事件 API 手册；没有同步游戏 AddOns、没有从工具发起制作或点击面板，实际 backfill 的数量与显示、真实制作事件时序、完整重启后的无 Lua 报错/无 FORBIDDEN 仍需玩家验证。协调者同步后需完整重启游戏（toc/文件版本更新），让 Journalator 采购邮件正常生成记录，再手工制作一次并检查原料与产物。

## 库存联动与浏览结果实时刷新（0.14.0，Issue #29，基于 0.13.1）

- **浏览品类只读刷新**：`AUCTION_HOUSE_BROWSE_RESULTS_UPDATED` 在事件内只读 `C_AuctionHouse.GetBrowseResults()`，`AUCTION_HOUSE_BROWSE_RESULTS_ADDED` 直接消费事件载荷；仅接受正整数 `itemKey.itemID`、`minPrice>0`、非负整数 `totalQuantity` 且已追踪的物品，以 `PhysicalAH()` 归属调用 `RecordLive(id,minPrice,totalQuantity,nil,physicalAH)`。浏览结果没有可信次低价，`p2` 固定为 nil；不写手动查看桶、不写扫描标签、不借 Auctionator 本地价格。
- **去抖与重绘**：浏览结果使用独立 `SCAN_DATA_DELAY=0.75` 秒尾随去抖，回调只执行 `InvalidatePrices()`，窗口可见才调度 0.4 秒渲染；隐藏时只写 live，打开/切模式会由现有 `Render` 读取新值。该回调不调用 `RecordHistory`，所以普通浏览不写趋势 `hist`；整服扫描仍只经 `S.OnChanged` 与既有扫描历史路径写入。
- **Auctionator 自有按钮**：玩家已打开 Auctionator 时，在 `AuctionatorBuyCommodityFrame` / `AuctionatorBuyItemFrame` 各放一个 WuxianCraft 自己的「加入库存关注」按钮。点击时只读商品 `itemKey/expectedItemID` 或物品 `expectedItemKey`，经 `AddInventoryWatch` 去重写入；字段缺失、ID 非法或当前版本不支持时明确提示/不创建，不覆盖第三方脚本、不抢右键、不自动搜索、购买、出售或打开面板。
- **专业面板自有按钮**：玩家打开制作面板后，在 `ProfessionsFrame.CraftingPage` 放「关注当前配方必需材料」。点击同步链复用 `CurrentCraftRecipeID()`，再只读 `C_TradeSkillUI.GetRecipeSchematic(recipeID,false).reagentSlotSchematics`；只加入必需且唯一选择的材料，可选/多选/字段不完整槽位跳过并在提示中计数。不调用 `OpenRecipe`、`OpenTradeSkill`、`SelectRecipe`，不制作、不购买、不主动开面板。
- **新增关注价格追踪**：`TrackInventoryItem` 只维护运行时 ID 集合，并入 `ns.tracked` 与 `BuildPriceMap` 的物品枚举，因此新关注原料可被搜索/浏览捕获并参与库存估值；不新增 inventory 存档字段，旧 `{itemID,pinned,addedAt}` 记录原样兼容。`ADDON_LOADED` / `PLAYER_LOGIN` 会重放旧存档关注 ID。
- **安全与离线回归**：不恢复 `ChatEdit_InsertLink`/`hooksecurefunc`，不新增轮询或受保护调用链，不修改 Auctionator/暴雪/平台插件文件。`tests/test_inventory_linkage.py` 覆盖 UPDATED/ADDED、无效与重复结果、价格/数量边界、物理 AH 隔离、隐藏不重绘、不写 hist、旧存档与新关注追踪、两个按钮去重/失败提示、唯一必需材料解析及受保护动作 stub 报错；全套 94 项。实机点击品类后去抖刷新、按钮布局、右键与 Shift 点击不变、完整重启后关注保留及无 FORBIDDEN 仍待玩家验证。

## Shift+点击物品安全链修复（0.13.1，Issue #27，基于 0.13.0）

- **根因**：0.12.0 为在库存输入框聚焦时接收物品链接，使用 `hooksecurefunc("ChatEdit_InsertLink", ...)`。Shift+点击背包物品本来就在暴雪聊天/安全调用链中，插件 hook 回调进入该链后，本客户端记录 `ADDON_ACTION_FORBIDDEN WuxianCraft UNKNOWN()` 并提示禁用插件；`pcall` 不能改变安全链属性，也不能作为保留 hook 的理由。
- **彻底移除安全链 hook**：WuxianCraft addon Lua 不再出现 `ChatEdit_InsertLink`、`hooksecurefunc` 或 `_inventoryLinkHooked`，不 hook 任何暴雪受保护/安全链函数。0.11.1 的真实点击同步搜索/打开配方策略不变，延时确认仍只读；0.12.0 台账、导入、实盘和 0.13.0 产业链指标、三拍卖行隔离不变。
- **安全替代方式**：库存「物品ID/链接」旁新增「填入光标物品」。玩家先自行手动拿起一个背包物品，再点击此按钮；按钮只在本次真实点击的同步链中用 `pcall(GetCursorInfo)` 只读光标类型与物品ID，经现有 `ParseItemID` 校验后仅把十进制 ID 填进关注输入框。玩家仍需核对并另点「添加」才写关注清单；填入动作本身不写库、不刷新台账，也不调用 `ClearCursor`、`UseContainerItem`、`PickupContainerItem` 或其他光标/物品动作 API。
- **失败与提示**：光标为空、内容不是物品、ID 非正整数/非有限数、API 缺失或读取失败时，保留原输入和全部 SavedVariables，并显示「未填入」原因。按钮悬停明确写着「手动拿起背包物品后点此，只读取物品ID，不会使用/移动物品」。手动数字 ID、物品链接及含 `item:ID` 的自定义文本输入能力保留，非法添加仍不写库，缺价仍不按 0。
- **离线回归**：`tests/test_chat_link_taint.py` 静态扫描 addon 全部 Lua 禁止上述 hook，并用 Lupa 驱动真实按钮 `OnClick`：有效物品只填 ID；空光标、非物品、无效/无限 ID、读取异常均不改输入和存档；动作 API 与额外物品查询 stub 被置为报错，验证路径没有调用；另检查 hover 文案。原 78 项保留，加 6 项后合计 84 项。
- **未验证项与回滚**：本轮全程离线，未同步游戏 AddOns，未执行真实 Shift+点击、手动拿起物品/按钮点击、添加关注或重启后验证，也未做玩家屏幕布局目视。合并同步后需完整重启游戏，确认 Shift+点击不再把 WuxianCraft 归因为 FORBIDDEN，再由玩家手动测试按钮各分支与输入/添加流程；若需回滚，revert 0.13.1 PR 可恢复上一版，但上一版仍含本 Issue 所述 hook 风险。

## 产业链指标（0.13.0，Issue #25，基于 0.12.0）

- **接入位置**：不新增窗口、模式或表格列；窗口仍为 1010×546。制造页悬停卡新增「产业链 · 买/造」段，库存页仍保留原有 10 列并在关注原料悬停卡追加产业链字段；`.toc` 加载顺序仍是 `WuxianCraft_Data.lua → WuxianCraft.lua → Inventory.lua`。
- **买/造取得成本**：只读 `ns.GetPriceMap(ns.GetSelectedAH())`。每物品给本行直购 `p`、纯自制全链单位成本和 `min(直购, 纯自制)`；每配方给一层成本、纯自制成本、混合取得成本、差值、建议（买上游 / 自制上游 / 混合）和原因。叶子用本行 `p`；可生产节点不以市场价给纯成本播种；缺价、0、负数、非法、NaN/±inf 都不按 0。
- **保守出售与手续费**：产物净收入继续走 `ns.CalculateConservative` 的 `consPrice`、`out`、可信 `p2` 和数据文件 `feeRate`；纯自制中间步骤不扣卖方手续费，直接买入只付本行 `p`，实际出售才扣一次。中间品直卖净价也走同一保守函数。
- **共同原料与叶子**：`ns.Chain` 沿「材料→配方→主产物」用迭代队列计算不同主产物数；节点与配方都去重，菱形不重复、环不死循环，结果与价格无关并随拓扑缓存。按最便宜纯链展开叶子用量，显示前 3 条用量、成本占比和本行在售；缺价占比保持 `—`。库存悬停卡显示叶子/中间品身份、结构下游数、3 个示例、本行在售及该叶子在下游纯链中的前 3 个成本占比。
- **替代路线与继续制造**：同物品多条纯自制路线都已知时才比较最便宜 / 次便宜路线、专业、配方和 `溢价%`，缺价路线跳过。继续制造只在整配方保守净收入、纯自制总成本、该中间品纯成本和本行直购价都已知时显示 `直卖保守净价`、`继续制造摊派价值` 和差值；明确标为静态候选，不含制作时间、冷却、已学与否或成交承诺。
- **环与不收敛**：用迭代 Kosaraju 标记环；成本用同步不动点松弛，只从有本行价的叶子出发，最多 `节点数+1` 轮。无已知叶子支撑的环及其结构下游标「纯链路含未知环」；持续降本不收敛时清空所有可生产节点的纯成本并标「未收敛」，只保留客观的本行直购价，绝不输出误导成本。全程无递归，不会爆栈。
- **缓存与失效**：拓扑按 `WuxianCraftData` 身份缓存；成本、叶子、路线按 `priceMap` 表身份 + 拍卖行 + 数据身份缓存。切换拍卖行、搜索捕获、扫描/复制行情变化都会经现有失效路径清掉价格链；历史新增只失效配方评估，不重算产业链。排序、翻页、重复悬停只读同一缓存，不逐帧或逐行重算。真实 2699 节点 / 2301 配方的冷构建在离线回归中随全套测试约 1 秒内完成。
- **只读入口与回归**：`ns.Chain.Get/EvaluateRecipe/LeafShares`、`ns.GetChain(pm, ah)` 可供离屏验证；`WB:Expose("chain", {item, ah})` 只返回指标，无写入、窗口或受保护操作。`tests/test_industry_metrics.py` 共 16 项，覆盖取低/原因、手续费一次、非法价、三行隔离、生产价不播种、环/传播/不收敛、菱形去重、叶子占比、替代路线、继续制造、缓存失效、库存/制造悬停、只读 expose、版本及真实数据锚点；原 62 项保留，合计 78 项。
- **未验证项**：本版只做离线 Lua/Lupa 与静态检查；没有同步游戏 AddOns，没有在真实游戏内检查 1010×546 布局、悬停卡高度/截断、库存 10 列目视或真实点击，也未验证玩家重启后的显示。合并同步后需完整重启游戏，再分别切部落/联盟/中立查看制造与库存悬停；如卡片内容过长，先确认文字是否按现有 `Fits` 截断，再反馈具体配方。

## 原料库存 P0（0.12.0，Issue #17，基于 0.11.1 / 4066f3f）

- **同一窗口第三模式**：顶部为「制造配方 / 商人套利 / 原料库存」，窗口仍为 1010×546，`Inventory.lua` 只在 `WuxianCraftFrame` 下建子 Frame。`/zzlr 库存`（或 `inventory`）切换并显示，旧 `/zzlr 制造`、`/zzlr 商人` 和小地图/AH 按钮保持原用途；载入、背包/银行事件不会自动开窗。本版叠加在三拍卖行隔离和 0.11.1 的受保护调用修复上，没有回退这些行为。
- **关注清单**：每角色默认置顶黑莲花 `13468`。可手动输入数字 ID、物品链接或含 `item:ID` 的自定义文本；0.13.1 起也可先手动拿起背包物品，再点「填入光标物品」只读填入 ID，核对后另点「添加」。支持移除关注和切换置顶，移除不删除历史批次。名称仅取 `C_Item.GetItemInfo`、`C_Item.GetItemInfoInstant` 和 `WuxianCraftData.items`，都缺失时显示 `物品 #id`，不猜名称。
- **独立角色台账**：`WuxianCraftDB.inventory={version=1,chars={[charKey]={identity,watch,lots,entries,imported,nextLot,nextEntry}}}`；`charKey` 优先 `UnitGUID("player")`，API 不可用时退回 `角色名-服务器`。关注项为 `{itemID,pinned,addedAt}`。批次为 `{id,itemID,quantity,remaining,unitCost,totalCost,remainingCost,time,source,ah,dedupeKey,timeSource,evidence}`，金额全部是非负铜整数单价/总价，数量是正整数；未知成本保持 `nil` 并计入 `unknownQuantity`，不按 0 处理。
  - lot 的 `quantity/totalCost` 是原始采购，`remaining/remainingCost` 是当前未消耗部分；`source=manual|journalator|opening`，采购 AH 可记录 `horde/alliance/neutral/unknown`，绝不写进 `live/hist` 或商人台账。`entries` 保存采购、期初及盘点调整流水，`imported[dedupeKey]=lotID` 防重。
  - 持仓只在成本完整时给 `holdingCost=ΣremainingCost`，加权均价只按已知成本部分计算 `ΣknownRemainingCost/knownRemainingQuantity`，界面和 expose 同时返回完整性与未知数量。FIFO 按 `time,id` 排序，部分分配按该 lot 剩余成本比例取整；负盘点逐 lot 扣减并写调整流水，不能把实盘/台账差异静默变成 0 成本库存。
  - 「记采购」要求单价或总价二选一，「期初/盘点」以当前实盘数量为目标：正差建 opening lot（允许未知成本），负差走 FIFO。两者均接受纯铜数及 `铜/c/copper`、`金/g/gold`；金支持小数并舍入到铜，拒绝负数、银、缺成本和非法数量，非法输入不写库。按钮只写本插件 SavedVariables，不调用交易、邮件或购买 API。
- **只读实盘**：用受 `pcall` 保护的 `C_Item.GetItemCount(itemID,includeBank,false,includeReagentBank,includeAccountBank)`，通过同一 API 的累计口径差值拆分背包/角色银行/材料银行/账号银行；secret、失败、负数差值都记未知。`BANKFRAME_OPENED` 只作为观测证据，另检查 `C_Container.GetContainerNumSlots`；账号银行还要求 `C_Bank.FetchViewableBankTypes()` 含 `Enum.BankType.Account` 且有已加载账号容器。未加载的银行不能当 0。报告区分实测总数、各分项、`physicalScope/accountIncluded/observedAt/reason`，未知显示 `—`；不含邮件在途和在售挂单，实盘与台账剩余始终分开。
- **当前 AH 估值**：只接收 `ns.GetPriceMap(ns.GetSelectedAH())`，不跨部落/联盟/中立兜底。复用 `ns.CalculateConservative` 的 `consPrice`（有可信次低价时 `min(最低价,次低价×95%)`，否则 `最低价×95%`）；`保守净收入=consPrice×out×(1-fee)`，fee 沿用数据文件的 5%。
  - `重置成本=实盘×当前最低价`；`保守估值=实盘×当前原料保守净价`；只有实盘已知、实盘=台账且成本完整时才给 `浮盈=保守估值-持仓成本`。差异、未知实盘或未知成本都返回低可信原因且不输出确定盈亏。
  - 每条相关配方要求其他材料及产物当前 AH 价齐全，缺价跳过；其他材料全按当前 AH 最低价，不把未知当 0。`保本=(保守净收入-其他材料成本)/单耗`，`做成品目标=(保守净收入-其他材料成本-保守净收入×10%)/单耗`，`转卖目标=当前原料保守净价×(1-10%)`，主目标取二者最大值。每条配方另给 `craftCount=floor(实盘/单耗)`，只表示该关注原料足够，不代表其他材料充足，也不表示已学配方或实际可成交。
  - 状态：实盘未知为「待盘点」；价格/台账/成本不明为低可信；当前价不高于目标为「可买/偏低」，否则「不建议追价」。目标价不是买入或收益承诺。
- **Journalator 可选导入**：只有玩家点击「导入 Journalator」才在 `pcall` 下读取已加载的 `Journalator.State.Logs.Invoices`，或 `Journalator.Archiving.GetRange(0,"Invoices")`；不依赖 `API.v1`，不修改 Journalator，不在登录、开窗、渲染或 expose 时读取/写库。只导入当前角色/服务器的 buyer 发票和当前关注物品，要求 `count>0`、铜整数 `value>0`、`itemLink`（特殊链可按唯一关注名匹配）、`time`；`value` 为整笔总价，`unitCost=value/count`，lot 保存票面 `time` 和 `timeSource/evidence.timeSource="mail_processed"`，AH 固定 `unknown`。
  - 去重键含 `角色:服务器:邮件处理时间:itemID:count:value`；重复不新增。缺字段、角色不符、非关注和非 buyer 分别报告/忽略。未安装、无已加载记录、监控未开启或读取失败明确提示，空记录不伪装导入成功，手工功能不受影响。尚未由玩家真实点击导入；发票只能证明邮件处理记录，不能证明实物已转入背包。
- **只读 expose**：`WB:Expose("inventory", function(args) ... end)` 支持 `{item=id}`，返回默认关注、角色身份、当前 AH、实盘/台账、批次/成本、当前价/来源/时间、估值、每配方目标与可做次数、差异及低可信原因。使用不初始化库存存档的临时角色视图；没有采购、盘点、导入、关注修改、交易或窗口控制接口。
- **离线回归**：`tests/test_inventory_p0.py` 用 Lupa 执行真实主 Lua 和库存模块，覆盖铜/金解析、角色隔离、默认关注、非法不写库、FIFO/部分成本和未知成本、三 AH 公式与缺材料跳过、低可信估值、银行分项/未加载、Journalator 字段/时间/去重/空记录、只读 expose 无副作用及第三模式切换。合并 0.11.1 后全套 40 项通过。
- **玩家验证边界**：新 Lua 文件和 `.toc` 需完整重启游戏才永久生效；真实点击三模式、「填入光标物品」各分支、添加/置顶/移除、记采购、期初/盘点、Journalator 导入，以及银行/材料银行/账号银行实际打开后的缓存和分项仍需玩家验证。自动测试不点击这些按钮，不打开银行/拍卖行/商人，不导入真实台账，也不验证实际成交。

## 三条 Lua 报错修复（0.11.1 / GoldRadar 0.1.1，Issue #20）

- **GoldRadar DB 懒初始化**：`EnsureDB()` 让 `ns.db` 始终指向 `GoldRadarDB`，只在 `names/ids/history` 缺表时补默认值；文件加载、`ADDON_LOADED`、事件、`StartCycle`、`ReplaceInQueueWithScan`、`HistoryOf`、`RefreshWindow`、斜杠命令和 expose 都受保护。已有表保持原引用，不清空/覆盖玩家清单、ID、历史。
- **GoldRadar ItemKey 校验**：`GetBrowseResults()` 条目只取 `result.itemKey`，并要求它是 table、`itemID` 为正数、存在的 `itemLevel/itemSuffix/battlePetSpeciesID` 为数字后才用 `pcall(C_AuctionHouse.GetItemKeyInfo, key)`；不再用 `(result.itemKey or result)` 把整条结果当 ItemKey。无效条目或查询失败只跳过当前条目，继续匹配后续合法条目；`ITEM_KEY_ITEM_INFO_RECEIVED` 使用同一校验。
- **WuxianCraft 受保护调用收窄**：真实点击行的同步链仍执行 Auctionator/原生拍卖行搜索、`C_TradeSkillUI.OpenRecipe`（失败才同步退回 `OpenTradeSkill`）和已显示面板的 `SelectRecipe`。搜索 API 抛错或明确返回 `false` 视为失败；切购买页失败立即返回 `ah_mode_failed`，所有同步入口失败后提示「拍卖行搜索没触发」并退出。延时回调只读 `ProfessionsFrame:IsShown()` 与 `CurrentCraftRecipeID()`；不再延时调用 `OpenTradeSkill`/`SelectRecipe`/外部搜索 UI。同步打开失败立即提示并退出；轮询 20 次仍未选中只提示玩家重试。
- **离线回归**：`tests/test_workshop_lua_errors.py` 用 Lupa 执行真实 Lua，覆盖 nil DB、已有存档保留、无 itemKey/空 table/数字/非法可选字段/查询失败的 browse 结果并继续匹配，以及延时回调不执行受保护 API、真实点击同步选中、搜索/切页明确返回 `false` 时同步提示且不重试。
- **未验证项**：没有打开拍卖行/制作面板，也没有用 `run`/`try` 调受保护函数；真实反查与真实点击仍需玩家复测。

## 三拍卖行分离（0.11.0，Issue #16）

- **拍卖行识别**（`ns.DetectAuctionHouse()`）：依次读 `GetZoneText/GetRealZoneText/GetSubZoneText/GetMinimapZoneText`，再读 `C_Map.GetBestMapForUnit("player")` 的稳定地图 ID，最后回退 `UnitFactionGroup("player")`。不使用任何受保护 API。结果 `{ah, source, detail, fallback}`：
  | 拍卖行 | 区域名（中/英） | 地图 ID |
  |---|---|---|
  | 部落 horde | 奥格瑞玛/雷霆崖/幽暗城/银月城 · Orgrimmar/Thunder Bluff/Undercity/Silvermoon City | 1454 / 1456 / 1458 / 1954 |
  | 联盟 alliance | 暴风城/铁炉堡/达纳苏斯/埃索达(埃克索达) · Stormwind(City)/Ironforge/Darnassus/(The )Exodar | 1453 / 1455 / 1457 / 1947 |
  | 中立 neutral | 藏宝海湾/加基森/永望镇 · Booty Bay/Gadgetzan/Everlook | 子区域名识别（这些镇在公共地图内，地图 ID 不唯一，所以优先子区域名） |
  - `source="zone"`/`"map"` 为确定识别；位置未识别但有阵营时 `source="fallback"` 且 `fallback=true`（**未知位置→阵营回退**）；位置与阵营都未知时 `ah=nil`，界面只落无数据的「中立」桶并标「未识别」——**绝不默认部落**。
  - `AUCTION_HOUSE_SHOW` 自动识别并切到该拍卖行；`ZONE_CHANGED/ZONE_CHANGED_INDOORS/ZONE_CHANGED_NEW_AREA` 刷新识别。顶部「部落/联盟/中立」按钮可手动查看另外两家，`db.selectedAH` 只存界面选择状态，不是观测数据。`ns.IdentityText()` 输出「查看:X · 当前识别:Y（区域/地图/回退/未识别）」。
- **运行时数据分桶**：`WuxianCraftDB.live[ah][id]`（`RecordLive(id,p,q,p2,ah)`，搜索捕获按**物理识别到的**拍卖行写桶，避免「查看别家」时写错）；`WuxianCraftDB.hist[ah][id]`（`UpdateHistory(pm,ah)`/`RecordHistory(pm,ah)`/`HistoryOf(id,ah)`/`TrendOf(id,ah)`）。`BuildPriceMap(ah)`/`GetPriceMap(ah)`/`EvalAll(pm,ah)`/`EvalVendors(pm,settings,ah)` 全部带 ah，缓存 key 含 ah（`cache.priceMapAH`/`cache.vendorEvalAH`/`cache.vendorEvalKey`），切行/新数据即失效。exposes `report/live/trend/active/conservative/vendor` 接受 `{ah}`（默认当前选中/识别），返回 `ah` 与 `market`。
- **扫描快照归属**：`DungeonsForeverProf` 的 `ProfAuctionScanner` 市场 key 按阵营，不区分中立，且全 faction 共用一个市场 key。本插件**不改那个插件**，只在扫描触发/完成时按当时的物理拍卖行给 `observedAt` 打不可变标签：`db.scanTags[tostring(observedAt)] = {ah, t, origin, taggedAt, source, detail}`。触发点：`AutoSyncNow` 调 `StartScan` 前建立 `ns.scanPending`、`S.OnChanged` 状态变 `scanning/processing` 时 `RememberScanContext("external")`、`REPLICATE_ITEM_LIST_UPDATE` 时 `RememberScanContext("replicate")`；`FullScanStatus().status=="complete"` 时打标签。`BuildPriceMap` 只接受标签匹配当前 ah 的快照；缺 `observedAt`、未打标签、跨拍卖行都丢弃并写 `db.scanRejections`（最多 20 条，原因 `missing_observed_at`/`untagged`/`cross_house`）。已打标签的快照不允许改挂到另一家（`TagScanSnapshot` 返回 false）。
- **自动同步新鲜度按拍卖行**：`LatestTaggedSnapshot(ah)` 只看本拍卖行已打标签的最新快照，另一家刚扫过不会阻止当前拍卖行同步；扫描器拒绝（冷却/进行中/未识别）时写 `db.syncStatus[ah]` 并提示「本拍卖行无新数据」，绝不借用其他拍卖行数据。
- **Auctionator 不再是价格来源**：它的本地库按阵营混合中立，已整体移除（`GetAuctionatorDB`、`src="auct"`、价源列/卡片的 `A`/`Auctionator` 文案、`live` 的 `auctionator` 字段都删掉）。Auctionator 仅仍作为「点击条目在拍卖行精确搜索」的可选 UI 路径，不提供任何价格。
- **咕咕三市场**：`WuxianCraft_Data.lua` 改为 `schemaVersion=2`：顶层 `items[id]` 只有共享元数据（`name/q/ilvl`），行情字段全部在 `markets[ah].items[id]`（`p/qty/ch/ref/mv/tr` 以及可选 `tv`），`markets[ah]` 还带 `market/observed/observedCst/snapshot/complete/pages/pagesTotal/missing`。缺整个市场 → `missing=true` 且 `items={}`；缺 `tv` → 该物品没有 `tv` 键（低可信，不估日利），**绝不把部落 tv/价填给联盟或中立**。运行时 `MarketItem(id,ah)`/`MarketBucket(d,ah)` 只读对应市场；旧单市场数据仅在其 `market` key 精确等于该 ah 时兼容。
- **旧扁平 live/hist 迁移策略**：`GetDB()` 里 `MigrateBucket` 发现扁平记录（非 ah key）时，把原表完整保留到 `db.legacy.live`/`db.legacy.hist`（只备份一次，不覆盖），写 `db.legacy.note="旧扁平数据拍卖行归属未知，仅作备份；未迁入任何拍卖行"` 与 `migratedAt`，再建立只含三桶的新表并 `db.schemaVersion=2`。**旧数据不删除、不分配给任何一家**，因此不会冒充实时价/历史。搜索记录 7 天清理也改为逐桶进行。
- **离线回归**：`py -3.12 -m unittest discover -s tests -v`（`tests/test_auction_house_separation.py` 用 `lupa` 跑真实 Lua：识别/回退、扁平备份、live/hist 分桶、扫描标签跨行拒绝与不可重挂、选中行驱动价格/评估/商人/exposes、按行新鲜度；`tests/test_market_data.py` 覆盖三市场构建、缺市场不借、Lua 输出、独立缓存/输出路径）。

- **实时价在游戏里取，不靠外部脚本**（`WuxianCraft.lua` 运行时动态计算；行情未变化时复用缓存，搜索/扫描/复制行情数据变化才重算）。**0.11.0 起全部按拍卖行分桶**，见上节：
  1. 无限副本手册整服扫描：`DF_NS.ProfAuctionScanner.GetAuctionQuote(id)`（`meta.observedAt` 时间；**打开拍卖行自动触发同步**）。快照必须带本插件的 `observedAt→ah` 标签且匹配当前拍卖行才采用。
  2. 拍卖行搜索捕获：监听 `COMMODITY_SEARCH_RESULTS_UPDATED/ADDED`、`ITEM_SEARCH_RESULTS_UPDATED/ADDED`，用 `C_AuctionHouse` 读取刚搜索物品的最低价、次低价和在售量，写入 `WuxianCraftDB.live[ah][id]`（比扫描新才用；`p2` 缺失即没有可信次低价）。整服扫描的 `GetAuctionQuote` 价格簿同样只取实际返回的更高一档挂单价作 `p2`。
  3. 咕咕快照（`WuxianCraft_Data.lua` 的 `markets[ah].items[id].p/qty/ch/ref/mv`）：只在上面都没有时兜底，界面「价源」列显示 `咕咕`；该市场没数据就显示 `缺价`。
  - **Auctionator 本地价已从价格来源中删除**（按阵营混合中立，不能归属任何拍卖行）。
- 关注物品包含配方涉及的物品（当前 2699 种）及商人目录，不刷全服行情。
- `Observed`/`excluded` 在 `data/craft.json` 的 meta 里；`excluded.no_price` 是缺咕咕价被排除的配方（实时价也补不回来，因为数据文件里没有它们）。

## 自动同步与趋势（0.3.0）

- **自动同步**：`AUCTION_HOUSE_SHOW` 时先等 `AUTO_OPEN_DELAY=3` 秒让拍卖行界面稳定，再由 `AutoSyncNow` 判断**本拍卖行**最新已打标签快照是否超过 `AUTO_SYNC_AGE=300` 秒，需要时才调用 `DF_NS.ProfAuctionScanner.StartScan()`；开框同帧不再发整服扫描请求。拍卖行开着期间每 `AUTO_TICK=60` 秒再检查（`CanStartScan()` 放行才扫）。关闭拍卖行会取消尚未执行的打开延时任务；拍卖行没开不触发（`ah_closed`）。受无限副本手册冷却 900 秒限制（它自己 `CooldownLeft()`），失败/冷却时只提示「本拍卖行无新数据」，到点自动再试。手动：`/zzlr 同步` 或 `WB call sync` 仍立即执行。热加载不主动扫描，避免开发时占用冷却。
- **历史**：每次新扫描快照（`observedAt` 变化且标签匹配当前拍卖行）对每个关注物品写 `WuxianCraftDB.hist[ah][id]` 一条 `{t=时间, p=最低价(0=无挂单), q=在售量}`，保留最新 + 前面 10 次共 `HIST_MAX=11` 条（`UpdateHistory`，窗口没开也记：挂在 `S.OnChanged` + 登录/重载时）。
- **趋势**（`TrendOf(id, ah)`）：最新 vs 上一次（`priceChg`/`qtyChg` 百分比）和 vs 前 10 次均值（`priceVsAvg`/`qtyVsAvg`、区间 pmin~pmax、涨/跌次数），只读该拍卖行历史。界面「趋势」列显示如 `价+4% 量-62%`（价格涨绿跌红，在售减少浅绿增多橙），只有 1 次时显示 `—`。表头「趋势」可点击按价格变化排序。悬停 tooltip 列出该拍卖行最近最多 11 次同步（时间/最低价/在售）与趋势汇总。
- **「量」的口径**：拍卖行能直接观测的是快照的在售挂单量（不是真实成交笔数）；价格+在售量一起看：价涨量缩=有人扫货/挂单不足，价跌量增=供给增加。

## 开拍卖行性能（0.9.7）

- **行情缓存**：`GetPriceMap(ah)` 复用同一份价格表（`cache.priceMapAH` 记录所属拍卖行），`GetEval` 复用同一份全配方评估；排序、翻页和重复渲染不再逐物品重复查询扫描器。搜索捕获、扫描器通知、`REPLICATE_ITEM_LIST_UPDATE`、切换拍卖行会使价格缓存失效；新增/修正历史只让配方评估失效。每次取评估仍实时检查 `IsPlayerSpell`，不会把「只看我会做」冻结在旧状态。
- **扫描通知去抖**：`S.OnChanged` 连续通知用可取消的 `SCAN_DATA_DELAY=0.75` 秒尾随计时器合并成一次重算与记历史，窗口可见时再延后 0.4 秒渲染。热加载/卸载会取消相关计时器，避免旧回调落在重载后的状态上。
- **开框路径**：`AUCTION_HOUSE_SHOW` 先按所在城市识别并切换拍卖行，再刷新标题栏按钮、启动 60 秒 ticker、安排 3 秒后的自动同步和 0.5 秒后的必要渲染；不在事件同帧调用 `StartScan`。关闭拍卖行会停止 ticker 并取消打开延时任务。
- **验证口径**：用 `debugprofilestop()` 分别测事件处理（可 stub `AutoSyncNow`，不能真触发扫描）、冷/热 `Render` 和 `OnScanData`；不得从 `run`/`try` 主动开拍卖行、点行搜索或反复整服扫描。TOC 版本变更需完整重启游戏才显示，Lua 热加载可先验证逻辑。

## 只看我会做的（0.5.0）

- 每行 `r.sp` = 无限图鉴 `recipes.json` 里的 `spell`（配方法术 ID）；`EvalAll` 里 `e.known = (sp==0) or IsPlayerSpell(sp)`（游戏内实时判定人物是否已学该配方；`sp==0` 不隐藏）。
- 界面顶部复选框「只看我会做」（`ns.view.onlyMine`）；`/zzlr 数据` 打印各专业已学/总数；`live` 返回 `mineKnown/mineTotal`；`report` 每项带 `sp/known`；`active` 支持 `mine=true`。
- 实测（2026-12-24，角色已学：炼金 75/167、制皮 109/232、烹饪 57/115，共 241/514；已学配方里活跃≥90 且盈利 40 条）。注意：无限图鉴配方表包含训练师可学但人物没学过的配方，所以过滤会去掉很多。
- 注意 `IsPlayerSpell` 是正式可用的全局函数（本客户端 `GetProfessions()` 返回若干索引，传给 `GetProfessionInfo(idx)` 得 `name, icon, skill, maxSkill, spells`；烹饪 idx=8 skill 300）。

## 全部专业（0.9.0）

- `build_craft.py` 的 `PROFESSIONS` 扩为 professions.json 的全部 14 个专业；`KNOWN_PROFESSIONS = {171, 165, 185}`（角色已学），只对这三个专业按 `KNOWN_SPEC_SPELLS={10656}` 过滤专精；没学的专业保留全部专精（锻造 5 专精/工程 2 专精，`spec` 列写专精名），配方 `sp` 仍是配方法术 ID，「只看我会做」在游戏里筛。
- **不再按咕咕缺价排除配方**（`excluded.unpriced_kept` 记录条数）：没有咕咕兜底价的配方也写入 rows（各市场该物品 `p=0`），游戏里实时价（整服扫描/搜索）补上就算出利润，补不上显示 `?`（`e.bad`），排序时 `tonumber(x) or -1e15` 沉底，`只看盈利` 过滤掉。0.11.0 起基础 `items[id]` 只含 `name/q/ilvl`，价格字段在 `markets[ah].items[id]`。
- `fetch_turnover.py` 只抓该市场 `p>0` 的物品（`--market horde|alliance|neutral`，每市场独立 `data/turnover_cache_<ah>.json`，部落沿用旧 `turnover_cache.json`），断点续传，429 保存退出后重跑。
- 界面：14 个专业标签改成**两行**（`w.tabBar` 7 列/行，按钮 72×22，列距 76、行距 26；标签区 14..542，筛选复选框仍在右侧）；`HEADER_Y=-112`、`ROW_START_Y=-134`、窗口 `1010×546`，`WINDOW_VER="0.9.0"`。行数/表头/备注/按钮垂直间距实测无重叠。
- 行名过长（工程学传送器等 295px）用新 `FitText(fs, text, maxW)`（UTF-8 边界二分截断 + `…`，用行内 FontString 自身测宽）限制在 `COL.cost - COL.name - 6 = 154px`；离屏遍历 14 专业 162 页 2301 行：0 列溢出、0 卡片溢出/重叠（卡片检查同 0.8.1，最大高 657）。

## 点击条目（0.9.2；0.9.3 修复；0.11.1 收窄受保护调用）

- 点击行（`row:SetScript("OnClick", ...)` → `ns.ClickRow`）：① 拍卖行开着时在**当前点击的同步调用链**里按产物名搜索：先调 Auctionator API `MultiSearchExact("WuxianCraft", {name})`（切到 Auctionator Shopping 标签），失败/没装则切 `AuctionHouseFrameDisplayMode.Buy`，再用 `SearchBar:SetSearchText` + `bar:StartSearch()` → `SearchBox:OnEnterPressed` → 脚本 `GetScript("OnEnterPressed")` → `f:SendBrowseQuery(name,0,0,{})` → `C_AuctionHouse.SendBrowseQuery`；不再用 0.6 秒延时回调调用 `DF_NS.DungeonDG.AHSearchName`。拍卖行没开只提示不搜。② 已学配方（`e.known`）→ 同步打开专业制作面板并选中该配方（`C_TradeSkillUI.OpenRecipe(sp)`，调用失败才同步退回 `OpenTradeSkill(r.sk)`；面板已显示时同步 `CraftingPage.SelectRecipe`）。之后最多 20×0.2 秒只读轮询 `ProfessionsFrame:IsShown()`/`SchematicForm:GetRecipeInfo().recipeID`，不再重试任何受保护调用；未选中只提示玩家重试。未学/没学该专业只搜拍卖行并 Print 提示。
- 0.9.3 修复（玩家实测「拍卖行没搜到」+ 日志里已学配方误报「还没学会」）：① 原 0.9.2 调原生 `SearchBar.SearchBox.OnEnterPressed`/`f:SendBrowseQuery(name)` 被盖住/参数不对，改用 Auctionator API 优先 + 原生 `SearchBar:StartSearch()` 多路退回；② 「还没学会」根因是打开面板前调 `C_TradeSkillUI.GetRecipeInfo(sp).learned`（面板没开时是 false）——0.9.3 学过没有只看 `IsPlayerSpell(sp)`，`SelectRecipe` 只在面板已显示后调 `GetRecipeInfo`；③ `ns._ahEvt` 记浏览结果事件（`ns._ahEvtFrame` 复用）。`check` 0 error；**待游戏重开后真实点击验证**。
- 坑：`OpenRecipe`/`OpenTradeSkill`/`SelectRecipe` 及拍卖行搜索 UI 都是可能受保护的操作：从 WoWBridge `run`/`try`（tainted）调用会触发 `ADDON_ACTION_BLOCKED/ADDON_ACTION_FORBIDDEN`，面板不会按预期打开；只有玩家真实点击（硬件事件）的同步链能过。不要用 run/try 测点击路径，也不要从 timer/事件回调补调这些 API。

## 布局与防重叠（0.7.0，玩家反馈整体挤）

- 窗口 1010×520（原 940×496），行 994×22、行距 23、首行 y=-108（原 15 行 22 行距）；表头 y=-86（宽 18）、子行 y=-30、标签/复选框 y=-52（三个复选框 TOPRIGHT x=-24/-124/-226）；底部 行15 底 452 / 备注顶 461 / 备注底 476 / 翻页按钮顶 484 / 窗底 520。
- 列起点按实测文本最大宽 + 10px 间距排（COL）：name 14(cost 174) price 268 profit 362 roi 456 qty 528 trend 588 active 722 potential 860 src 942；COL_W = 150/84/84/84/62/50/124/128/72（表头点击宽度）。
- 数字压缩：`ShortPct` 加档（≥1e4 → `+13.9万%`，≥1e8 → 亿%；≥10 仍整数）；表格利润率列改用 `ShortPct`（原 PctStr 的 `+139306.0%` 76px 撑爆 66 列，是重叠元凶）；趋势列曾 115.6px vs 96 列宽也溢出；`ShortQty` ≥1e8 用亿、`ShortMoney` ≥1e8 金用亿金。
- 实测（离屏遍历 514 行全部专业）：0 行文本超出列宽（最大：name 141.1/160、cost·price·profit 68.9/94、roi 62.3/72、qty 38.5/60、trend 115.6/134、active 105/138、potential 60.7/82、src 32/50）；表头/子行/标签/翻页/备注均无矩形重叠（数值见上）。
- 改布局后 WINDOW_VER 升版本会隐藏旧窗重建（窗口位置回默认居中）。

## 悬停重点卡片（0.8.0 → 0.8.1，重点分块 + 表格化 + 防溢出）

- 玩家要求：原 tooltip 全是文字难一眼看出端倪（0.6.0 改自绘卡片），0.8.0 再要求「内容排布优化、有溢出；备注字体小、其他信息更结构化」。
- 帧 `WuxianCraftCardV2`（`CARD_VER="0.8.0"`，470 宽动态高，`TOOLTIP` 层、`EnableMouse(false)`、`SetClampedToScreen`，锚在行右侧 `row TOPRIGHT +10,14`；旧 `WuxianCraftCard` 隐藏）。`ns.ShowRowTooltip(row, e, pm)` 字段不变。
- **防溢出**：`Fits(c, font, text, maxW)` 用隐藏测量字串 `c.measure` 测宽，超出就按 UTF-8 字符边界二分截断并加 `…`；所有 `T(x, y, w, font, col, text, align)` 文字都按自己的列宽截断；颜色/纹理超出卡片也检查。
- 结构（自上而下，y 自 -32 起，分隔线间距 8）：
  - 标题（品质色 `GameFontNormalLarge`，宽度 = 438 − 徽标宽 − 12，过长截断）+ 右上徽标 `[已学]/[未学]`、`[活跃 N.N]/[24h无成交]`（同一行 `|cff..|r`）。
  - ① 两个并列指标块（tile：半透明底 + 顶部 2px 强调条，各 214×58）：左「单件净利润」大号金额（绿/红）+ 小字「利润率 x · 单价 y」；右「日利潜（乐观上限）」金色金额 + 小字「日成交≈n · 库存x天」（按库存天上色）。`e.bad` 时改为整宽红条「有材料或产物缺价，算不出利润」。
  - ② 两条条形：活跃（rank/100；行标签 x16、track x62 宽 290、值右对齐 94）；库存天（`1-min(days,7)/7`，≤1 绿、≤3 浅绿、否则橙）；`tv==0` 显示红「无成交」。
  - ③ 字段网格：`配方 | 配方名 · 专业 [· 专精]` 整行（截断）；下面两列（x16/x240，标签宽 54，值宽 150）：成本/总售价、在售/每次产出、技能（黄/灰）/价源（RowSource 文字 + 颜色）。
  - ④ 材料 / 售价表格：5 列定宽——物品 x16 w150（截断）、数量 x170 w32 右、小计 x206 w84 右、价源 x296 w82 右（`cardPriceShort`：`搜索/扫描+时长`、`无挂·咕咕`、`咕咕`、`缺价`，颜色按新鲜度；产物行名前缀「售价 」且更亮）、较上次 x382 w72 右（价格变化 `ShortPct` 绿涨红跌，无则 `—`）；缺价行整行红并显示 `无价`。0.11.0 起卡片标题/价源都带当前拍卖行，趋势只读该拍卖行历史。
  - ⑤ 趋势（hist≥2）：标题 `趋势 · 最近 N 次同步`；表头 `最新`(x196 w128) / `较上次`(x330 w124)；`价`/`量` 两行各带迷你柱图（x36 起 11 宽 3 距，最多 11 根；价涨绿跌红、量多橙少浅绿，末根不透明；0/无挂单红细线）+ 最新值 + `较上次%▲▼`；再 `较前n次均`、`区间 / 涨跌`、`最近同步`（最近 3 条，按 350px 宽度渐进拼接，放不下就停）。
  - 底部脚注：`c.foot` 字号固定 9（`GetFont`→`SetFont(f, 9, flags)`），宽 438、自动换行、颜色更暗（C_FOOT），文字精简。卡片高度 = 尾 y − 3 − `foot:GetStringHeight()` + 10。
- 池：`texts/bars/seps/sparks/tiles`，每次先重置计数（`c._ti/_bi/_si/_spi/_tli`），结尾隐藏未用项；`ns.HideRowCard()` 在 OnLeave、Render 开头、ToggleWindow(false) 隐藏。
- **0.8.1 字号与美化（玩家：「字体大小再调整下，布局也要更美观」）**：卡宽 480、边距 16（内容 448）；帧名 `WuxianCraftCardV3`（`CARD_VER="0.8.1"`，旧的 V2 隐藏）。字号层级用 `c.fonts`（`spec(fontObj, size)` 从 `GameFontNormal*` 取字体文件、`SetFS(fs, font)` 设置）：标题 19、大数字 26、小节 13、正文 12、小字 11、脚注 10（自动换行 448 宽）；`Fits` 也改用 `SetFS` 测宽。布局：顶部 36px 淡色标题带 + 2px 金边；指标块 219×64（内边距 12、顶 2px 强调条、标签 11/数值 26/副行 11）；条形 x 标签 16/轨 68 宽 300/值右对齐 88；小节标题 `section(title, rightTxt)` = 细分隔线 + 3×14 金色竖标 + 13 号标题（配方/概要、材料/售价明细、趋势）；字段网格两列（x16 标签 52 + 值 x70 w146；x238 标签 52 + 值 x292 w170），行高 19-20；材料表 5 列（物品 16/136、数量 156/36、小计 196/86、价源 288/92、较上次 384/80，行高 18），偶数行淡色斑马纹（`c.stripes` BACKGROUND 0.026）；趋势 `价/量` 行高 22、柱图 x40 起 11 宽 3 距、最新 x200 w128 / 较上次 x336 w128，摘要行标签 w76 + 值 x94 w370（`最近同步` 渐进拼接 370px 内）；新增 `c.ticks`/`c.stripes` 池，结尾一并隐藏未用项；脚足迹 y-8，卡高 `-y + 12`。
- **0.9.1 修复（玩家：悬停窗最靠上有价格趋势的文字）**：量宽用的 `c.measure` FontString 放在卡片左上 (0,0)，`spec()` 里 `SetFontObject` 会把 `SetAlpha(0)` 重置为 1，金色量宽串（最近同步串）就显示在卡顶。修：字号设完后再 `c.measure:SetAlpha(0)`，复用卡也重置；`CARD_VER="0.9.1"`、新帧 `WuxianCraftCardV4`（旧 V3 隐藏）。实测 V4 measure alpha=0、卡 480×584.69、无报错。
- 热加载：`EnsureCard` 复用 `_G.WuxianCraftCardV4`（`_cardVer` 校验），`ns.card` 跨热加载保留。
- 验证（2026-12-24；0.8.0 时 0 超框/0 重叠/最大高 519；0.8.1 重测）：离屏 3 专业 36 页 514 行逐行 `ShowRowTooltip`：0 报错、0 文本超框、0 重叠、0 元素出卡片，卡宽 480、最大高 657；合成 5 条 hist 得 10 根柱、卡高 567、脚注 10 号宽 448；`errors` 无 WuxianCraft 报错；测试后窗口隐藏并回居中、视图状态还原。**未做**：玩家屏幕上的目视/截图（不主动弹窗）。

## 活跃度与日利潜（0.4.0）

- 数据：咕咕交易所「活跃」数据（外部估算，不是游戏内成交），**按市场分开**。`WuxianCraft_Data.lua` 的 `markets[ah].items[id]` 带 `tr`=咕咕流动性/活跃排名（0–100，0=无成交）、`tv`=咕咕 24h 成交额（铜，来自 `turnover` 接口，缺省=没抓到；缺 `tv` 时该行低可信、不估日利，绝不借用其他市场的 tv）。
  - 抓取：`python skills/wuxian-craft/fetch_turnover.py --market horde|alliance|neutral [--pace 1.4]`（断点续传，429 保存退出后重跑；snapshot_id 失效会自己换新），写入 `data/turnover_cache.json`（部落）或 `data/turnover_cache_<ah>.json`；然后重跑 `build_craft.py`。
  - 接口：`GET https://www.guguah.com/api/market-terminal/item/<id>?market_key=forever.pvp.<ah>.cn&part=turnover&snapshot_id=<snap>` → `{turnover:{turnover_amount, turnover_rank, turnover_index, turnover_pairs, turnover_window,...}}`；`snapshot_id` 来自目录第 1 页 `page` 接口（不带/过期 → 409/422）。目录行的 `market_value` 是**库存市值(≈价×量)**，不是成交额（旧版 tooltip 写错，已改）。
- 派生（`EvalAll` 里算，每行 `e.rank/tv/du/actDays/pot`；物品没 `tv` 时这些为 nil/0，不瞎编）：
  - `du`（日成交量估）= `tv ÷ 咕咕价`（件/天）；`actDays`（库存天）= 在售量 ÷ `du`；`pot`（日利潜，**乐观上限**）= 单次利润 × `du`。
  - 解读：日利潜是「每天能成交这么多件时」的理论日利润上限，实际受库存深度与价格波动限制，**不能作为囤货或日赚目标依据**；库存天越小越可能被买空（涨价机会）。
- 0.9.6 口径校准（Issue #7）：原公式把咕咕 24h 成交额全部当成一个玩家能承接的销量。离线用 `data/craft.json`（2026-12-24）复算：已学 5 专业中活跃且盈利 76 条；其中 15 条库存天 < 0.2，45 条通过可信检查，31 条保守日销量至少 1 件。奥金锭 `tv/p≈9349` 件/天、在售 1233、库存天≈0.132，原乐观日利约 7.9 万G；新口径因成交额与在售量冲突不给保守日利，只建议试 1 件。
  - **保守售价**：有实际次低挂单价时 `min(当前最低价, 次低价 × 95%)`；没有可信次低价时 `当前最低价 × 95%`。次低价只来自整服扫描价格簿或玩家搜索结果，不拿咕咕 7 日参考价冒充。随后照常扣 `feeRate=5%` 手续费。
  - **保守单次利润** = `保守总售价 × (1 − 5%) − 当前材料成本`。押金/上架费没有可验证数据，**不编数、不计入**，所以未售出/撤单的沉没成本仍需玩家自行考虑。
  - **保守日销量** = `floor(min(咕咕日成交 × 10%, 在售量 × 25%) × min(1, 活跃排名/90))`。10% 表示只假设承接外部市场的一小部分，25% 防止在售很浅时仍报出全天销量，排名 90 以下按比例降权；最后向下取整，不足 1 件不四舍五入。
  - **保守日利** = `保守单次利润 ÷ 每次产出 × 保守日销量`。库存天 < 0.2、缺 `tv`/排名、当前无挂单、让价后不盈利或单次产出超过 3 件时不给保守日利；低可信原因写进悬停卡片，不输出 0 来冒充「已估」。
  - **建议试单量**：可估时按保守日销量给 1–3 次，且 `次数 × 每次产出 ≤ 3 件`；需求未知/冲突时最多 1 次，仅用于验证成交；无挂单、无成交、不盈利、未学配方为 0。扫描间在售变化不能区分成交与撤单/补货，因此不把历史减量当销量。
- 界面：活跃列仍显示 `成12万 库0.1天`；原「日利潜」列位复用为「保守日利」（不改窗口/列宽），单元格如 `108金试3`，表头可按保守日利排序；新增第二行右侧「只看可试」。旧乐观值仍在悬停卡片明确标为「日利潜（乐观上限）」，并新增「保守估算 / 建议试单」区、保守售价来源与低可信原因。
- exposes：旧 `pot/du/actDays` 不变；`report`/`active` 新增 `conservativePrice/conservativePriceSource/conservativeProfit/conservativeUnits/conservativeDaily/trial/trialItems/lowConfidence/conservativeReason`，`active` 可传 `sort="conservative"`；新 `conservative {prof,mine,limit}` 只返回可信且可试单的配方；`live` 返回保守常数与覆盖数。

## 商人套利（0.10.0）

- 同一 `WuxianCraftFrame` 的「制造配方 / 商人套利」模式，不新增窗口/Lua 文件。`/zzlr 商人`、`/zzlr 制造` 切模式并显示；普通 `/zzlr`、小地图和 AH 标题栏仍开关当前模式，载入和事件都不会自动开窗。
- 种子 ID 为 `[8925,14341,3371,3372,4291,8343,2320,2321,2604,2605,6260,4340]`。`build_craft.py` 生成 `vendors={item,name,q,icon,stack,sell,original}`，其中 `original=sell×4`；保持 2301 配方/2699 物品。折扣、实测价与库存不写死进生成数据。
- 仅由 `MERCHANT_SHOW` 调用 `CollectMerchant`，要求 `MerchantFrame:IsShown()`。查 `C_MerchantFrame.GetItemInfo(index)`（`MerchantItemInfo` 的 name/texture/price/stackCount/numAvailable）、`GetMerchantItemLink` 和 `C_Item`，完整读取成功后才提交，不翻页、不购买、不拾取、不确认。保存到 `WuxianCraftDB.vendors.items[id]` 后进入关注集合；动态条目没有咕咕价/排名/成交时不伪造。
  - 当前页按商品链接读到第一个空位，最多 100 个位置。非铜币价、无效价或错误读取返回状态，不提交该次记录。手册没有公开本客户端数量 API。
  - `price/rawPrice÷buyStack`、`numAvailable<0 = 不限量` 是根据 API 结构实现的归一化假设；**未实测商人采集，需玩家打开炼金/裁缝供应商一次验证实际折后价与是否限量**。之前这些条目标「估算·未测」，不是假称不限量。
- 设置存 `WuxianCraftDB.vendorSettings`：`capital=10000000`（1000G，铜）、`discount=0.81`、`minMargin=5`（铜）、固定 `fee=0.05`；在控件中分别输入本金(G)、折扣和最低安全垫(铜)。实测成本永远优先，否则 `C=original×discount`。
- 公式：`P=所选拍卖行价格表最低价`，`edge=P-1`，`profit=edge×0.95-C`，`ROI=profit/C×100`，`breakEven=C/0.95`，`padding=edge-breakEven`，正贴边价时 `paddingPct=padding/edge×100`。价源依次为所选拍卖行的 AH 搜索捕获、扫描器、该市场咕咕兜底（无 Auctionator）。
- `du=tv/咕咕价`；可信需成交、咕咕价、在售、排名均有效且 `stockDays=qty/du≥0.2`。`units=floor(min(du×10%,qty×25%)×min(1,rank/90))`；`daily=units×profit`（仅非红）、`capacity=units×cost`、`dailyGroups=units/stack`。缺可信数据不给日利。
- 红灯：利润无效/不正或 `padding<minMargin`；黄灯：低可信，或 `padding<max(2×minMargin,minMargin+1)` 且未红；其余绿。整组可负担才可试单；可信需求上限 `max(1,floor(units/(2×stack)))` 封顶 2 组，低可信最多 1 组；实测限量再受 `floor(available/stack)` 约束，不足一组为 0。
- 汇总统计非红且有建议组的可做数、非红有效日利、首批成本、可信容量/操作组数和非负 `gap=max(0,10000000-daily)`。筛选：可做=非红且组数>0；活跃=`rank≥90`；**只看实测且不限量**=实测且 `limited==false`；操作量可控=有可信 `units` 且 `dailyGroups≤100`。
- 8 组列为：物品(组/估实限量)｜折后/原价｜最低/贴边｜净利/ROI（两个子排序）｜保本/安全垫%｜日销/在售｜保守日利｜批量/风险。卡片有实际价源、次低价、额外 1/5/10 铜净利、公式输入、低可信原因、首批成本和风险说明。商业行只复用 `SearchInAH`，不走 `OpenCraftRecipe`。
- `WB:Expose("vendor")` 支持 `{item,limit=1..100,sort,desc,ah}`，返回 ah/market/settings/summary 和数值索引 top；sort=`consDaily/profit/roi/padding/units/cost/price`。`ns.CalculateVendor`、`ns.GetVendorEval(pm,settings,ah)`、`ns.FilteredVendors` 供只读验证。商人页不调用扫描、搜索或记录行情历史；价格缓存失效时一起失效商人评估缓存（key 含 ah）。
- 首批是验证成交，不是满仓、资本分配或复利；不含押金/上架费/撤单损耗，外部成交不是销售承诺。也不包含压价提醒、自有挂单追踪、真实账本校准。
- 验证：`python tools/check_repo.py`、`git diff --check`、绝对路径 `mcp__wuxian__check`；游戏在线才同步/load 并测试纯函数/expose/隐藏布局。本轮游戏离线，未执行 Lua 运行、真实采集与离屏验证；不能以静态检查替代它们。TOC 版本显示需完整重启游戏。

## 什么时候用

- 玩家问「哪个配方赚钱 / 制造利润 / 实时价 / 刷新利润表 / 趋势 / 哪些卖得快、成交活跃」。
- 玩家学了新专业/专精，或无限图鉴配方有变：重跑 `build_craft.py` 并用 `load WuxianCraft` 热加载。
- 平时不需要重跑脚本：游戏里打开拍卖行就会自动同步扫描并记历史。咕咕活跃数据按天/按需更新（`fetch_turnover.py` 很慢：538 件约 12 分钟，1.3s/件）。

## 步骤（只在需要更新配方/物品结构时）

```
python skills/wuxian-market/sync_market.py --market all --max-pages 0 --no-lua   # 三市场目录（各自断点缓存，429/409 会停下，重跑续传）
python skills/wuxian-craft/fetch_turnover.py --market horde --pace 1.4      # 可选：各市场活跃/成交额（可断点续传）
python skills/wuxian-craft/fetch_turnover.py --market alliance --pace 1.4
python skills/wuxian-craft/fetch_turnover.py --market neutral --pace 1.4
python skills/wuxian-craft/build_craft.py --addons <repo>/AddOns [--skills 171,165,185,...] --fee 0.05 [--refresh-recipes]   # 默认全部专业
mcp__wuxian__load {"target": "WuxianCraft"}
```

- `171`=炼金术，`165`=制皮，`185`=烹饪（默认全含）；专精过滤 `KNOWN_SPEC_SPELLS={10656}`（龙鳞制皮），换号/换专精要改 `PROFESSIONS`、`KNOWN_SPEC_SPELLS`。
- 当前：514 条配方（炼金 167 / 制皮 232 / 烹饪 115），743 种物品；烹饪无专精。烹饪配方多要烹饪用火（`focus` 字段，插件未展示）。
- 输出 `data/craft.json` 和 `AddOns\WuxianCraft\WuxianCraft_Data.lua`（旧文件 `.bak`）。
- 咕咕快照仍是兜底价来源：需要更新兜底时先跑 `skills/wuxian-market/sync_market.py --market all`（`--no-lua` 只写 `data/market_<ah>.json`，部落另写旧 `market.json`；有 429 限流，慢），再跑 `build_craft.py`（`--market-json` 可重复传，默认读三个 `market_<ah>.json`，缺的市场标 `missing` 不借）。

## 口径

- `cost` = Σ 材料价 × 数量；`revenue` = Σ 产物价 × 数量；`profit`（铜）= revenue × (1 − fee) − cost；`roi` = profit / cost × 100。
- 每一行/悬停卡的价源与年龄：0.25.0 起新鲜 = 自己搜索/浏览/扫描 ≤24h 或咕咕快照 `observedCst` ≤24h；旧价（>24h 或无时间戳）仍作参考但不生成目标/可买/机会/最赚信号；有 7 日 `ref` 时 >3× 或 <1/3 为异常价并被排除出目标/利润/机会计算；显示统一为 `刚刚/N 分钟前/N 小时前/N 天前`。`无挂单` 表示本拍卖行整服扫描当前无挂单（价用本市场咕咕兜底参考）；`缺价` 表示本市场无价。没有 Auctionator 来源。
- 悬停行看每个材料的单价与来源时间（材料括号里带“较上次 +/-%”）。

## 数据源

- 配方/材料：无限图鉴 `https://wuxianwow.com/data/page/recipes.json?v=1.60.1.71619-b0c0afd984`、`professions.json`（同 v 参数），缓存在 `data/`。
- 游戏内：`C_AuctionHouse` 搜索 API、`DF_NS.ProfAuctionScanner`（只读，快照归属由本插件打标签）。
- 咕咕活跃：`https://www.guguah.com/api/market-terminal/item/<id>?market_key=forever.pvp.<ah>.cn&part=turnover&snapshot_id=…`（见上）。

## 插件

- `AddOns\WuxianCraft\WuxianCraft.toc` + `WuxianCraft.lua` + `WuxianCraft_Data.lua` + `Inventory.lua` + `Business.lua` + `BusinessUI.lua` + `Workflow.lua`；版本 0.25.0（`WINDOW_VER="0.25.0"`、`Inventory.lua`/`BusinessUI.lua`/`Workflow.lua` 的 `UI_VER="0.25.0"`，旧窗口与子 frame 按版本重建并隐藏；窗口仍 1010×546，顶部只留标题/六页导航/AH 选择器/关闭，选品子签保留制造配方/商人套利，复盘新增经营/生产子页签，悬停卡片 480 宽、`WuxianCraftCardV5`，全部 14 专业两行标签）。`.toc` 版本/标题和 Lua 更新要完整重启游戏后才会永久加载；热加载期间新逻辑已可用。
- 保留 0.10.1（Issue #15）：本插件 `ADDON_LOADED` 初始化 SavedVariables 后按 `minimapAngle` 重摆小地图圆环按钮，`PLAYER_LOGIN` 再兜底；角度按 `[0,360)` 归一化，非法/NaN/±inf 回退 180°。
- 窗口**不会自己弹出**。打开/关闭：
  - 小地图圆环按钮 `WuxianCraftMinimapButton`（0.9.5 起，31×31，贴在小地图圆边、默认 180° 左侧；圈圈底图 `UI-Minimap-Background` + 描边 `MiniMap-TrackingBorder` + 高亮 `UI-Minimap-ZoomButton-Highlight`，图标金币 `Interface\Icons\INV_Misc_Coin_01`；可按住左键绕小地图拖动，角度存 `WuxianCraftDB.minimapAngle`；旧红色「利」按钮 `WuxianCraftLauncher` 已隐藏并被取代）；
  - 拍卖行标题栏按钮「无限千金」（`WuxianCraftAHButton`，在无限副本手册「行情扫描」按钮左边）；
  - 窗口右上角 X；或 `/zzlr`、`/wuxiancraft`。
- 命令：`/zzlr` 开关（无参数默认今日经营）；`/zzlr 今日|home|today`、`选品|pick`、`制造|craft`、`商人|vendor`、`库存|inventory|备料|stock`、`生产|produce`、`销售|经营|business|sales`、`复盘|review` 切阶段并显示；`/zzlr 数据` 打印实时价覆盖、同步记录数和商人汇总；`/zzlr 同步` 立即整服扫描（拍卖行要开着）。
- 交互：专业标签（炼金术/制皮/烹饪）、表头排序（物品/成本/售价/利润/利润率/在售/趋势/活跃/保守日利，同列再点反转）、只看盈利、只看活跃、只看可试、只看我会做、翻页/滚轮、悬停重点卡片（见上）、价格来源、咕咕活跃与最近 11 次同步趋势。
- `WoWBridgeNS["WuxianCraft"]` exposes `toggle`、`report {ah}`、`live {ah}`、`sync`、`trend {item=id, ah}`、`active {minRank, prof, mine, limit, sort, ah}`、`conservative {prof, mine, limit, ah}`、`vendor {item, limit, sort, desc, ah}`、`inventory {item=id}`、`chain {item=id, ah}`、`business`；库存与产业链 expose 均为只读，库存 expose 不初始化库存存档；其余行情 exposes 除 `toggle` 外都返回 `ah`/`market`，默认当前选中/识别拍卖行。
- 热加载小坑：`ns` 命名空间对象跨热加载保留，`MakeWindow` 用 `_craftVer` 判断版本不符时重建窗口；`WuxianCraftDB` 用 `GetDB()` 确保始终指向全局表并完成分桶迁移。
- **0.11.0 未验证项**（需玩家操作，不用 `run`/`try` 代替）：实际走进联盟/中立拍卖行后的自动识别与切换；在三家各搜索一次后实时价只落各自桶；扫描冷却/完成在真实客户端的标签时序；玩家屏幕上的三行 × 两模式布局目视（离屏检查见 PR）。
