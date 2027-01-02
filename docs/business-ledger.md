# 经营账本：制作成本、历次生产与会计口径（0.25.0；数据源核实于 2026-12-27，本版更新于 2027-01-02）

## 0.25.0 数据可信度 + 今日机会卡（Issue #68）

0.25.0 不改变 FIFO、成本分配、目标/报表算法边界或自动同步事件链，只把“这个价格/机会还能不能信”显式化，并把今日页从摘要升级为三段可执行工作区。所有新增报告字段与 `WB:Expose` 字段只增不破坏；不新增定时器、`OnUpdate`、轮询、受保护调用、自动买卖/聊天/邮件/交易，不引入外部网络；机会、库存匹配与制造悬停洞察均按当前价格表/库存快照缓存或懒算，不在渲染中新增全量扫描。

### 统一价格可信度与显示

- **新鲜**：自己搜索/浏览/扫描记录 `t` 距当前 ≤24 小时；咕咕静态快照按 `WuxianCraft_Data.lua` 的 `observedCst` 判断 ≤24 小时。缺时间戳的咕咕记录一律视为旧价。
- **旧价**：>24 小时（含咕咕无时间戳）仍可展示作参考，但 `usable=false`，不生成库存「可降本/可补货/可倒卖」信号、不进入今日机会或可信最赚。标签显示人类可读年龄（`刚刚 / N 分钟前 / N 小时前 / N 天前`）与 `旧价`；旧价页面提示 `先开拍卖行刷新行情/更新数据`，空态同时给出快照年龄与下一步。
- **异常价**：存在 7 日参考 `ref` 且价格 >3×ref 或 <ref/3 时视为异常价，不参与目标、利润、可买信号与今日机会计算；界面按 `异常价` 降级展示。价格来源标签区分 搜索/扫描、咕咕快照、旧价、异常价与缺价。
- 库存、选品、商人、今日的关键行/卡片与页眉/摘要显示价格年龄、来源与行情快照时间；`PriceQuality` / `UsablePrice` / `PriceAgeText` / `PriceSourceLabel` 为统一纯函数入口，`GetPriceMap` 按拍卖行缓存。

### 备料页目标与独立信号

- `ComputeTargets` 排除下游产物报价为旧价/异常价的配方；目标封顶为原料自身参考的 1.5 倍（优先 7 日 `ref`，否则综合加权成本），超过 1.5 倍的目标视为异常并排除出可买类信号；`excludedAbnormal` / `abnormalTargets` / `capBase` / `capSource` 记录原因与封顶基准。
- 保留 `craftTarget` 与 `resaleTarget` 并分别带来源（自制/转卖）；「可降本」「可补货」「可倒卖」为相互独立信号，不再用裸「可买」混合：
  - **可降本**：新鲜非异常现价低于综合成本，且至少省 1 铜；持平显示「不降本」。
  - **可补货**：新鲜非异常现价 ≤ `craftTarget`（自制目标，不用 max(craftTarget, resaleTarget) 的最终目标）；高于成本时明确标 `补货·抬成本 X%`（或独立可补货），成本未知标 `可补货·成本未知`，不显示误导性裸「可买」。
  - **可倒卖**：新鲜非异常现价 ≤ 扣费后的 `resaleTarget`。
  - 旧价/异常价/缺价/成本未知均有独立降级标签；目标副文本解释来源、封顶与异常排除；成本列保留「可降本/追价抬成本」判定；筛选与 KPI 分开统计「可降本」「可补货」，不再出现把旧价/抬成本行混入的「可买 N 项 / M 页」。
- 回归样例覆盖真实关注物品形态：月布不产生 316.77 万金级目标；亚麻布（1金26银）、瑟银锭（6金42银）、水晶瓶（21银5铜）一类异常目标不再驱动可买；水晶瓶不出现裸可买而显示追价抬成本；旧快照明确标旧价且不进入机会信号。

### 今日经营三段

- **今日机会（最多 3 条）**：跨已学专业，只取产物与未被库存完整成本覆盖的原料/缺料价格新鲜非异常、扣 5% 手续费后仍盈利的配方；已由「已跟踪且成本完整」库存覆盖的部分直接用库存成本，不要求该原料市价新鲜；`marketReplacementCost` 在任一原料市价不可用时为 nil/—。库存可做优先，稳定排序不按不可靠的小时成交/`consDaily` 硬排。低置信度配方仅在可信机会不足时以「试单」填充，不伪装成可信机会。每卡显示可做 N 件/操作次数、现有库存成本与市价替换成本口径、单件与建议批量扣费后利润、价格与年龄；缺料/未跟踪材料列出名称；`focusItemID` 优先第一条缺料（含未跟踪）原料，其次第一条已跟踪库存原料，最后才回落产物 itemID，使「去备料」能定位相关原料；操作按钮「看配方」「去备料」只选中并跳转，不自动搜索或打开制作面板；空态显示快照年龄与刷新建议及旧价/异常价/缺价原因计数。目标输入框有焦点时不由渲染覆盖玩家输入。
- **今日进度**：净回款/目标、已知利润/成本覆盖，目标可输入并持久化（DB 字段，默认 1000 金，拒绝非法/过小值），标题显示当前目标。
- **待处理**：138 条银行实盘待核对合并为一条 `打开银行完成实盘核对（138 项）`，账本已观测时折叠；待复盘、未知成本 SKU Top3（标 `成本未知`）合并展示；底部计数为真实可执行动作数（含空态）。
- 今日页比赛/指标仍复用只读报告，不新增存档结构（仅新增目标字段），不自动点击或执行任何动作。

### 选品与商人

- 制造悬停卡新增 `库存可做 N 件` 与缺料/未跟踪材料名称；最近 FIFO 成本取最近一条完整生产记录，并显示最近销售；若最近完整成本高于当前扣费净价或最近销售亏损，单独显示成本/亏损警告；显示最新商店售价与日期。
- 新增「全部职业」切换（只影响制造列表视图，不改变默认专业页签）；今日 Top3 机会跨专业；「最赚」只从当前可信、新鲜非异常且有正保守日利的配方中选择，没有时显示暂无实时机会；低置信度统一为 `数据不足/试单`。
- 商人套利价格质量与统一口径对齐：估算来源明确标 `种子待实测·估算`，实测记录显示最近实测年龄与 `实测 N/M`；旧价/异常价不生成可做机会并标红/显示原因。

### 口径统一、销售可观测性与细节

- 今日 = 本地自然日；近 7 日 = 含今日在内的 7 个本地自然日（与复盘/销售一致）；趋势图仍取真实 `7×24h` 时间窗样本，文案改称「近7天趋势」并保留扫描/样本计数；静态市场 7 日参考统一称「7日参考」，不再冒充实时趋势。
- 销售与复盘显示最近自动同步时间、结果、来源（`Journalator+TSM` 等）与成本覆盖（已知/未知件数）；销售待办/复盘列出未知成本 SKU Top3 与金额；自动同步仍复用现有事件与去抖计时器，不改 Journalator/TSM/同步算法。
- 修复缺失字形：界面不再使用 `⚠`/`▾` 缺字符号，改用稳定字符（如 `▼`）或文字提示。
- 数字与金额继续用 `-`/`—`；未知成本不补 0；`CalculateConservative`、`CraftSummary`、`SummarizeSales` 等对低置信度/缺失可信度保持拒绝，不再出现低置信度行显示保守日利的情况。

### 验证与边界

- 新增 `tests/test_trust_today_025.py`（12 个 0.25.0 场景，覆盖价格新鲜/旧价/异常与年龄、异常目标封顶排除、独立信号与无裸可买、旧价/异常不生成信号与空态、今日 Top3/库存成本/缺未跟踪/试单、最赚与低置信一致、138 银行待办合并与目标持久化、自然周/趋势窗/7日参考、销售同步/覆盖/未知 Top、制造悬停成本警告与商人种子/实测/旧价、0.24 回归冒烟与字形/版本检查）。
- 全套 unittest 通过；`tools/check_repo.py`、`git diff --check` 与 worktree 静态 `mcp__wuxian__check`（不触碰游戏）通过。未新增 `.toc` 文件、SavedVariables 破坏性字段、事件、定时器、`OnUpdate`、受保护调用或自动动作；未同步 AddOns、未 load/reload 或操作游戏，完整重启与实机客户端验收仍由 coordinator/玩家完成。
- 非目标（留待 0.26.0/P1）：跨拍卖行套利、完整倒卖/资金/售罄天数页面、自动执行；不改 FIFO/成本分配/自动同步/Journalator/TSM。

## 0.24.0 页面逻辑规整：统一壳 + 功能页工作台 + 复盘生产子页签（Issue #66）

0.23.0 的六页仍各自带顶部全局双行经营状态条，选品/备料/生产/销售的工作台结构、页面摘要与页脚口径不一致：选品制造表 10 列、备料仍保留结论与 4 KPI、生产仍保留结论/4 KPI/两张图表、销售顶部仍堆今日/7 日/累计摘要与小图。0.24.0 只规整展示层与页面交互，统一 1010×546 窗口壳和四个功能页工作台；`Get*ReadOnlyReport` / `Get*Report` / `WB:Expose` 的字段与数值、FIFO/成本/目标/Journalator/TSM/生产批次匹配算法、自动同步事件链、第三方/暴雪文件和 `SavedVariables`/DB 结构均不变。

### 统一窗口壳与高度归还

- 移除全局 `w.workflowStatus` 双行状态条及其专用库存/经营摘要构建；顶部只保留标题、六页导航（今日经营/选品/备料/生产/销售/复盘）、AH 选择器（部落/联盟/中立，含位置/识别来源 tooltip）与关闭；功能页不再为旧状态条额外生成只读库存报告。热键、命令、拖动、关闭、AH 切换、世界/角色刷新全部保留。
- 页眉改为左短功能副标题（`w.sub`）、中紧凑 AH 异常提示（`w.ahHint`，仅在位置自动识别失败/阵营回退/未识别时显示）与右单行页面摘要（`w.pageSummary`，悬停显示完整口径 `w.pageSummaryTip`）；旧状态条释放的高度归还各页，页脚统一为结果/状态/分页与单行范围说明。
- 全部功能页悬停仍走只读 `ns.ShowRowTooltip` 卡片（无按钮）；右侧抽屉仍是唯一输入入口。操作/失败/状态消息位置固定。

### 选品页（制造配方 / 商人套利）

