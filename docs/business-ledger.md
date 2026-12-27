# 经营账本：Journalator 数据源与会计口径（0.18.1；数据源核实于 0.17.0）

## 阶段 0：可确证字段与边界

核实于 2026-12-27。只读检查了本机 Journalator 的 `Source/Monitor/AuctionMail.lua`、`Source/Monitor/AuctionPosting.lua`、`Source/Constants.lua`、SavedVariables 的结构，以及当前游戏中日志的**字段名、类型和数量**。仓库不包含原始角色、账号、服务器、物品链接或真实成交样本；测试全部使用合成数据。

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
- 导入仅由「导入卖家成交」按钮触发；读取 `State.Logs.Invoices` 或现有 `Archiving.GetRange(0,"Invoices")`。不注册新事件、不轮询、不修改 Journalator。

## 经营数据与不可变流水

`WuxianCraftDB.business = {version=1, chars={[charKey]={sales,saleOut,imported,nextSale,identity}}}` 与既有 `inventory.version=1` 并存。销售按角色隔离；旧库存存档无需迁移。`WB:Expose("business")` 通过不初始化经营存档的临时视图返回报告，不执行写入或游戏动作（返回表不是 Lua 的强制只读代理）。0.18.0 起该只读链路改走 `ns.PeekInventoryChar` 库存快照（新增只读具名入口 `ns.GetBusinessReadOnlyReport` / `ns.GetInventoryReadOnlyReport`），空存档时也不再初始化 `inventory`；流程驾驶舱状态栏、今日/生产/复盘页只使用这两个只读报告。销售、FIFO、导入计算语义与 Journalator 解析均未改动。

## 0.18.1 渲染性能与报告范围

- 每次 `ns.Render` 创建只存活于本次刷新的本地报告上下文。`today/produce/review` 的状态栏与页面共享一次经营只读报告和一次库存只读报告；`inventory/business` 阶段状态栏直接复用页面所需的报告 getter。上下文不挂到 `ns`、不写 SavedVariables，下一次 `SetMode` 或 `Render(true)` 会重新构建，不复用旧事件数据。
- 完整库存报告只扫描配方一次并建立“解析后的原料 ID → 相关配方”索引。材料 ID 每个配方只解析一次；原料价格仍按原原始键查询，其他材料仍按原顺序累加，所以目标买价、保本价、保守净值、可做次数、跳过数和未知 `nil` 不变。带 `args.item` 的单物品报告保留原按需扫描；公开 `Inventory.ComputeTargets` 对非法/空 ID 仍走原兼容路径。
- 没有新增轮询、延时重试、受保护调用、自动动作或存档字段；`WB:Expose` 仍返回原只读报告口径。

`sales` 每笔保留：ID、操作 ID/去重键、邮件时间或手工点击时间、itemID、数量、成交总额、手续费、净回款、拍卖行、来源、备注、逐 lot COGS 分配、已知 COGS、未知成本数量、完整利润（若可得）及押金未计标记。`saleOut` 与库存 `entries.type="sale_out"` 保存可追溯扣减。系统不提供改写/删除已记成交的按钮。

手工记成交要求显式 `operationID`，同一角色内去重；重复点击返回 `duplicate_operation`，不改任何存档。界面默认填自动 ID；成功记账后不改任何成交字段时保留它，立即连点仍去重；随后修改物品/数量/总价/单价/AH/实际费/备注任一项时，仅当当前仍是自动 ID 才续为未使用的新 ID，玩家手填 ID 不会被覆盖。总价/单价必须二选一；金额与数量为有限铜整数，实际手续费允许为 0，但不能为负或大于总额；备注最长 240 字节。

## 会计定义