- 制造表压缩为 8 个决策列：`物品 | 成本 | 售价 | 利润 | 利润率 | 在售 | 活跃 | 保守日利`；趋势、价源、公式、材料明细进入悬停卡。商人表保留原决策/操作列与行内控件（物品(估/实·限)、折后/原价、最低/贴边、单件净利、ROI、保本/安全垫%、保守日销/在售、保守日利、批量风险），趋势/历史/公式/价源进悬停卡。
- 两子页统一交互：点击行只选中/高亮并显示选中行操作条（`w.pickActionBar`），不自动搜索、不自动打开制作面板；制造选中条提供「拍卖行搜索」「看配方」，商人选中条提供「拍卖行搜索」。`SearchInAH`、`OpenCraftRecipe` 等受保护调用只在真实按钮点击回调内触发，并保留未开拍卖行/搜索失败/未学/无配方/打开制作面板失败/未解析物品名（`物品 #N`）提示；过滤、列头排序、翻页、切子页、切页与关窗清选中及悬停。既有 14 专业筛选、只看盈利/活跃/我会做/可试、排序、分页与计算语义不变。

### 备料页

- 保留 0.23.0 五列两行主表、派生信号、chips（全部/可买/待核对/成本未知）、排序、分页、选中条、添加原料、更多菜单、采购/盘点抽屉、核对下一项与悬停卡；移除顶部结论条与 4 KPI 卡，改为单行摘要 `库存 N 件 · 占用 X`（可追加 `成本不完整` / `实盘未观测`，不重复 chips 计数）；原保守估值/浮盈/成本覆盖口径迁入摘要悬停/更多菜单并保持可达，未知不补 0。`核对下一项` 仍在摘要/工具栏右侧。
- 行数提升至每页 12 行并按真实字体重新验证 1010×546 不重叠；`Inventory.Columns`、纯函数与报告语义不变，无新增字段/事件/定时器。

### 生产页与复盘「经营 / 生产」子页签

- 生产页保留 7 列批次表（时间/产物/产出/单件成本/总成本/状态/剩余产出）、chips（全部/近7日/未完整/在库/回到最新）、列头排序、分页、悬停卡与去选品入口；移除顶部结论、4 KPI、7 日成本柱图与原料 Top5，改为单行摘要 `近7日已知制作成本 X · 在库制作成本 Y`（可追加 `成本不完整`，不重复 chips 计数），每页提升至 12 行。批次匹配、成本完整性与未知不按 0 语义不变。
- 复盘新增 `经营 / 生产` 子页签（`ns.reviewTab`）：经营签保留 0.23.0 复盘内容与布局；生产签承接原生产页的近 7 日已知制作成本柱图与原料成本构成 Top5，只读取 `GetProductionReadOnlyReport` 与 `Business.ProductionMetric/Daily/Mix`，不读取经营/库存报告、不建链、不写库、不新增扫描/事件/定时器/自动动作；无数据时保留空态，7 日窗口、图例、未知/缺成本与完整度口径不变。柱图/构成图金额在窄槽位自动改用无单位紧凑格式避免省略号。

### 销售页

- 顶部主按钮「记成交」、次按钮「导入卖家成交」与「更多 ▼」；移除今日/7 日/累计摘要条与小图。自动同步状态与多周期摘要压缩到状态行与「更多」只读菜单；新增内存字段 `ns.businessAutoSyncText` 保留最近自动同步结果文本，避免被行选中/记成交等瞬时状态消息覆盖（不落盘、不改事件链与同步顺序）。
- 主表 9 列：`时间（完整日期时间）| 物品（长名省略+悬停完整名）| 数量 | 净回款 | 已匹配成本 | 实现利润 | 成本覆盖 | AH | 来源`；关键时间/数量/金额/成本覆盖不显示 `…`，列宽不足仅改用紧凑大数格式；operationID、备注、TSM/Journalator 手续费推导与未知成本说明进入悬停卡/更多与详情，长物品名与备注在悬停卡完整显示。行点击仍只选中物品并打开右侧抽屉，不搜索、不写库；抽屉、输入校验、失败提示、手工记账等价性、自动同步、Journalator/TSM 语义与分页保留。

### 今日经营与验证

- 今日经营仅适配新壳（移除顶部全局状态条、使用归还高度），既有 KPI、7 日柱图、行动列表、跳转与范围说明保持不变。全部六页、子页签、抽屉、菜单与悬停卡在 1010×546 真实字体下验证无重叠/溢出，关键值/时间/金额无 `…`。
- 新增 `tests/test_functional_workbench_024.py`（8 个 0.24.0 场景 + 继承的真实字体几何回归），并更新既有 0.23/0.22/0.21/0.20/0.19 相关断言：覆盖统一壳/AH 回退提示/摘要 tooltip、选品行只选中与选中条按钮守卫/失败模式、销售紧凑表与完整悬停卡/抽屉、复盘生产子页签只读与图表语义、生产 12 行巨额值、备料摘要无 chip 计数与大额几何。全套 327 项 unittest 通过，`tools/check_repo.py` 为 OK，`git diff --check` 通过，worktree `mcp__wuxian__check`（目标 `WuxianCraft`）为 0 errors / 0 warnings / 0 notes。未新增 `.toc` 文件、SavedVariables/DB 字段、事件、定时器、`OnUpdate`、受保护调用或自动聊天/邮件/交易/制作/开拍卖行动作；冷渲染/筛选/排序/分页/子页签切换仍不建链或触发报价扫描。本 worker 未合并 PR、未 push main、未同步游戏 AddOns、未 load/reload 或操作游戏；完整重启后的客户端目视与真实存档验收仍需 coordinator/玩家完成。

## 0.23.0 备料页清晰化（Issue #64）

0.21.0/0.21.1 的备料页虽然把 10 列压成 6 列，但主表仍把原始状态、台账/实盘、持仓成本、目标价和可做混排在一起，默认行里「待核对」「成本未知」「缺价」与可买/观望的因果关系要靠悬停才能读清；顶部 4 KPI 也仍有保守估值/浮盈等与当前行动无关的数字。0.23.0 只改备料页的展示派生、五列主表、顶部摘要与库存悬停首行；`GetInventoryReadOnlyReport` / `GetInventoryReport` / `WB:Expose("inventory")` 的字段与数值、FIFO/成本/目标/Journalator/TSM 算法、其他五页、SavedVariables/DB 字段都不变。

### 派生信号与五列两行主表

- **信号解耦（仅 UI 派生）**：`Inventory.Signals(row)` 从原始报告行分别派生三组互不覆盖的信号。买入：现价与目标均有效且为正时 `current <= target` 为 `可买`，否则 `观望`；缺现价为 `缺价`，缺目标为 `无目标`。库存：沿用 `stockTodos` 判定，`physical == nil` 或 `difference == nil` 或 `difference ~= 0` 为 `待核对`，否则 `已盘`。成本：`costComplete ~= true`、`holdingCost == nil` 或 `unknownCostQuantity > 0` 为 `成本未知`。三组可同时出现（如 `[可买] 待核对 成本未知`），chips 计数、筛选（可买筛选在实盘未观测时仍可按派生信号命中）、排序与「核对下一项」统一使用这些派生谓词，而非旧 `status` 文本。
- **主表五列**：`原料 | 库存数量 | 综合成本 | 目标买价 | 当前价`，每格主/副两行。原料列为置顶星标 `★` + 品质色名称 + 买入信号徽标；超宽名称按像素截断 `…`，悬停仍显示完整名称与完整卡片。库存数量列主行 `台账 N 件`（含 `台账 0 件`），副行实盘未观测显示 `实盘未观测` 及短原因（`PhysicalReasonShort`，如 `银行未载`），已观测相等为 `实盘 N · 平`，有差异为 `实盘 M · 差 ±D`；实盘未知永不当 0。综合成本列主行为 `weightedAverage` `/件`（缺 WA 为 `成本未知`，覆盖不完整为 `部分未知`），副行为 `占用 X` 或 `占用未知`；货币格式 `CellMoney` 完整输出金/银/铜（如 `9金50银97铜/件`、`占用 142金64银52铜`；金后银为 0 且仍有铜时省略 `0银`，如 `1金5铜`），仅大额用万金/亿金压缩。目标买价列主行为目标价，副行按派生规则判断降本：`target < weightedAverage` 显示绿色 `低于综合成本 X%·可降本`，`target == weightedAverage` 显示橙色 `等于综合成本·不降本`，`target > weightedAverage` 显示橙色 `高于综合成本 X%·追价抬成本`，WA 未知显示 `成本未知，无法判断降本`，缺目标显示 `缺目标价`。当前价列主行为现价（缺失为 `缺价`），副行 `current < target` 显示 `低于目标 X%`，`current == target` 显示 `等于目标`，否则 `高于目标 X%`；缺失显示 `缺价`/`无目标价`。百分比均以对应分母计算并四舍五入到整数，缺值不按 0。
- **分页与排序**：两行行高在真实字体下需 29.62px（主行 14.769 + 副行 14.85 偏移），加上结论、4 KPI、两条工具栏、状态栏与共享脚注后 1010×546 只能容纳 10 行；因此每页从 0.21 的 12 行调整为 **10 行**（与 0.22.0 生产表一致），而不是任务初稿估计的 12–13 行；这是为真实字体不重叠、不溢出且关键数值不出现 `…` 的必要取舍。五列均可点击列头升/降序，nil 永远最后，默认注意力顺序仍为待核对 → 可买 → 成本/价格未知 → 其他，同级稳定。

### 顶部压缩、结论与悬停

- **4 KPI**：`库存数量`（主值 `台账 N 件`，副行实盘已观测项数或 `实盘未观测`）、`库存占用`（主值已知占用，副行 `成本完整` 或 `成本不完整 · N 项`；悬停提示保留旧保守估值、浮盈与成本覆盖口径，未知保持 `—` 不补 0）、`可买`（派生可买计数，副行 `现价 ≤ 目标买价`）、`待核对`（`stockTodos` 计数，副行未观测/差异项）。结论条保留并在有待办时优先提示「可买 N（可降本 M）」等可行动机会；无数据或成本未知时不编造数字。唯一主按钮仍为「核对下一项」，0.21.0 的工具栏、chips、选中条、更多菜单、抽屉与操作全部保留；选中条摘要压缩为 `已选：名称 · 库存数量 · 买入信号` 以适配真实字体。原六列表格中的「可做」不再占主表列，仍保留在悬停卡「可做次数」与既有计数中。
- **库存悬停卡**：首行结论改由与主表相同的派生规则生成，例如 `可买 · 现价低于目标 79% · 按目标买会抬高综合成本`、`观望 · 待核对(实盘未观测·银行未载)`、`观望 · 现价高于目标 11% · 按目标买会降低综合成本`；状态徽标使用同一 `Signals` 文本。原有指标、批次、价源、估值、产业链和脚注保留，卡片高度仍受 700px 上限约束；悬停不搜索、不写库、不新增事件/定时器/OnUpdate/受保护调用。

### 回归、验证与边界

`tests/test_inventory_clarity.py`（9 项）覆盖派生信号解耦（买入/库存/成本可同时成立）、chips/筛选/KPI 同步、成本与价格百分比边界、数量与成本单元格未知不按 0、Issue #64 四个样例行原始数值与展示值、品质色、结论行动优先、五列排序/分页/选中与只读交互无副作用；`tests/test_inventory_reorg.py` 更新并新增五列单元格/徽标/未知值/注意力排序/分页/结论测试；`tests/test_inventory_ux.py` 更新悬停结论与 10 行布局断言；`tests/test_workflow_real_geometry.py` 新增真实字体用例，使用 Issue #64 四个样例、超长名称、大数值、缺价/成本未知与 10 行满载夹具，断言五列表头、单元格精确文本、关键数值/副行无 `…`、长名称可截断且悬停返回完整名称、1010×546 下控件无重叠/溢出及 10 行双行单元格适配。全套 307 项 unittest 通过，`tools/check_repo.py` 为 OK，`git diff --check` 通过，worktree `mcp__wuxian__check`（目标 `WuxianCraft`）为 0 errors / 0 warnings / 0 notes。未新增 `.toc` 文件、SavedVariables/DB 字段、事件、定时器、`OnUpdate`、聊天、邮件、交易或受保护调用；冷渲染、筛选、排序、分页与核对路径无产业链或报价扫描。本 worker 未同步游戏 AddOns，未 load/reload 或操作游戏；完整重启后的真实字体五列目视、10 行密度、悬停完整名称/卡片高度与真实存档数值仍需 coordinator/玩家验收。

## 0.22.2 修复生产悬停卡原料成本条数值截断（Issue #62）

0.22.1 实机真实存档复核 480 宽生产悬停卡「本次原料成本构成」时，右侧数值栏固定 88px，`金额 · 百分比` 被截断并丢掉占比：批次 `#308`（自由行动药剂）显示为 `11银80铜 · …`、`1银55铜 · 1…` 等。实机 `fonts.body` 测量：`11银80铜 · 58.1%` 101.74px、`1银55铜 · 11.3%` 95.18px、`2金35银 · 100.0%` 103.38px、`9金99银 · 9.9%` 91.08px，88px 必然截断。

### 修复口径

- `WuxianCraft.lua` 共享 `bar(yy, lbl, frac, col, valStr, valCol, labelWidth, valueWidth)` 新增 `valueWidth` 参数（默认 88）。track 宽度改为 `CARD_INNER - labelWidth - valueWidth - 8`，数值栏 `b.val:SetWidth(valueWidth)` 与 `Fits(c, fonts.body, valStr or "", valueWidth)` 共用同一宽度，确保标签、轨道与数值栏不重叠且不超出卡片。其余卡片继续使用默认 `labelWidth=52`、`valueWidth=88`，布局不变。
- 生产记录分支的原料成本条调用改为 `labelWidth=150`、`valueWidth=118`（track 172；标签右缘 166、轨道 166..338、数值栏 346..464），`金额 · 百分比` 完整显示；`%` 文本格式、成本口径、投料匹配（0.22.1 的 operationID=0 规则）、筛选排序分页、只读入口与安全约束都不变。未新增事件、定时器、SavedVariables 字段或受保护调用。
- 版本统一升至 0.22.2（`.toc`、文件头、`WINDOW_VER`、各 `UI_VER` 与所有测试版本断言），热加载时旧 frame/卡片按版本重建。

### 回归与验证

`tests/test_workflow_real_geometry.py` 的生产悬停卡夹具改用 Issue #62 实机最大形态文本（`黑口鱼油 ×2` / `11银80铜 · 58.1%`、`1银55铜 · 11.3%`、`2金35银 · 100.0%`、`9金99银 · 9.9%` 与长名称多位数量），断言所有显示的 `bars[i].lbl`/`bars[i].val` 文本不含 `…`、宽度不超过各自 `_w`，且标签、轨道、数值栏都在卡片内并互不重叠；`tests/test_inventory_ux.py` 断言非生产卡片仍保持默认 52/88。全套 297 项 unittest 通过（6.764s），`tools/check_repo.py` 为 OK，`git diff --check` 通过，worktree `mcp__wuxian__check`（目标 `AddOns/WuxianCraft`）为 0 errors / 0 warnings / 0 notes。本 worker 未同步游戏 AddOns，未 load/reload 或操作游戏；实机复核与真实字体目视仍需 coordinator/玩家验收。

## 0.22.1 修复生产投料把 operationID=0 当有效键（Issue #60）

0.22.0 的 `Business.ProductionOperation` 用 `Finite(value) or OperationID(value)` 解析操作键，`0` 为真值，被当成有效操作键；匹配时只要 operationID=0 且 recipeID/outputItemID/outputQuantity 相同，就会把所有未分配投料全部分配给第一个批次。

### 实机证据与修复口径

- 实机存档（65 次制作、166 条 `craft_consume`）：47 个 crafted 批次的 `evidence.operationID` 为 `0`、18 个为正数；119 条 consume 的 `craftOperationID` 与 `evidence.operationID` 为 `0`、47 条为正数。旧逻辑下只有 25 个批次匹配到投料，40 个批次错误「未关联投料明细」；批次 `#226`（真实成本 1829 铜）吞并 40 条投料、明细合计 36419 铜（差 -34590）；`#308` 本应匹配同秒 3 条投料（1180+155+40=1375）却显示 0 条。
- `Business.ProductionOperation` 现在把数值 `<= 0`（含 `0`）、`nil`、空串/纯空白、去空白后等于 `"0"` 的字符串一律返回 `nil`，视为缺少操作键；正数保留，非空且不为 `"0"` 的非数值字符串沿用原有长度限制保留（如 `"craft-op-abc"`，最长 128 字符）。正数与可转数值的正数字符串仍归一为同一数值，可互相匹配。
- 有效操作键的批次仍必须 `operationID + recipeID + outputItemID + outputQuantity` 全匹配（不要求同秒）；缺操作键的批次仅与缺操作键的投料按 `time + recipeID + outputItemID + outputQuantity` 同秒回退；一条 consume 只归一个 run，未匹配 consume 仍进入全局原料构成。其余 0.22.0 口径、UI、卡片、排序、分页、只读入口与安全约束不变。
- 仅把 `0` 视为缺失后按现有同秒回退对实机存档离线模拟：65/65 批次全部匹配、166/166 条投料唯一归属、0 条未匹配、0 条差额、每批次最多 5 条投料。

### 回归与验证

`tests/test_production_dashboard.py` 新增：多个 `operationID=0` 批次（3 批各 2–3 条同秒投料 + 1 个不同秒批次）逐批核对 `materialsMatched`、`materialsSum`、`materialsCostDelta == 0` 与 `unmatchedConsumeCount == 0`；`0`、`"0"`（含首尾空白）、负数、空串、纯空白与 `nil` 均视为缺失并按同秒回退，正数与有效字符串操作键保持跨秒匹配、超长字符串视为缺失；`#226` 形态的 40 条同配方/产物/数量 legacy 投料不被单批次吞并，`#308` 同秒 3 条投料合计 1375 且差额 0、未匹配 40；300 个 `operationID=0` runs + 900 consumes 的报告加视图 `os.clock < 100ms`。全套 297 项 unittest 通过（7.469s），`tools/check_repo.py` 为 OK，`git diff --check` 通过，worktree `mcp__wuxian__check` 为 0 errors / 0 warnings / 0 notes。本 worker 未同步游戏 AddOns，未 load/reload 或操作游戏；实机存档复核、真实字体与客户端看门狗仍需 coordinator/玩家验收。

## 0.22.0 生产页：制作成本与历次制作记录（Issue #58）

生产页由「仅剩余大于 0 的 crafted 批次与 4 个剩余 KPI」改为结论、KPI、图表、筛选排序和历次记录组成的只读驾驶舱。全部有效 crafted 批次都保留，包括已经卖光或消耗光的批次；本页不生成生产计划、不自动制作，也不读取价格来估算回款。

### 数据口径与纯派生

- `ns.GetProductionReadOnlyReport()` 只调用当前角色的 `ns.PeekInventoryChar()`，再交给 `Business.ProductionReport(char, now)`。生产记录本体不调用 `GetInventoryChar()`、库存报告、价格表或产业链，不创建/规范化角色库存存档；全局顶部状态栏仍沿用原有轻量经营/库存摘要。报告与 `ProductionMetric/Daily/Mix/Trend/Conclusion/KPIs/View/RowConclusion` 均只创建派生表，不改写 lots/entries。
- run 取 `source=="crafted"` 且 itemID、quantity 有效的批次，保留旧无 evidence 批次。`costComplete = totalCost ~= nil and evidence.costComplete ~= false`；`knownCost = totalCost or knownConsumedCost or 0`。未完整批次的 unitCost 为 `nil`，不参与单件比较或加权趋势，未知成本不冒充 0。remaining、remainingCost、recipeID、operationID、itemGUID、暴击和多产标记均直接保留；在库成本只汇总 remaining>0 的 remainingCost，未知批次单独计数。
- consume 取 `craft_consume`。优先用 `operationID + recipeID + outputItemID + outputQuantity` 匹配；双方缺 operationID（`<= 0`、空串、去空白后的 `"0"` 均视为缺失，见 0.22.1）时才回退到同秒及相同配方、产物、产出数量。run 按 time/id、entry 按 id 顺序贪心分配，一条 consume 只归一个 run。无法匹配的 consume 仍进入近 7 日全局原料构成。
- run 材料按试剂聚合 quantity/knownCost/costComplete；记录匹配笔数、旧记录缺明细、材料完整性和明细合计。`materialsSum` 与 run.knownCost 不同只提示差额，卡片和汇总仍以批次成本为准。
- 日界与 `CalendarReport` 相同：近 7 自然日为 `[todayStart-6*86400, todayStart+86400)`，前 7 日为 `[todayStart-13*86400, todayStart-6*86400)`。单件趋势只取完整批次，按 `ΣtotalCost/Σquantity` 加权；任一期样本不足或前期基数为 0 都保持「—」。行涨跌只对比同一产物上一条完整 run，time 相同按 id 先后。