- **采购**：玩家买入形成的 `manual|journalator` 库存批次，按整批总成本归档。
- **制作**：真实制作结果生成 `crafted` 产物批次；其必需材料 FIFO 消耗形成产物成本。缺材料证据时成本不完整。
- **产成品**：可销售的库存物品；与背包实盘、邮件在途、当前挂单分开。销售匹配的是台账批次，不声称所有实盘都已入账。
- **挂单**：尚未成交的供应，不计收入或实现利润。
- **成交**：本版只来自玩家手工确认或有完整字段证据的 Journalator seller 发票。
- **手续费**：手工未填实际值时 `floor(gross × WuxianCraftData.feeRate + 0.5)`，标 `estimated_rate`；实际值标 `actual`；卖家导入用 `consignment`，标 `journalator_consignment`。
- **净回款**：`gross - fee`，铜整数。押金/上架费未计；没有把它们假设为 0 成本或 0 损失。
- **FIFO COGS**：按 `time,id` 排序扣减同 itemID 批次；部分批次按剩余成本比例四舍五入并夹紧到剩余成本。`knownCOGS` 只累加已知成本。
- **未知成本**：无批次的超卖数量、以及成本为 nil 的批次消耗数量。扣掉已有部分，其余保持未匹配；不伪造批次、不产生负库存、不把未知成本当 0。
- **已知实现利润**：`net - knownCOGS`，即已匹配成本口径的实现利润；有未知成本时仍展示，但明确标为「已知利润」。
- **完整实现利润**：仅当未知成本数量为 0，`net - knownCOGS`；否则 `profit=nil`，界面显示 `—`。
- **利润率**：完整成本且净回款大于 0 时 `profit/net×100%`，否则未知。
- **日/周/累计**：按角色销售流水的 `time` 汇总。日为客户端自然日；周为最近 `7×86400` 秒；累计为全部已记成交。日界使用 `date()`/`time{...}`。
- **SKU 复盘**：按 itemID 汇总数量、净回款、已知 COGS、完整利润、平均成交总额（`gross/quantity`）及成本覆盖率 `(quantity-unknownQuantity)/quantity`。
- **售罄**：本版不根据挂单或实盘减少宣称售罄；只有匹配后批次 `remaining=0` 才表示该**台账批次耗尽**。
- **库龄**：批次 `time` 到当前时间的 `difftime` 整天数；无有效时间显示 `—`。已知成本占用为该批 `remainingCost`，未知保持 `—`。
- **周转天数**：至少有跨 3 个自然日的销售样本时，`dailySold=该SKU销量/样本覆盖自然日数`，`turnoverDays=批次remaining/dailySold`。这是简单历史估算，不是未来销量承诺；样本不足显示 `—`。
- **长期未售**：`ageDays>=30` 的未耗尽批次标「长期未售」，常量 `staleDays=30`。这是库龄提示，不代表已过 30 天没有市场成交。

## 原子性与安全

销售提交先完整验证输入、去重和 FIFO 分配，再暂存所有将改变的值并统一提交。写入异常时恢复批次、销售、扣减、库存 entries 和计数器；非法输入与重复操作不写库。新模块无轮询、无延时重试、无安全链 hook、无自动买卖/挂单/制作/聊天/邮件/交易。

## 仍需游戏内玩家验收

1. 完整重启游戏以加载新增 Lua 与 `.toc`，切换今日经营/选品（制造/商人子签）/备料/生产/销售/复盘，确认旧入口、三拍卖行、翻页和真实点击链不变。
2. 先手工记一笔已知成交，检查手续费、净回款、FIFO 扣减、重复操作 ID 和重启后的持久化；再用库存不足/未知成本批次确认界面明确显示未知。
3. 对一笔已知卖家邮件点击「导入卖家成交」，核对 `value`、`consignment`、角色/域过滤及重复导入；无 `itemLink` 的纯金币邮件应仅按唯一名称解析，未收录/歧义明确跳过；成交 AH 应取 `source.faction`，与当前查看 AH 无关；未知/中立 faction 记录应跳过。
4. 目视检查 1010×546 页面、长物品名/操作 ID 截断、未知 `—`、库龄和周转展示。离线几何测试不等于玩家屏幕截图验收。0.17.1 的手工输入标签与 ASCII `-` 口径保留（口径行现位于只读复盘页）。0.18.0 另需确认：六阶段顶栏与全局状态栏不重叠/不溢出；销售表单默认隐藏，「记成交」抽屉八个标签完整、成功关闭/失败保留、打开抽屉时主表关键列不被遮挡；SKU/库龄/周转只在复盘页；今日页待生产/待记销售保持 `—`；空存档打开今日/生产/复盘不创建 `business`/`inventory` 存档。0.18.1 另需在完整数据下打开今日/生产/复盘/备料/销售并执行一次强制刷新，确认不再出现 `script ran too long`，且状态栏与页面数值一致、重复刷新后数据仍为最新；这项目前只有离线计数与等价性回归，未在真实客户端计时。
5. 退款/冲正、跨服务器/跨阵营历史、重复合法同键邮件、归档记录加载路径尚不能用合成测试替代真实验收。

未执行游戏 AddOns 文件修改、sync/load/reload，也未由工具打开面板、点击按钮或发起任何买卖、交易、制作、聊天或邮件动作。