### 页面、图表与悬停卡

- 顶部结论覆盖空记录、近 7 日未完整、正常升/降/平、完整样本不足、近 7 日无制作但有历史。4 KPI 为近 7 日制作、近 7 日已知成本、加权单件趋势、在库制作成本；副文保留完整/未完整、最近时间、前后两期单件与未知在库批次数。
- 左图 `DashboardUI.DailyCostBars` 固定 7 柱，按当日 knownCost 绘柱，含未完整批次用 warning 色并显示逐日完整/未完整数量。右图 `CostMixBars` 固定 6 行，对窗口内所有 consume（含未匹配）按试剂聚合，金额降序、itemID 处理并列，显示 Top 5 与其他；总额 0 保持空态。两图只修改预建控件，悬停用 GameTooltip。
- 全部/近 7 日/未完整/在库 chips 的计数不随当前筛选变化。时间、单件成本、总成本（knownCost）、剩余支持升降排序，nil 始终最后，主值相同按 time desc、id desc，保证确定性。每页 7 行，切筛选/排序回第 1 页，数据变少夹紧页码，单页仍显示 1/1；另有「回到最新」。四类空筛选各有独立文案。
- 480 宽 `WuxianCraftCardV5` 新增 productionRun 分支，复用现有对象池、文字截断、屏幕夹紧与隐藏路径。卡片包含品质标题、成本/暴击/额外徽标、首行结论、总成本或已知成本、单件、剩余/产出与剩余成本、Top 5+其他原料构成，以及缺明细和差额提示；脚注保留时间、配方、批次与自动归档来源。翻页、切筛选、切模式、离开行和关窗都会隐藏旧卡。

### 离线验证与未实机项

`tests/test_production_dashboard.py` 用真实 Lua 覆盖完整/未完整成本、剩余为 0、暴击/额外、操作键与同秒匹配（含 0.22.1 的 `operationID <= 0`/`"0"` 缺失回退与 `#226` 形态回归）、consume 唯一归属、未匹配全局构成、明细差额、自然日边界、加权趋势、Top 5+其他、四类筛选、稳定排序、分页夹紧、结论/KPI、只读入口和悬停生命周期。300 runs + 900 consumes（正数键与 `operationID=0` 两种形态）的报告加视图以 `os.clock` 断言小于 100ms，避免把离线报告扩成客户端看门狗风险。

真实字体几何夹具使用 65 条合成制作记录，覆盖四位筛选计数及 ` ●`、排序箭头、完整/暴击/额外状态、各列、结论、KPI、两图副题、分页、脚注和卡片文字槽位；重复 Render 的 frame/font/texture 数量不变。最终离线验证（含 0.22.1 回归）：全套 297 项 unittest 通过（7.469s），`tools/check_repo.py` 为 OK，`git diff --check` 通过，worktree `mcp__wuxian__check` 为 0 errors / 0 warnings / 0 notes。没有新增 `.toc` 文件、SavedVariables/事件、轮询、`NewTicker`、`OnUpdate`、受保护调用或自动动作。本 worker 未同步游戏 AddOns，未 load/reload 或操作游戏；真实存档的 65 次制作/166 条投料、屏幕目视和客户端看门狗仍需 coordinator/玩家验收。

## 阶段 0：可确证字段与边界

核实于 2026-12-27。只读检查了本机 Journalator 的 `Source/Monitor/AuctionMail.lua`、`Source/Monitor/AuctionPosting.lua`、`Source/Constants.lua`、SavedVariables 的结构，以及当前游戏中日志的**字段名、类型和数量**。TSM v4.15.15 的 `Transactions.lua` 与本机 `TradeSkillMasterDB` 只读确认了 `CSV_KEYS`、Auction/Trade/Vendor 分布和每件净价样例；本插件不需要 TSM 全局 API。仓库不包含原始角色、账号、服务器、物品链接或真实成交样本；测试全部使用合成数据。

## 0.21.0 备料页（原料库存）信息重组

Issue #55 只重组备料页和库存悬停首行；今日经营、选品、生产、销售、复盘的布局、文案与交互保持原样。所有展示均来自 `GetInventoryReadOnlyReport({skipChain=true})`、`Dashboard.InventoryHealth` 和固定容量 `DashboardUI.Conclusion/Metric`，不改报告、账本、FIFO、未知成本、定价口径或 `WB:Expose("inventory")`。

### 四层渐进披露

- **L0 结论与 KPI**：结论优先级固定为「空库存 → 待核对 → 成本/估值不完整 → 可买 → 健康」。4 KPI 为已知占用、保守估值/浮盈、成本覆盖、待核对；部分成本/估值明确标「部分」或「—」，台账为 0 时覆盖为「—」而非 0%。唯一主按钮「核对下一项」只在当前筛选/排序内循环选中待核对项并翻到对应页，不搜索、不写库、不开抽屉、不建产业链；当前筛选没有待核对项时禁用并说明。
- **L1 六列决策清单**：原料、实盘/台账、状态、当前价→目标买价、可做、持仓成本。可买空间为 `(target-current)/target×100`，高于目标为 `(current-target)/target×100`；缺价保持「—」，不按 0。大数字仅以万/亿压缩显示，报告原值不变。筛选为全部/待核对/可买/成本未知，变更后页码归 1；默认顺序为置顶 → 待核对 → 可买 → 成本未知/缺价 → 其他，同级按报告原索引稳定排序。六个列头均可升降排序，未知值总放最后，「回到注意力排序」显式恢复默认。每页 12 行，保留原 `w.prev/w.next/w.pageText/w.note`。
- **L2 库存悬停**：标题下的第一行新增待核对、成本未知、缺价、可买或不建议追价结论；原实盘/台账、目标、批次、估值、价源、产业链、叶子占比和脚注全部保留。产业链仍只在单行悬停时经 `Inventory.EnsureChainFields` 补齐；制造与商人卡不变。
- **L3 选中行与低频操作**：选中条显示摘要及记采购、期初/盘点、置顶、移除。采购/盘点在右侧 292 宽抽屉中编辑，主表 compact 至 690 并隐藏价格/可做/持仓成本；打开时捕获 itemID，避免后续选中变化写错物品。确认分别直接调用原 `ns.RecordManualPurchase` / `ns.StocktakeInventory`，数量、单价、总价、AH 参数与直接调用一致；成功关闭并刷新，失败保留抽屉和输入且不写库，Esc/取消/切阶段/关窗清理瞬态。更多菜单仅含「填入光标物品」和「导入 Journalator」，只在显式点击时执行；光标操作仍只读 `GetCursorInfo`，不使用、移动或清空物品。

### 回归、几何与边界

`tests/test_inventory_reorg.py` 以 Lupa 执行真实 Lua，覆盖结论优先级、KPI 未知/零台账、六列格式、稳定排序、筛选、12 行分页、核对循环、悬停结论、显式菜单、采购/盘点与直接写库逐字段等价、失败原因及固定 UI 对象复用。真实字体桩还检查 1010×546 主屏、六列单元格、长名称/大数值、compact 抽屉和更多菜单；覆盖层与背景的有意遮挡不计为文字碰撞，覆盖层内部仍检查边界、宽度与重叠。

### 0.21.1 实机字体 follow-up

客户端 1.60.1.71619、2560×1440、ARKai_T 15px 暴露三处旧桩未复现的截断。四个 chips 重排并为激活 ` ●` 与四位数计数留宽，「更多 ▼」保持 x=918；排序列名改为「可做」，单元格的次数语义不变；采购/盘点 hint 缩短为「单价/总价二选一；金/g、铜/c」「数量=实盘目标；成本可空=未知」「增减按 FIFO；未知成本不按 0」，AH hint 保持原文。真实字体回归覆盖 114/9999、全部列头箭头及两种抽屉全部 hint，hint 实测宽度上限断言为 250px，且相对 268px 控件保留至少 18px 余量。版本统一升至 0.21.1，使热加载时旧 frame 按 `UI_VER` 重建；其余布局、报告和账本口径不变。

同一真实 2699 节点/2301 配方/28 关注快照的 Lupa 离线计时（`time.perf_counter`，毫秒；冷/热/失效各 5 次，六动作组 7 次）：

| 路径 | 中位数 | 最小–最大 |
|---|---:|---:|
| 冷首次打开备料 | 28.267 | 27.483–29.374 |
| 热备料整窗 Render | 25.612 | 24.741–35.630 |
| 价格失效后备料整窗 Render | 25.002 | 24.235–52.773 |
| 筛选→排序→回默认→核对→下一页→上一页（6 次 Render） | 205.543 | 194.997–238.611 |

动作组的产业链/报价搜索调用均为 0，UI 对象数 233→233。全套 267 项离线测试通过。上述数值只用于离线量级比较，不是 WoW 客户端看门狗、真实字体或图形卡实测。

没有新增 `.toc`、SavedVariables/DB 字段、轮询、`NewTicker`、`OnUpdate`、受保护调用、自动交易、聊天、邮件或邀请，也不修改第三方插件或 Blizzard UI。筛选、排序、翻页、核对和首屏均不新增报价扫描或建链。本 worker 未同步游戏 AddOns，未 load/reload 或操作游戏；coordinator/玩家仍需在完整重启后目视检查四层布局、菜单与抽屉遮挡、长文本、真实 AH 行点击、采购/盘点持久化、光标只读行为和冷/热渲染看门狗。

## 0.20.0 图表化经营驾驶舱

Issue #53 将六阶段页统一为「结论先行 → 核心 KPI → 图表证据 → 行动/风险」。本版只从每轮 `ns.Render` 共享的 `GetBusinessReadOnlyReport`、轻量 `GetInventoryReadOnlyReport({skipChain=true})` 和制造本轮现有 `GetEval` 结果派生展示，不增加账本字段、重跑评估或建立产业链。

### 共享口径与组件

- `Business.CalendarReport` 按客户端自然日生成最近 7 日及前 7 日汇总；它不改写原 `report.week` 的最近 `7×86400` 秒滚动窗口（0.25.0 起 `report.week` 统一为含今日 7 个自然日）。`generatedAt` 让同一轮页面使用同一个日界线。只有前 7 个自然日有成交才显示环比；前 7 日有成交但净回款基数为 0 时明确说明，不制造百分比。
- `GoalProgress` 的文字保留真实百分比与完整差额，只有绘制比例钳制在 0–100%；超额以文字、数值和进度色共同显示。今日结论固定为「无已记成交 → 达标/超额 → 未达标差额」，无成交可等待、检查自动同步或首单入账，手工入口仅是兜底；没有时间依据时不预测剩余时间。
- 近 7 自然日柱图以净回款和已知利润的实际正负跨度自适应，今日高亮，有日期、值、图例、空态和逐日悬停。目标远高于实际时不压扁柱体，改在副标题注明；正负值共用绘图区内的零轴，“最高日”只取净回款峰值。
- `ProfitComposition` 只把成本完整成交计入成本/费用/已知利润的 100% 构成，成本数量覆盖仍统计全部有效成交。任一完整成交亏损时保留已知利润和亏损说明，不绘制负宽或伪装 100% 构成。`SKUProfitRanking` 排除未知成本 SKU，按利润降序、itemID 升序处理并列，截 Top 6；占比以截断前全部可排行 SKU 的绝对利润和为分母，排行从零轴向正负展开，并显示排除数。
- `AgeDistribution` 使用互不重叠的 `0–7 / 8–30 / 31–60 / 61+` 天桶，其中 `8–30天` 包含 `ageDays=30`；`staleCost` 沿用原长期未售口径 `ageDays>=30`，因此 30 当天的已知成本会同时进入该分布桶和长期未售占用。这是分布与风险两个不同维度，不是分布桶之间重叠或同一指标重复计算；未知成本和未知年龄只计数、不补 0。周转仍取原报告按库龄排序的最老剩余批次，至少跨 3 个自然日才显示，否则为「样本不足」。
- `DashboardUI` 提供固定容量 KPI 卡、进度条、自然日柱图、正负排行、构成条、库龄条、结论条和销售紧凑小柱图。创建只发生在 UI 构建或 `UI_VER` 重建，Render 只修改已有 frame/texture/font 的属性；空态后恢复数据时会重新显示所有文字槽位。语义色之外始终有文字、数值或图例。

### 各页信息层级

- **今日经营**：顶部结论；净回款/1000 金目标、已知利润/成本覆盖、已知库存占用/保守估值与风险、待办/最优先动作四张 KPI；自然日双系列柱图；原待备料/待生产/待记销售/待复盘口径和「去备料/去生产/去记销售/去复盘」保留。无真实待办有独立空态；缺价估值显示「—/缺价」，不显示「部分0铜」。
- **复盘**：结论同时概括自然日 7 日和累计表现，并选择未知成本、长库龄或关键 SKU 作为风险/驱动；四 KPI 为 7 日净回款及日均/有条件环比、累计已知利润及数量覆盖、库龄 ≥30 天已知占用及占比、原口径周转。图表为自然日净回款/已知利润、累计构成及覆盖、SKU Top 6 和库龄分布，保留下方数据质量与只读口径。
- **选品**：复用本轮 `all`，不重跑 `EvalAll`。摘要中的最赚配方、单件利、保守日利、利润率和可试数量均来自同一利润冠军行；保守日利比例条仍以全部评估的最大非负值为基准。原筛选、排序、分页、悬停和点击链不变。
- **备料**：操作带右侧显示已知占用、保守估值、成本数量覆盖和实盘风险；轻量报告在页面内直接复用，首屏仍零建链。两条操作带、15 行表格、分页、点击搜索和按需悬停补水不变。
- **生产**：只汇总 `source=="crafted"` 且剩余>0 的批次，显示批次数、剩余数量、预计保守回款和剩余已知成本。全缺价时回款为「—」，部分缺价明确标「部分」，未知成本批次不按 0；「去选品」和只读批次表保留。
- **销售**：保留今日目标细进度条、自然日小柱图和今日/滚动 7 日/累计摘要。主表、compact 列隐藏、记成交抽屉、导入按钮、操作 ID 去重和分页不变。

### 离线性能与几何证据

同一高分辨率墙钟脚本、同一真实 2699 节点/2301 配方/28 关注快照、每页五次中位数，对 `origin/main` 的 0.19.3 与本版做离线 A/B（毫秒；冷/热/价格失效后整窗 Render）：

| 页面 | 0.19.3 冷 | 0.20.0 冷 | 0.20.0 热 | 0.20.0 失效后 |
|---|---:|---:|---:|---:|
| 今日 | 31.90 | 28.35 | 26.51 | 27.02 |
| 复盘 | 31.06 | 29.58 | 26.96 | 29.74 |
| 备料 | 31.94 | 30.41 | 27.89 | 29.17 |
| 制造 | 54.71 | 53.53 | 34.15 | 29.54 |
| 销售 | 31.31 | 29.11 | 27.47 | 28.03 |
| 生产 | 32.38 | 29.53 | 27.26 | 28.14 |

本组冷态最高 53.53ms，低于建议 150ms；同脚本冷态没有回退，热态最大差异为制造约 +1.70ms。所有非库存页、库存首屏及失效后 Render 的结构回归仍断言 `GetChain=0`，`EvalAll` 断言 `Chain.EvaluateRecipe=0`。这些是 Lupa 离线数值，不是客户端看门狗或图形卡实测。

真实字体桩覆盖 1010×546 全阶段、销售抽屉及含成交/未知成本/负利润/长 SKU 的今日、复盘、销售、生产；检查可见文字不重叠、不越窗口，KPI 关键值和结论不截断，图表纹理不负宽、不越界，空态转有数据后的文字可见。色板 `#3987e5 / #d95926 / #199e70` 已通过暗色 surface `#1a1a19` 的 lightness/chroma/CVD/normal-vision/contrast 校验。

### 安全与未实机项

没有新增轮询、`NewTicker`、`OnUpdate`、受保护调用、自动交易、聊天、邮件或 SavedVariables 字段；没有修改第三方插件或 Blizzard UI。`.toc`、主窗口和各子 `UI_VER` 升至 0.20.0，旧 frame 通过版本守卫隐藏并重建。

本 worker 未同步游戏 AddOns，未 load/reload 或操作游戏。coordinator/玩家需完整重启后目视检查六阶段、6 行排行、正负柱图、超额进度、空态与长文本；核对自动同步后的自然日界、未知成本、库龄和周转；执行原有点击搜索/选品、记成交、抽屉、筛选、排序、分页和悬停；在真实客户端复测冷/热/失效渲染及无 `script ran too long`。

## 0.19.3 库存冷首屏、制造评估与悬停按需产业链

Issue #51 在 0.19.2 实测仍会超时：28 个关注物品进入库存模式时仍走完整报告；冷 `GetPriceMap` 约 42–68ms、冷 `GetChain` 约 84.8–89.1ms，价格表与裸链已热时完整报告仍约 52.4ms，并物化 490 个 items / 592 个 requirements / 513 个 exposure。制造/选品页的 `EvalAll` 还为全部 2301 条配方同步调用 `Chain.EvaluateRecipe`。0.19.2 的真实快照回归只使用默认单关注，且有一条测试明确要求库存模式建完整链，因此没有覆盖这两条路径。

### 改动

- **库存首屏零建链**：`Workflow.GetReports` 在所有模式（含库存）都只调用 `ns.GetInventoryReadOnlyReport({ skipChain = true })`；`RenderInventory` 没有共享报告时也走同一轻量路径。状态栏和 10 列表格只读取成本、实盘、台账与目标字段，首屏及 `InvalidatePrices()` 后的下一次可见 Render 都不调用 `GetChain`。
- **库存悬停按需补水**：轻量行带仅运行时标记 `_chainPending`；`Inventory.EnsureChainFields` 在 `RowTooltip` / `ShowRowTooltip` 中只对被悬停行调用 `Chain.Get` 与 `Chain.LeafShares(chain, id, 3)`，补齐身份、结构下游、示例、在售、纯自制、最佳取得、原因、替代路线与叶子占比。弱键缓存按行和当前价格表身份复用；价格失效后行仍保留轻量标记，但缓存不再匹配，悬停按新价格重算。完整报告与轻量行共用同一填充函数，缺失纯链成本仍为 `nil` 并显示 `—`。
- **公开库存接口保持完整**：无参 `ns.GetInventoryReadOnlyReport()`、`ns.GetInventoryReport()` 与 `WB:Expose("inventory")` 仍计算全部关注物品的产业链字段；`Expose("inventory")` 不接受外部 `skipChain`。
- **EvalAll 不做同步链工作**：`EvalAll` 不再 `GetChain`，也不再为 2301 行逐行执行 `Chain.EvaluateRecipe`；基础 `ev` 字段、顺序、`known` 重算、排序与 `EvalResult` 不变。制造/选品悬停仅在被悬停时调用一次 `Chain.EvaluateRecipe` 并把结果缓存在该评估行上，`report/live/active/conservative` 冷启动与失效后都不触发配方链。
- **不越界**：没有新增轮询、`NewTicker`、`OnUpdate`、分帧、延时重试、受保护调用、自动交易或 SavedVariables 字段；`business.version=1`、`inventory.version=1`、`SavedVariables: WuxianCraftDB` 不变。0.19.0/0.19.1 的自动销售同步、去重和会计口径不改。

### 离线前后耗时（真实 2699 节点 / 2301 配方 / 28 关注，Lupa `os.clock`，五次中位数，仅供量级参考）

| 路径 | 0.19.2 | 0.19.3 |
|---|---:|---:|
| 冷整窗 Render（库存） | 约 75ms | 约 17ms |
| `InvalidatePrices` 后整窗 Render（库存） | 约 39ms | 约 17ms |
| 冷整窗 Render（制造） | 约 121ms | 约 28ms |
| `InvalidatePrices` 后整窗 Render（制造） | 约 98ms | 约 32ms |
| 库存首悬停（0.19.2 已首屏预付） | 约 1ms | 约 32ms |
| 库存失效后首悬停 | 约 0ms | 约 13ms |
| 制造首悬停（0.19.2 已逐行预付） | 约 0ms | 约 35ms |
| 制造失效后首悬停 | 约 0ms | 约 13ms |
| 重复悬停 | 约 0ms | 约 0–1ms |
| 热 Render（库存/制造） | 约 18/16ms | 约 14/16ms |

0.19.3 把库存与制造的首屏链成本移到实际悬停：库存“首屏+首悬停”仍约 49ms，制造“首屏+首悬停”约 63ms；不悬停时首屏更轻。真实客户端的单行 `Chain.Get` / `LeafShares` 与图形卡耗时仍须实机复验，不能用 Lupa 数值代替看门狗验收。

### 等价性与回归

- 把 0.19.2（`ada8c11`）与 0.19.3 在同一真实快照上导出 `EvalAll` 全部 2301 行的非 `chain` 字段，并导出 `report/live/active/conservative/inventory`，逐字段规范化 diff 均为 0。
- 真实 28 关注夹具固定包含 `13468`（共享下游叶子）、`3577`（多替代路线）与 `7076`（真实未知环/纯链成本缺失），其余补高频叶子与中间品；断言完整/轻量行的全部非链字段相同，悬停后的全部链字段与完整报告相同，重复悬停不重复计算，失效后重算，缺失纯链显示 `—`。
- 结构预算用 `GetChain` / `Chain.EvaluateRecipe` / `Chain.Get` / `Chain.LeafShares` 调用次数和物化节点数，不设脆弱墙钟门槛；库存首屏、失效后 Render、四个公开评估 Expose 均不调用逐配方链。

### 真实客户端复验项

- 完整重启后首次 `/zzlr 备料`、库存页与 `ns.ToggleWindow(true)` 不再 `script ran too long`，首屏不建链。
- 悬停共享原料、多替代路线、未知环和缺价物品时，卡片字段与完整 `WB:Expose("inventory")` 一致，缺失值保持 `—`。
- 浏览行情触发 `InvalidatePrices()` 后，库存与制造页下一次 Render 以及随后首悬停均低于冷 100ms / 热 50ms 目标。
- `/zzlr 制造` 首屏与悬停的 `cm` 字段，以及 `WB:Expose("report"/"live"/"active"/"conservative")` 数值与 0.19.2 一致。

本节是离线实现与回归记录；本 worker 未同步游戏 AddOns，未 load/reload 或操作游戏。

### `Journalator.State.Logs.Invoices`

`AuctionMail.lua` 从 `GetInboxInvoiceInfo` 写入：

| 字段 | 可确证语义 | 本插件用途 |
|---|---|---|
| `invoiceType` | `"seller"` 为卖家成交邮件；`"buyer"` 为采购邮件 | 卖家导入只接受 `seller` |
| `itemLink` | 发票对应物品链接；seller 纯金币邮件通常没有此字段 | 能解析时优先使用 |
| `itemID` | 可选显式物品 ID | 链接不可用时，仅接受有效正整数 |
| `itemName` | seller 纯金币邮件的物品名称 | 无链接/有效 ID 时，仅在 `WuxianCraftData.items[id].name` 中唯一匹配才使用；同名多 ID 或未收录跳过 |
| `count` | 整批数量 | 销售数量 |
| `value` | 该封邮件的整批金额 | 成交总额 |
| `consignment` | 邮件记录的佣金/手续费字段 | 卖家实际手续费；缺失或非法即跳过，不当作 0 |
| `deposit` | 邮件押金字段 | 只用于去重证据，**不纳入利润** |
| `time` | Journalator 收到/处理邮件时调用 `time()` 的时点 | 记为 `mail_processed`，不是拍卖行成交时刻 |
| `source` | `{character, realm, faction}` | 角色、Journalator realm 域及阵营证据 |

游戏只读字段检查实际同时观察到 `buyer` 和 `seller`；seller 的纯金币邮件字段为 `invoiceType/itemName/count/value/consignment/deposit/time/source`（部分还有 `playerName`），其 `itemLink` 和 `itemID` 可缺省。`ProcessMailWithMoney` 对无物品附件的 seller 邮件调用 `SaveInvoice` 时不传 `itemLink`。本版不把名称当作模糊猜测：只接受本地数据物品名的唯一精确匹配；未收录名称以 `unresolved_item_name` 跳过，同名多 ID 以 `ambiguous_item_name` 跳过，均计数且不写库。一次只读计数中，93 条 seller 的 58 个不同名称有 53 个可在当前 `WuxianCraftData.items` 唯一解析、0 个歧义、5 个未收录；这些是数量统计，不含任何真实名称样本。`consignment` 的「邮件字段位置」由 Journalator 源码确证；它是否与本客户端每类商品的实际应收手续费完全一致，仍需玩家用一笔已知成交做验收。

去重键为：

```
journalator:character:realm:time:itemID:count:value:consignment:deposit
```

缺 `deposit` 时最后一项为字面 `unknown`，不会补 0。该键可防重复扫描；由于日志没有官方唯一发票 GUID，完全相同的合法重复邮件会视为同一笔，文档不把它称为全局唯一交易 ID。

### 挂单、过期、撤单与退款

- `State.Logs.Posting`：`buyout`、`bid`、`count`、`deposit`、`time`、`source`、`itemLink`。这是**挂单记录**，`buyout` 不是成交价。
- `State.Logs.Failures`：`failedType="expired"|"cancelled"`。这是**过期/撤单**，绝不能当成交。
- 本版不根据 `Posting` 或 `Failures` 推导销售，不把库存减少当成交。
- 当前卖家导入未识别退款/退佣冲正记录，不虚构冲销；后续取得可确证证据再处理。已有不可变流水不会被自动改写。
- `source.faction` 可给部落/联盟提供证据：能映射为 `horde` 或 `alliance` 时，成交 AH 就记该阵营，**不依赖当前界面查看的 AH**；查看中立或另一阵营时也绝不会改记。无法映射（缺失、未知、中立）才以 `ah_unverifiable` 跳过；中立手工记账仍保留。
- `source.character` 必须与当前角色匹配，`source.realm` 必须与 `Journalator.State.Source.realm`（缺失时用库存身份 realm）匹配。缺证据、跨角色、跨域均跳过并计数；当前查看 AH 不参与导入归属判断。
- 0.19.0 起，seller 导入由现有登录/邮箱/AH 事件链自动触发，也保留「导入卖家成交」按钮强制再同步；两条路径共用 `ReadSellerInvoices`、`Business.MapSellerInvoices`、`Business.CommitSale` 与 `business.imported`。读取 `State.Logs.Invoices` 或现有 `Archiving.GetRange(0,"Invoices")`，不修改 Journalator。

## 0.19.2 冷启动与价格失效后的渲染预算

Issue #49 在 0.19.1 实测：热加载后首次 `/zzlr 销售` 在 `BuildChain` 的 requirements 展开处 `script ran too long`，冷启动 `ns.ToggleWindow(true)` 在 `ChainNumber` 处超时；冷 `GetPriceMap` 约 42.9ms、冷 `GetInventoryReadOnlyReport` 约 187.2ms（其中冷 `GetChain` 约 157.3ms，2699 节点），热报告约 36.9ms。`InvalidatePrices()` 会同时清空价格与产业链缓存，因此浏览行情后的状态栏渲染会再次付出同样代价。

### 离线剖析（真实 2699 节点 / 2301 配方快照，Lupa `os.clock`，仅供量级参考）

0.19.1 冷 `GetChain` 约 99ms 的构成：拓扑（节点/边/Kosaraju/全节点曝光 BFS）约 28ms、收敛循环约 12ms、全节点 items 约 4ms、替代路线约 1ms、全节点 requirements 展开约 4ms、叶子占比约 7ms；价格失效后重建（拓扑缓存命中）约 29ms。非库存页面的整窗冷 Render 约 78–85ms，库存页约 77–81ms。

### 改动

- **结构下游曝光按需**：`topology.exposure` 改为 `__index` 惰性 BFS，同一拓扑内按物品缓存，结果仍为排序后的去重列表；`cycleDependent` 只触发环节点的曝光。
- **节点明细/替代路线/叶子展开按需**：`chain.items` 与 `chain.requirements` 改为 `__index` 惰性构建并 `rawset` 缓存。收敛循环仍一次性算出 `costs/depths/selected`（`nodeCount/recipeCount/iterations/converged` 口径不变）；requirements 用显式栈迭代展开（不叠加 `__index` 调用层数，深链安全），仍受 `depths[reagent] < depths[id]` 防御，环安全、缺价不补 0、tie-break（成本→深度→配方序号）与叶子排序不变。
- **轻量库存摘要**：`ns.GetInventoryReadOnlyReport({ skipChain = true })` 只返回成本/实盘/批次等字段，完全不调用 `ns.GetChain`；`Workflow.lua` 的状态栏与今日/生产/复盘/销售页改走该路径。无参 `ns.GetInventoryReadOnlyReport()`、`ns.GetInventoryReport()` 与 `WB:Expose("inventory")` 仍返回完整报告（Expose 会丢弃外部传入的 `skipChain`）。
- **未采用的方案**：给收敛循环加“输入未变则跳过”在离线 A/B 中没有可测量收益（冷 30–31ms 对 30–33ms），为保持热路径简单已回退；也没有新增分帧/轮询/计时器。
- 等价性证据：对真实快照把 0.19.1 与 0.19.2 的全部 2699 个节点字段、requirements、叶子、替代路线、叶子占比导出后逐字段 diff，差异为 0，`iterations` 同为 9。

### 优化后离线耗时（同一脚本、同一数据）

| 路径 | 0.19.1 | 0.19.2 |
|---|---|---|
| 冷 `GetChain` | 约 99ms | 约 31ms |
| `InvalidatePrices` 后 `GetChain` | 约 29ms | 约 12ms |
| 冷整窗 Render（今日/生产/复盘/销售） | 约 78–85ms | 约 13ms |
| 冷整窗 Render（库存） | 约 77–81ms | 约 46–49ms |
| 失效后整窗 Render（非库存页） | 约 39–41ms | 约 11–12ms |
| 失效后整窗 Render（库存页） | 约 40–41ms | 约 30–39ms |
| 热 Render | 约 10ms | 约 10ms |

非库存页面已完全不建产业链；库存页仍需一次收敛与完整报告，剩余成本来自价格表、收敛循环和按原料 ID 的配方索引。这些是离线数值，真实客户端是否落到 100ms/50ms 预算内必须由 coordinator/玩家复测，离线结果不能当作实机验收。

## 0.19.1 自动同步性能与可取消去抖

Issue #47 在运行中 0.19.0 实测：全重复同步约 985ms，其中 `MapSellerInvoices` 约 965.6ms、`MapTSMSales` 约 9.6ms、TSM 跨来源去重约 2.1ms。根因是 `ResolveSellerItemID` 对每张 seller 发票都全表扫描约 2000+ 个 `WuxianCraftData.items` 并重复做解析/归一化；0.17.0 的手工按钮路径在 0.19.0 自动事件后成为登录/邮箱/AH 每次同步的阻塞点。

### seller 名称解析索引

- 首次需要按名称解析时，只扫描一次 `WuxianCraftData.items`，建立“归一化名称 → 唯一 itemID / 歧义标记”索引；同一表引用再次解析直接复用。
- 索引只存在模块运行时；按 `items` 表引用 `rawequal` 失效。不写 SavedVariables，不修改 `WuxianCraftData`，也不把索引存入第三方对象。
- 严格保持 `invoice.itemLink` → 显式 `invoice.itemID` → 唯一精确归一化名称；`itemIDSource` 仍为 `item_link` / `item_id` / `unique_name`，未收录/歧义仍为 `unresolved_item_name` / `ambiguous_item_name`。同名同 itemID 不算歧义，同名不同 itemID 仍算歧义；不做模糊或跨物品猜测。
- `MapSellerInvoices` 的角色/realm/阵营/字段校验顺序、去重键、输出字段与计数不变；其他角色发票仍按原顺序计数，不因索引提前写入任何流水。
- 优化目标是移除“发票数 × 物品数”的重复扫描。离线回归用 3000 物品和 26 张 seller 发票断言一次映射只扫描物品表一次、同一引用复用、替换表引用后重建；不用脆弱墙钟计时代替。`MapTSMSales` 与跨来源去重不是本版重构目标。

### 真实客户端可取消去抖

- `ScheduleJournalatorSync` 优先调用 `C_Timer.NewTimer(0.5, callback)`，保存其 `cbObject` 到 `ns._journalatorSyncTimer`；新事件先 `Cancel()` 旧对象，再安排新的尾随回调。
- 仅当 `NewTimer` 不存在时回退 `C_Timer.After`。本客户端 `After` 返回 nil，不能保存为取消句柄；回退只保持安全调用与原有去抖意图，不把 nil 假装成可取消对象。
- 回调触发时先清空 `ns._journalatorSyncTimer`；被取消的旧回调不执行 buyer、seller 或 TSM 同步。事件集合、0.5 秒延迟、窗口可见时才渲染和 buyer → seller → TSM 顺序不变。
- 没有新增轮询、`NewTicker`、`OnUpdate`、延时重试链、受保护调用或自动交易；`business.version=1`、`inventory.version=1`、`SavedVariables: WuxianCraftDB` 与 `WB:Expose` 不变。

## 0.19.0 自动销售同步

### 触发顺序与安全边界

- 复用 `Inventory.lua` 已有事件框和 `_journalatorSyncTimer`。`ADDON_LOADED`（WuxianCraft/Journalator）、`PLAYER_LOGIN`、`PLAYER_ENTERING_WORLD`、`MAIL_INBOX_UPDATE`、`MAIL_CLOSED`、`AUCTION_HOUSE_CLOSED` 只安排一个 0.5 秒可取消尾随去抖；新事件取消旧回调，不为 seller/TSM 新建第二个计时器。
- 回调依次执行 buyer 自动入库、Journalator seller 自动入账、TSM Auction 自动入账。销售来源优先级固定为 **Journalator → TSM**；某来源未加载、无记录、realm/角色/阵营不可验证或读取失败时安全跳过，不影响另一来源或手工账本。
- 自动同步默认开启，不新增配置或 SavedVariables 字段。每次结果只写运行时 `ns.businessAutoSync` / `ns.businessStatus`，销售页显示 `自动同步：Journalator +N · TSM +M · 重复 D · 跳过 S`；窗口可见时调用一次已有 `ScheduleRender(0.2)`，隐藏时不渲染，也不自动打开任何面板。今日经营、复盘和库存反馈在下一次渲染直接读取新流水。
- 没有新增轮询、`NewTicker`、`OnUpdate`、延时重试链、安全链 hook、受保护交易/聊天/邮件/制作调用。只读 `Journalator` 和 `TradeSkillMasterDB`，不写第三方对象或文件；`WB:Expose` 语义不变。

### TSM `csvSales` 字段与过滤

只读当前 realm 的 `TradeSkillMasterDB["r@<realm>@internalData@csvSales"]`。realm 候选依次来自现有库存只读身份、`GetRealmName` / `GetNormalizedRealmName`、《无限》公开 GameRules 推导，以及可用的 `Journalator.State.Source.realm`；空值和 `unknown` / `unknown-realm` 等身份占位值全部过滤。只接受精确键，不枚举后猜测唯一键，也不在多 realm 键中串用其他 realm。

《无限》TSM 的 realm 域不是直接使用 `GetRealmName`，而是按 `C_GameRules.IsGameRuleActive(Enum.GameRule.*Ruleset)` 映射：Hardcore 优先为 `Hardcore`；RP+PvP 为 `Roleplay PvP`；RP 为 `Roleplay`；PvP 为 `PvP`；三者均 false 为 `Normal`。只有 `C_GameRules`、`Enum.GameRule` 和三个规则枚举齐全，且三次 pcall 查询都返回布尔值时才添加该候选；缺失、异常或非布尔结果不添加，保持非《无限》客户端兼容。本插件不调用 TSM 内部模块或全局 API。字段顺序固定为：

```text
itemString,stackSize,quantity,price,otherPlayer,player,time,source
```

表头可存在也可省略；CRLF/LF/CR 均可读。空行忽略，列数不符、非法整数、非法 `itemString`、坏行逐条计数并跳过。仅接受：

- `source == "Auction"`；`Vendor`、`Trade` 和其他来源不计销售。
- `player` 与当前角色归一化名称完全相同；其他角色不跨账。
- `itemString` 以 `i:<正整数>` 开头，可有后续 `:modifier`，只取基础 itemID；`p:`、负 ID、空 ID 等跳过。
- `stackSize`、`quantity`、`price`、`time` 都是十进制正整数。`quantity` 是记录总件数，`price` 是**每件净收入**；`net=price*quantity`。聚合记录的 `stackSize` 只作为去重证据，不代替聚合后的 quantity。

稳定去重键为 `tsm:character:realm:time:itemID:quantity:price:stackSize:otherPlayer`，仍写入当前角色的 `business.imported`。缺 `otherPlayer` 用 `unknown` 占位；超过现有 128 字节操作 ID 上限则跳过，不截断成可能冲突的键。

### TSM `csvSales` 落盘时机与实时性边界

只读核实 TSM `Accounting.lua`：`private.settings.csvSales` 只在 `HandleLogout`（`Lifecycle.EVENT.LOGOUT`，即登出或 `/reload` 界面重载）由 `Transactions.SaveData()` 写回 `TradeSkillMasterDB`；会话中新成交先进入 TSM 内存流水，不会即时更新 SavedVariables 中的 `csvSales`。因此：

- Journalator seller 发票仍随现有邮件/AH 事件及 0.5 秒去抖实时自动入账。
- TSM 自动同步在登录或界面重载后读取上次登出/重载时落盘的 `csvSales` 并自动导入；会话中新成交要到下一次 `/reload` 或下次登录后才进入 CSV 被同步。
- 会话中已由 Journalator 实时入账的成交，后续出现在 TSM CSV 时由跨来源去重跳过，不重复记账。
- 本插件不新增轮询、不 hook TSM、不读取 TSM 内部内存流水，也不要求或修改第三方即时落盘；这里明确是数据源时效限制，不是自动同步遗漏。

### TSM 手续费与 AH 推导口径

TSM 没有实际 gross、consignment、deposit 或 faction，因此推导值绝不冒充 actual：

1. 令 `r=WuxianCraftData.feeRate`（缺省 `0.05`），`net=price*quantity`。
2. 在 `net/(1-r)` 附近寻找整数 `gross`，优先满足账本公式 `fee=floor(gross*r+0.5)` 且 `gross-fee=net`。
3. 若该费率/取整边界无精确解，选公式误差最小的整数 `gross`，再强制 `fee=gross-net`；净额始终等于 TSM，且 gross/fee/net 非负一致。
4. 流水标 `source="tsm"`、`feeSource="tsm_inferred"`、`feeEstimated=true`，保存 `feeRate` 与公式是否精确的证据；绝不标 `actual` 或 `journalator_consignment`。备注明确押金/上架费未计。
5. 只有 `UnitFactionGroup("player")` 能确定为 Horde/Alliance 时才入账，分别映射 `ah="horde"|"alliance"`，并标 `ahSource="character_faction"`、`ahInferred=true`。这表示**按角色阵营推断 AH**，不是拍卖行位置证据；Neutral/未知阵营以 `ah_unverifiable` 跳过，绝不依据当前查看 AH 或默认部落。

`ValidateSale` 对 TSM 独立校验去重键、时间、数量、单位净额、推导 gross/fee/net 数学与全部证据标记，再进入同一个 `Business.CommitSale`。FIFO、未知成本、不可变流水和写入失败回滚与手工/Journalator 完全相同；历史无库存批次的数量进入 `unknownQuantity`，完整利润保持 `nil`。

### 双来源去重与聚合数量

- **Journalator 先入账**：TSM 候选按 itemID、350 秒（含边界）时间窗口和净额容差，匹配当前角色账本中已有的非 TSM 销售。总额容差为 `quantity` 铜（每件最多 1 铜），容纳 TSM 每件净价取整；必须精确凑齐相同总数量。多个 Journalator 流水可通过稀疏数量组合匹配一个 TSM 聚合行，已匹配流水不会被另一个 TSM 候选重复使用。
- **TSM 先入账**：之后的 Journalator 候选可匹配已有 TSM 聚合行的一部分或全部。每个 TSM 行只提供一次数量容量；部分匹配按 TSM 单位净额比例校验，每条 Journalator 的数量与净额都必须在窗口/容差内。容量不足时剩余候选正常入账，避免同一 TSM 数量重复挡住多笔真实成交。
- 同次扫描和跨次扫描均幂等；精确键去重与跨来源匹配共同计数为 duplicates。不同角色、物品、数量、净额超容差或时间超 350 秒不匹配。匹配只跳过新候选，**不重写、不删除、不提升已有 TSM 推导流水为 actual**。
- TSM 五分钟合并语义意味着一条 TSM 行可能对应多封 Journalator 邮件；350 秒窗口覆盖 5 分钟聚合及两端时间差，但不代表官方全局交易 ID。完全相同来源键的合法重复记录仍可能被折叠，这一固有限制与 Journalator 原键相同。

## 经营数据与不可变流水

`WuxianCraftDB.business = {version=1, chars={[charKey]={sales,saleOut,imported,nextSale,identity}}}` 与既有 `inventory.version=1` 并存。销售按角色隔离；旧库存存档无需迁移。`WB:Expose("business")` 通过不初始化经营存档的临时视图返回报告，不执行写入或游戏动作（返回表不是 Lua 的强制只读代理）。0.18.0 起该只读链路改走 `ns.PeekInventoryChar` 库存快照（新增只读具名入口 `ns.GetBusinessReadOnlyReport` / `ns.GetInventoryReadOnlyReport`），空存档时也不再初始化 `inventory`；流程驾驶舱状态栏、今日/生产/复盘页只使用这两个只读报告。销售、FIFO、导入计算语义与 Journalator 解析均未改动。

## 0.18.1 渲染性能与报告范围

- 每次 `ns.Render` 创建只存活于本次刷新的本地报告上下文。`today/produce/review` 的状态栏与页面共享一次经营只读报告和一次库存只读报告；`inventory/business` 阶段状态栏直接复用页面所需的报告 getter。上下文不挂到 `ns`、不写 SavedVariables，下一次 `SetMode` 或 `Render(true)` 会重新构建，不复用旧事件数据。
- 完整库存报告只扫描配方一次并建立“解析后的原料 ID → 相关配方”索引。材料 ID 每个配方只解析一次；原料价格仍按原原始键查询，其他材料仍按原顺序累加，所以目标买价、保本价、保守净值、可做次数、跳过数和未知 `nil` 不变。带 `args.item` 的单物品报告保留原按需扫描；公开 `Inventory.ComputeTargets` 对非法/空 ID 仍走原兼容路径。
- 没有新增轮询、延时重试、受保护调用、自动动作或存档字段；`WB:Expose` 仍返回原只读报告口径。

`sales` 每笔保留：ID、操作 ID/去重键、邮件处理时间/TSM 记录时间/手工点击时间、itemID、数量、成交总额、手续费、净回款、拍卖行、来源、备注、逐 lot COGS 分配、已知 COGS、未知成本数量、完整利润（若可得）及押金未计标记。TSM 流水还保留每件净价、推导费率、公式精确性及 AH 推断标记；销售页显示 `TSM*`，与手工/Journalator 的 `导入` 区分。`saleOut` 与库存 `entries.type="sale_out"` 保存可追溯扣减。系统不提供改写/删除已记成交的按钮。

手工记成交要求显式 `operationID`，同一角色内去重；重复点击返回 `duplicate_operation`，不改任何存档。界面默认填自动 ID；成功记账后不改任何成交字段时保留它，立即连点仍去重；随后修改物品/数量/总价/单价/AH/实际费/备注任一项时，仅当当前仍是自动 ID 才续为未使用的新 ID，玩家手填 ID 不会被覆盖。总价/单价必须二选一；金额与数量为有限铜整数，实际手续费允许为 0，但不能为负或大于总额；备注最长 240 字节。

## 会计定义

- **采购**：玩家买入形成的 `manual|journalator` 库存批次，按整批总成本归档。
- **制作**：真实制作结果生成 `crafted` 产物批次；其必需材料 FIFO 消耗形成产物成本。缺材料证据时成本不完整。
- **产成品**：可销售的库存物品；与背包实盘、邮件在途、当前挂单分开。销售匹配的是台账批次，不声称所有实盘都已入账。
- **挂单**：尚未成交的供应，不计收入或实现利润。
- **成交**：来自玩家手工确认、有完整字段证据的 Journalator seller 发票，或当前角色当前 realm 的合法 TSM Auction CSV 记录；TSM 的 gross/手续费/AH 是明确标记的推导值，不是实际收据字段。
- **手续费**：手工未填实际值时 `floor(gross × WuxianCraftData.feeRate + 0.5)`，标 `estimated_rate`；实际值标 `actual`；卖家导入用 `consignment`，标 `journalator_consignment`；TSM 按上述净额反解，标 `tsm_inferred` 与 `feeEstimated=true`，绝不冒充实际手续费。
- **净回款**：`gross - fee`，铜整数。押金/上架费未计；没有把它们假设为 0 成本或 0 损失。
- **FIFO COGS**：按 `time,id` 排序扣减同 itemID 批次；部分批次按剩余成本比例四舍五入并夹紧到剩余成本。`knownCOGS` 只累加已知成本。
- **未知成本**：无批次的超卖数量、以及成本为 nil 的批次消耗数量。扣掉已有部分，其余保持未匹配；不伪造批次、不产生负库存、不把未知成本当 0。
- **已知实现利润**：`net - knownCOGS`，即已匹配成本口径的实现利润；有未知成本时仍展示，但明确标为「已知利润」。
- **完整实现利润**：仅当未知成本数量为 0，`net - knownCOGS`；否则 `profit=nil`，界面显示 `—`。
- **利润率**：完整成本且净回款大于 0 时 `profit/net×100%`，否则未知。
- **日/周/累计**：按角色销售流水的 `time` 汇总。日为客户端本地自然日；周为含今日在内的 7 个本地自然日（0.25.0 起与 `CalendarReport`/近 7 自然日一致），累计为全部已记成交。日界使用 `date()`/`time{...}`。趋势图使用真实 `7×24h` 滚动样本窗口，文案为「近7天趋势」；市场静态 7 日参考称「7日参考」。
- **SKU 复盘**：按 itemID 汇总数量、净回款、已知 COGS、完整利润、平均成交总额（`gross/quantity`）及成本覆盖率 `(quantity-unknownQuantity)/quantity`。
- **售罄**：本版不根据挂单或实盘减少宣称售罄；只有匹配后批次 `remaining=0` 才表示该**台账批次耗尽**。
- **库龄**：批次 `time` 到当前时间的 `difftime` 整天数；无有效时间显示 `—`。已知成本占用为该批 `remainingCost`，未知保持 `—`。
- **周转天数**：至少有跨 3 个自然日的销售样本时，`dailySold=该SKU销量/样本覆盖自然日数`，`turnoverDays=批次remaining/dailySold`。这是简单历史估算，不是未来销量承诺；样本不足显示 `—`。
- **长期未售**：`ageDays>=30` 的未耗尽批次标「长期未售」，常量 `staleDays=30`。这是库龄提示，不代表已过 30 天没有市场成交。

## 原子性与安全

销售提交先完整验证输入、去重和 FIFO 分配，再暂存所有将改变的值并统一提交。写入异常时恢复批次、销售、扣减、库存 entries 和计数器；非法输入与重复操作不写库。自动来源读取失败不创建经营存档；两个第三方来源只读，来源之间失败互不影响。新模块无轮询、无延时重试、无安全链 hook、无自动买卖/挂单/制作/聊天/邮件/交易；自动同步复用原去抖计时器，不新增计时器或受保护调用。

## 仍需游戏内玩家验收

1. 完整重启游戏以加载更新后的 `.toc` 与 Lua，切换今日经营/选品（制造/商人子签）/备料/生产/销售/复盘，确认旧入口、三拍卖行、翻页和真实点击链不变。
2. 先手工记一笔已知成交，检查手续费、净回款、FIFO 扣减、重复操作 ID 和重启后的持久化；再用库存不足/未知成本批次确认界面明确显示未知。
3. 对一笔已知卖家邮件点击「导入卖家成交」，核对 `value`、`consignment`、角色/域过滤及重复导入；无 `itemLink` 的纯金币邮件应仅按唯一名称解析，未收录/歧义明确跳过；成交 AH 应取 `source.faction`，与当前查看 AH 无关；未知/中立 faction 记录应跳过。
4. 目视检查 1010×546 页面、长物品名/操作 ID 截断、未知 `—`、库龄和周转展示。离线几何测试不等于玩家屏幕截图验收。0.17.1 的手工输入标签与 ASCII `-` 口径保留（口径行现位于只读复盘页）。0.18.0 另需确认：六阶段顶栏与全局状态栏不重叠/不溢出；销售表单默认隐藏，「记成交」抽屉八个标签完整、成功关闭/失败保留、打开抽屉时主表关键列不被遮挡；SKU/库龄/周转只在复盘页；今日页待生产/待记销售保持 `—`；空存档打开今日/生产/复盘不创建 `business`/`inventory` 存档。0.18.1 另需在完整数据下打开今日/生产/复盘/备料/销售并执行一次强制刷新，确认不再出现 `script ran too long`，且状态栏与页面数值一致、重复刷新后数据仍为最新；这项目前只有离线计数与等价性回归，未在真实客户端计时。
5. 0.19.0 自动同步尚需在真实客户端只读验收：完整重启后，不点击导入按钮，依次观察登录、邮箱与关闭 AH 事件；确认先 Journalator 后 TSM、状态摘要与今日/复盘更新，隐藏窗口不自动打开。用一笔可核对的 TSM Auction 记录检查《无限》GameRules 推导的 realm 精确键、当前角色过滤、每件净价×数量、推导手续费与 `TSM*` 标记；用真实五分钟聚合成交检查双向去重不重复也不漏记。Neutral/未知阵营、Vendor/Trade、其他角色与坏行应跳过。会话中新 TSM 成交在 `/reload` 或下次登录前没有写入 `csvSales`，因此不应预期当次会话即时导入；重载/登录后应读取落盘记录并与已实时入账的 Journalator 去重。以上均未在本 worker 中做真实客户端验证，需 coordinator/玩家执行，不能由离线合成数据替代。
6. 0.19.1 需由 coordinator/玩家在真实客户端复验性能与取消语义：以 Issue #47 的 93 张 seller 发票和约 2000+ 物品复测 `MapSellerInvoices` / `SyncAutomaticSales`，确认约 965.6ms / 985ms 的阻塞显著下降；在 `After` 返回 nil 的真实环境连续触发登录、邮箱与关闭 AH 事件，确认只有最后一个 `NewTimer` 回调同步且旧回调不写库；核对 seller 名称解析结果、计数和持久化不变。本 worker 未执行游戏 load/reload 或实机计时。
7. 0.19.2 需由 coordinator/玩家在真实客户端复验渲染预算：热加载后首次打开 `/zzlr 销售`、`/zzlr 今日`、`/zzlr 复盘`、`/zzlr 库存`，以及完整重启后的 `ns.ToggleWindow(true)`，确认不再出现 `script ran too long` 且冷整窗 Render 接近 100ms、热 Render 接近 50ms 的目标；浏览行情触发 `InvalidatePrices()` 后重复上述页面，确认状态栏不再重建产业链、库存页数值与 0.19.1 一致；抽查含环/多替代路线/共享原料的物品悬停卡与 `WB:Expose("chain")`、`WB:Expose("inventory")` 的字段与数值。本 worker 未执行游戏 load/reload 或实机计时。
8. 退款/冲正、跨服务器/跨阵营历史、重复合法同键邮件、归档记录加载路径尚不能用合成测试替代真实验收。

未修改已安装的游戏 AddOns 目录，未执行 sync/load/reload，也未由工具打开面板、点击按钮或发起任何买卖、交易、制作、聊天或邮件动作。
