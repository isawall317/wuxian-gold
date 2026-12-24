# 拍卖行真实账本 API 可行性调研（Issue #8）

> 结论：可以做，但应做成**证据驱动的账本**，不能把 `PLAYER_MONEY` 的金币差额或单个拍卖事件直接当成利润。推荐在 `WuxianCraftDB.ledger` 保存已确认且去重的买入批次、挂单、成交、过期与调整记录；证据不足的邮件/事件只进入待确认观察区，不计入已实现利润。

## 1. 证据范围与版本边界

调研日期：2026-12-25。未修改游戏插件、WuxianKit 或 `ah_copilot`。

| 来源 | 本次实际结果 | 能证明什么 |
| --- | --- | --- |
| `mcp__wuxian__status` | 工坊/WoWBridge 0.10.5，WuxianKit 0.10.6，链路 `online`/`standby`，游戏未最小化 | 在线探针可用；**运行客户端是 1.60.1.71619 (build 71619)** |
| `api_search` / `api_get` / `api_manual` | 内容包 `2026.11.24.1`，条目标记客户端 `1.60.1.71037`，扫描日 2026-11-24 | Issue 指定版本的离线 API 形状、`call` 状态与限制 |
| `ui_search` / `ui_get` | 同一 UI 内容包，客户端标记 `1.60.1.71037` | Blizzard 出售页、购买确认框和邮件发票的 frame/mixin 名称及方法签名 |
| `api_verify` | 在线客户端 `1.60.1.71619`；第2节关键函数均返回 `type=function`，拍卖/邮箱关键事件均返回 `type=event, valid=true`，另有 `seen.level=presence` 证据 | 名称在**71619** 中存在/事件名有效；不证明真实交易时一定触发，也不等于允许注册受限事件 |
| 只读 `run` | jobs `8133012822`、`8133322937`、`8133362666` 均 `ok=true`；只返回类型、布尔关系和非敏感计数 | 若干 getter 在 71619 当前上下文可调，返回值非 secret |
| `logs` | 探针后最近日志未检出 `ERROR`/`BLOCKED` | 没有发现本次探针错误；不替代真实交易验收 |

**版本声明：**离线手册覆盖 Issue 指定的 **1.60.1.71037**；本轮在线只读验证覆盖 **1.60.1.71619**。下文不会把 71619 的结果写成“71037 已实测”。若必须验收 71037，需要在该版本重新运行同一清单。

探针约束：没有打开邮箱、拍卖行或其他 Blizzard 面板；没有领取邮件；没有聊天、邮件发送、交易、邀请、购买、竞标、挂单、撤单或确认；没有注册受限事件。`GetInboxNumItems()` 本次返回两个数值（均为 2）；两封现有邮件的 `GetInboxInvoiceInfo()` 第一项 `invoiceType` 都是 `nil`，所以**没有取得真实拍卖行发票样本**。

状态缩写：

- **ok / limited / protected**：采用手册 `call` 原值；`limited` 后附 `Undocumented` 或 `HasRestrictions` 原因。
- **NotInClient**：`api_get` 返回 `not_found`，且在线 `api_verify` 返回 `type=nil`。
- **presence**：只表示名字存在；`valid=true` 只表示事件名有效。实际载荷、顺序、触发时机仍需真实操作验证。

## 2. API 与事件清单

### 2.1 买入结果、挂单、押金和自有拍卖

| API / 结构 | 手册（71037） | 在线证据（71619） | 账本意义与限制 |
| --- | --- | --- | --- |
| `C_AuctionHouse.GetCommoditySearchResultInfo(itemID,index)` | `ok`；返回 `CommoditySearchResultInfo` | 本轮未单独调用 | 买前候选行有 `itemID/quantity/unitPrice/auctionID`；只是当时行情，不能单独证明购买成功 |
| `C_AuctionHouse.GetItemSearchResultInfo(itemKey,index)` | `ok`；返回 `ItemSearchResultInfo` | 本轮未单独调用 | 非商品行有 `itemKey/quantity/bidAmount/minBid/buyoutAmount/auctionID`；须保留正确 `itemKey` 变体 |
| `C_AuctionHouse.GetAuctionInfoByID(auctionID)` | `ok`；返回可空 `AuctionInfo` | `type=function` | `AuctionInfo` 只有 `itemKey/itemLink/minBid/bidAmount/buyoutAmount/bidder`；没有数量，结果也可为空，不能独立恢复一笔买入 |
| `C_AuctionHouse.CalculateCommodityDeposit(itemID,duration,quantity)` | `ok`；返回可空 `depositCost:number` | `type=function`；只读调用返回非 secret `number` | 可在玩家挂单前计算押金；`duration` 应保存客户端原始选项，不能未实测就换算小时 |
| `C_AuctionHouse.CalculateItemDeposit(item,duration,quantity)` | `ok`；参数为 `ItemLocation`，返回可空数值 | `type=function`；本轮未构造物品位置调用 | 非商品押金计算；与出售页读回交叉验证 |
| `C_AuctionHouse.GetNumOwnedAuctions()` | `ok` | `type=function`；只读调用返回非 secret `number` | 自有拍卖数量；不代表数据一定完整 |
| `C_AuctionHouse.HasFullOwnedAuctionResults()` | `ok` | `type=function`；只读调用返回非 secret `boolean` | 完整性门槛；为 false 时不可把缺行当成已售/已过期 |
| `C_AuctionHouse.GetOwnedAuctionInfo(index)` | `ok`；返回可空 `OwnedAuctionInfo` | `type=function`，`seen=function/presence` | 字段有 `auctionID/itemKey/itemLink/status/quantity/timeLeftSeconds/timeLeft/bidAmount/buyoutAmount/bidder`；**没有押金和成交手续费** |
| `C_AuctionHouse.GetOwnedAuctions()` | `ok`；返回 table | `type=function` | 批量读取入口；仍须检查完整性和字段真实含义 |
| `OwnedAuctionInfo.status` / `AuctionStatus` | 枚举仅 `Active=0`、`Sold=1` | 名称来自手册，本轮无真实状态变化 | 可产生“疑似已售”待办；没有 `Expired` 状态，也没有售价费用全量证据 |

押金计算与上述部分函数的原始手册字段含 `SecretArguments=AllowedWhenUntainted`。这只限制**向函数传 secret 参数**，不表示整个函数必然是 protected；普通明文参数的只读调用本轮成功。实现仍应在算术/比较前检查 `issecretvalue`/`canaccessvalue`。

### 2.2 拍卖行与邮件事件

下列事件除特别注明外，手册均为 `call=ok`，在线均 `valid=true`；多数还取得 `seen={type="event",level="presence",valid=true}`。**本轮没有制造交易，所以没有一个真实载荷/顺序被验收。**

| 事件与手册载荷 | 可用来做什么 | 不能据此做什么 |
| --- | --- | --- |
| `COMMODITY_PURCHASED: itemID, quantity` | 商品买入的数量证据，和完成态 UI/候选行关联 | 没有总价；单独触发不能入账成本 |
| `ITEM_PURCHASED: itemID` | 非商品买入信号 | 没有数量、单价、auctionID |
| `AUCTION_HOUSE_PURCHASE_COMPLETED: auctionID` | 和非商品候选行/购买上下文关联 | 仍不含数量与金额 |
| `AUCTION_HOUSE_SHOW_COMMODITY_WON_NOTIFICATION: commodityName, commodityQuantity` | 补充买入通知观察 | 名称不是稳定 ID，且无金额；不单独入账 |
| `AUCTION_HOUSE_AUCTION_CREATED: auctionID` | 玩家挂单已创建的确认信号，关联挂单前 UI 快照 | 不含 itemID、数量、价格、押金；挂单前预览本身不等于已挂 |
| `OWNED_AUCTIONS_UPDATED`（无载荷） | 重新读取自有拍卖列表 | 不是成交事件，不能推收入 |
| `AUCTION_HOUSE_NEW_BID_RECEIVED: auctionID` | 标记有人出价、等待后续核验 | 出价不等于最终成交，不记收入 |
| `AUCTION_HOUSE_AUCTIONS_EXPIRED: auctionID` | 在线时关联本地挂单，标记过期 | 不含退回数量/押金；离线时可能错过，需邮件兜底 |
| `AUCTION_HOUSE_ITEM_DELIVERY_DELAY_UPDATE: purchasedItemDeliveryDelay,cancelledItemDeliveryDelay` | 记录交付延迟提示 | 不是物品或金币已经交付 |
| `AUCTION_HOUSE_SHOW/CLOSED` | 限定采集窗口，刷新公开行情和自有拍卖 | 不应从 `run/try` 主动打开面板 |
| `MAIL_SHOW`、`MAIL_CLOSED` | 玩家打开/关闭邮箱时开始/停止邮箱快照 | 不自动打开邮箱 |
| `MAIL_INBOX_UPDATE`（同帧一次） | 玩家收件箱变化后重读 header/invoice，并判断玩家领取前后状态 | 无邮件 ID、金额或类型载荷；不能单靠事件记成交 |
| `UPDATE_PENDING_MAIL`（无载荷） | 标记可能有新邮件，等待玩家查看 | 不应轮询邮箱，也不代表拍卖行邮件 |
| `PLAYER_MONEY`（无载荷） | 读取 `GetMoney()` 做前后差额对账 | 金币来源很多，差额不能分类为买入、成交或押金 |
| `COMBAT_LOG_EVENT_UNFILTERED` | 与本账本无关 | 手册 `protected`：插件注册会被 `ADDON_ACTION_FORBIDDEN`；`api_verify valid=true` **不表示可注册**，不要注册 |

手册中没有普通物品通用的 `AUCTION_SOLD` 事件（搜索只得到 `TOKEN_AUCTION_SOLD`）。因此成交闭环应是“自有拍卖状态/事件给出线索，邮件票面给出金额证据”，而不是寻找一个并不存在的通用成交事件。

### 2.3 邮箱读取与金币

| API | 手册（71037） | 在线只读证据（71619） | 账本用法与边界 |
| --- | --- | --- | --- |
| `GetInboxNumItems()` | `limited: Undocumented`；另有 usage | `type=function`；调用返回两个非 secret `number`，本次均等于 2 | 可作为遍历上限；两个返回位置的准确语义（当前页/总数）仍须真实邮箱分页核对 |
| `GetInboxHeaderInfo(index)` | `limited: Undocumented` | `type=function`；两封普通邮件均调用成功、值非 secret | 候选 header 包含金币、COD、剩余天数、附件和已读状态；手册未给返回名，必须对照真实 UI 校准索引 |
| `GetInboxMoney` | **NotInClient** | `type=nil` | **不可用**；不要按旧教程调用 |
| `GetInboxInvoiceInfo(index)` | `limited: Undocumented` | `type=function`；两封非拍卖邮件返回 7 个位置，前三项为 nil、后四项为 number | 拍卖票面候选包含类型、物品、买家、bid/buyout、押金、house cut；本轮无真实发票，字段映射和发票类型值未验证 |
| `C_Mail.HasInboxMoney(inboxIndex)` | `ok`，返回 bool | `type=function`；调用返回非 secret `boolean`，`seen=function/presence` | 只回答“是否带金币”，没有金额 |
| `C_Mail.CanCheckInbox()` | `ok`，返回 `bool,secondsUntilAllowed` | `type=function`；只读调用得到 `boolean,number` | 刷新可用性/冷却参考；不应循环轮询 |
| `GetInboxItem(index,attachIndex)` / `GetInboxItemLink` | 全局为 `limited: Undocumented`；另有 `C_TooltipInfo.GetInboxItem: ok` | 全局 `type=function`；本轮未读附件 | 过期退件候选物品/数量来源；需用真实过期邮件核对返回顺序与附件索引 |
| `GetInboxText(index)` | `limited: Undocumented` | `type=function`；本轮未调用 | 账本不需要正文；为隐私和合规不建议保存 |
| `TakeInboxMoney(index)` / `TakeInboxItem(index,attachIndex)` | `limited: Undocumented` | `type=function`；**未调用** | 都是领取动作，不是只读 getter；只由玩家通过原生 UI 执行 |
| `GetMoney()` | `ok`，返回铜币数值 | `type=function`；只读调用返回非 secret `number`，`seen=function/presence` | 只作对账快照，不作为独立收入/支出分录 |

普通邮件的 header 类型形状与常见旧版顺序相似，但这不是拍卖邮件字段验收。实现初版应保留**按位置编号的脱敏诊断快照**，让玩家对照发票 UI 一次后再固化字段映射，不能根据名称猜测金额。

### 2.4 UI 读回证据（`ui_search` / `ui_get`）

- 出售页：`AuctionHouseSellFrameMixin:GetQuantity()`、`GetTotalPrice()`、`GetDepositAmount()`；商品有 `AuctionHouseCommoditiesSellFrameMixin:GetUnitPrice()` / `GetTotalPrice()`，非商品有 `AuctionHouseItemSellFrameMixin:GetPrice()` / `GetTotalPrice()`。这些适合在玩家挂单前保存上下文，再由 `AUCTION_HOUSE_AUCTION_CREATED` 确认。
- 购买确认框：`AuctionHouseBuyDialogMixin:SetItemID(itemID,quantity,unitPricePreview,totalPricePreview)`。参数名明确是 **preview**，不能拿预览总价代替成交总价；`ah_copilot` 使用的 Guide `buy.phase=done/total` 也必须实机复核。
- 邮件 UI 有 `OpenMailInvoiceSalePrice`、`OpenMailInvoiceDeposit`、`OpenMailInvoiceHouseCut`、`OpenMailInvoiceAmountReceived` 及对应 MoneyFrame，可作为字段校准的可见参照。
- `Blizzard_AuctionHouseUI` 是 on-demand：只有游戏加载（通常是玩家打开面板）后才可依赖这些 frame。不得为了采集从 `run/try` 打开它。

## 3. 推荐的最小账本

### 3.1 数据布局与字段

继续使用现有 `WuxianCraftDB.live` / `hist` 存行情，新增独立的 `WuxianCraftDB.ledger`，不要混写价格缓存。`WuxianCraftDB` 是账号级 SavedVariables，因此 ledger 内必须按角色键隔离（优先角色 GUID；本地保存，不上传角色名）。

```text
WuxianCraftDB.ledger = {
  version = 1,
  chars = {
    [charKey] = {
      entries = {},       -- 已确认、追加式业务分录
      lots = {},          -- 买入/制造/期初批次及剩余数量、剩余成本
      listings = {},      -- 本地挂单状态与 auctionID 关联
      observations = {},  -- 证据不足、冲突、重复候选；不进利润
      mail = {},          -- 邮件指纹、首末次见到、seen/collected 状态
      coverage = {},      -- 邮箱/AH 采集覆盖区间，供日销分母使用
      daily = {},         -- 可由 entries 重建的按日聚合缓存
      lastMoney = nil,    -- 仅对账，不是分录
    }
  }
}
```

`entries[]` 的最小公共字段：

| 字段 | 含义 |
| --- | --- |
| `id`、`dedupeKey` | 本地唯一 ID；跨重载幂等键。重复同键同内容忽略，同键不同内容进入冲突观察 |
| `type` | `purchase` / `post` / `sale` / `expiry` / `mail_money` / `adjustment`；`post` 与 `mail_money` 是现金/状态记录，不重复计利润 |
| `recordedAt`、`occurredAt`、`day` | 记录时间、业务时间、本地账务日；只有邮件时间时必须标 `timeSource=mail_first_seen`，不能伪装成真实成交时刻 |
| `itemID`、`itemKey` | 商品至少 itemID；非商品保留完整 itemKey，避免变体混账 |
| `quantity`、`unitPrice` | 数量和单价（铜）；未知数量保持 nil，不填 0 冒充 |
| `gross`、`fee`、`deposit`、`depositReturned`、`mailMoney` | 均为非负铜币整数，未知为 nil；`feeSource` / `depositSource` 区分 `invoice`、`ui_readback`、`calculated`、`configured_estimate` |
| `costBasis`、`costSource` | 本次成交分摊成本及其来源：`purchase_actual` / `craft_actual` / `opening_unknown` / `market_estimate`；未知成本不得按 0 计算“实际利润” |
| `lotID`、`listingID`、`auctionID`、`mailID` | 关联批次、挂单、客户端 auctionID 与本地邮件指纹；没有则 nil |
| `evidence`、`sourceEvents` | 例如 `ui_done+event`、`invoice+header`、`manual_confirmed`；保存实际事件名列表，不保存聊天/正文 |
| `status`、`timeSource` | `confirmed` 才能进业务分录；其余只放 observations。另标金额/时间是否估算 |

`lots[]` 至少需要 `originalQuantity/remainingQuantity/totalCost/costAllocated/acquiredAt`；`listings[]` 至少需要 `itemID/itemKey/quantity/unitPrice/deposit/postedAt/soldQuantity/expiredQuantity/status/auctionID/lotAllocations`。采用 FIFO 分摊时，部分成交按批次剩余数量与累计已分摊成本计算，避免每次四舍五入漂移。

### 3.2 记录时机与玩家动作

1. **买入**：玩家自己搜索、选择、确认购买。插件在操作前保存候选 `itemID/itemKey/auctionID/quantity/price`；收到购买事件后，只有完成态 UI 总价（或后续实测证明可靠的等价读回）与物品、数量匹配才创建 purchase 和 lot。只有事件、预览价或金币差额时进入待确认。
2. **挂单**：玩家自己放入物品、定价、选择时长、点挂单及可能的确认。先读出售页 `quantity/unitPrice/totalPrice/deposit/duration`，收到 `AUCTION_HOUSE_AUCTION_CREATED(auctionID)` 才创建 listing 并预留批次库存。押金是暂付/冻结，**不是立即费用**。
3. **自有拍卖更新**：玩家打开拍卖行时，借 `OWNED_AUCTIONS_UPDATED` 和现有扫描窗口读取自有拍卖；检查 `HasFullOwnedAuctionResults()`。`Sold` 只建立待核票成交，不直接计利润。无需也不应后台轮询。
4. **成交/过期邮件**：玩家手动打开邮箱，插件在 `MAIL_SHOW` / `MAIL_INBOX_UPDATE` 读取 header 和 invoice；玩家自己查看、领取金币或退件。领取前保留票面，领取后只更新邮件状态和现金对账。无法匹配挂单、数量不明或相同邮件冲突时，保留待确认，不猜。
5. **金币**：`PLAYER_MONEY` 只记录 `before/after/delta` 并与最近一笔已确认分录对账。差额已包含在买入、押金或邮件金额中时，不再生成第二条支出/收入。
6. **补账/调整**：首次启用时的库存、历史挂单、自产或采集材料成本，只能由玩家确认或标为 unknown/estimate；调整必须有原因和时间，不改写已确认历史。

### 3.3 邮件去重的难点

当前手册没有邮件唯一 ID，也没有提供 invoice 含 auctionID 的证据。建议使用“角色 + 邮箱槽位 + 票面/金额/附件指纹 + 首末次出现”的本地 `mailID`，并在领取前后跟踪状态；不要把 `daysLeft` 等会变化的字段放进稳定指纹。

但相同物品、相同价格、相同费用的多封邮件仍可能完全相同，领取后槽位还会前移。因此：

- 能用挂单、单价、总价、押金和数量关系唯一匹配时才自动确认；
- 多封同指纹邮件只能做集合/数量差分，无法确定唯一映射时标 `needsReview`；
- 重载后不能仅按槽位再次记一笔；
- 宁可留下人工确认队列，也不能为了“全自动”重复计收入。

## 4. 每日利润、花费与实测日销

金额统一用铜币整数。建议同时展示三种口径，避免把现金流当利润：

```text
每日现金花费 = 当日确认买入总价 + 当日挂单押金支出
每日拍卖现金净流入 = 当日实际领取的拍卖邮件金币 - 每日现金花费

当日销售净收入 = Σ(成交总额 gross - 实际成交手续费 fee)
当日已实现利润 = 当日销售净收入 - FIFO 销售成本
                 - 已确认过期没收押金 + 人工调整
```

- 设计按“成功成交退押金、过期没收”建模，但本客户端实际规则必须由成交发票和过期退件校准。押金支出和退回不在利润里各算一次；只有已确认被没收的押金进入已实现损失。
- 过期退回的物品仍是库存，不能把它的全部成本记为亏损。
- `mailMoney` 与 `gross/fee/deposit` 的关系必须实测；未校准前分别保存，不用猜的公式互相替代。现金日报按领取日，利润日报按可证明的业务时间；只有邮件时间时明确标“按首次见票日”。
- 手续费或成本使用配置费率/市场价估算时，只能进入“估算利润”栏，不能混入“实测已实现利润”。销售成本未知的条目显示 `利润未知`，不是零成本暴利。
- 日销校准按 `Σ confirmed sale.quantity / 有效覆盖天数` 计算 7/30 天滚动值。只有当日邮箱和自有拍卖采集完整时，零成交才能记为 0；未上线/未开邮箱应记“无覆盖”，不是“无销量”。
- 现有 `WuxianCraftDB.live`（搜索捕获）、整服 scan 和 `hist` 继续提供当前价、在售量与趋势；ledger 提供个人真实买入成本、成交价和销量。当前价可用于采购或未实现估值，**不能回写已发生分录**。现有外部 `tv/price` 得到的 `du` 仍标估计，个人日销有充分覆盖后作为独立 `duActual` 对照，不直接冒充全服日销。

## 5. 局限、合规与存档

- `C_AuctionHouse.PlaceBid`、`PostCommodity`、`PostItem`、`CancelAuction` 的手册均为 `limited: HasRestrictions`；只能让玩家使用原生 UI。`ConfirmCommoditiesPurchase` 虽标 `ok`，仍是实际购买动作，本项目同样不自动调用。
- `TakeInboxMoney`、`TakeInboxItem` 是领取动作；`C_Mail.SetOpeningAll` 会改变批量领取状态，都不属于只读采集。不要从 `run/try` 调用，不替玩家点击任何确认。
- `call=ok` 不等于符合任务边界，`type=function` 也不等于可以自动交易；`valid=true` 不等于事件可注册。`COMBAT_LOG_EVENT_UNFILTERED` 是后者的明确反例。
- 普通插件代码有 taint。不要向安全框架写入或绕过 `ADDON_ACTION_BLOCKED/FORBIDDEN`；出现工坊确认由玩家处理。secret 值在受限上下文可能不能比较、运算或作表键，本轮“非 secret”只代表当前上下文。
- 邮箱/AH 都不是可靠的全天候后台推送：离线期间事件可能丢失，最终以玩家下次打开邮箱/AH 的可验证快照为准；不要轮询 `GetInbox*` 或 `QueryOwnedAuctions`。
- 商品部分成交的票面可能没有直接数量。只能在匹配挂单单价且 `gross/unitPrice` 为准确整数等规则成立时推导，否则玩家确认。非商品必须保留 itemKey，不能只按 itemID 合并变体。
- 只存自己的交易数字和稳定枚举；不存买家/卖家名、sender、subject、正文、聊天、账号或 itemLink 长字符串，不向外部服务发送。
- 建议原始事件观察短期保留（如 7 天）、待确认邮件指纹覆盖邮件生命周期并留余量（如 45–60 天）；开放 lot/listing 不删。长期历史用按日/按物品聚合，确认分录设容量/保留期并允许导出，避免 SavedVariables 无限增长。所有清理先保留下次对账所需的去重摘要。
- SavedVariables 通常在正常 logout/reload 时持久化，崩溃可能丢最近记录；重载、重启、双角色和大数据量都要测试。

## 6. 与 `ah_copilot` / `WuxianAHCopilot` 的关系

只读参考了 `E:/Gits/wow/wuxian-ah-copilot` 和游戏内同名插件，没有修改。

**建议：账本语义和证据门槛复用，数据层在 WuxianCraft 自建；不要同时维护两个都可写的权威账本。**

可复用：

- `ah_copilot/ledger.py` 的 confirmed-only、FIFO lot、listing 预留、部分成交、过期仅计押金损失、调整审计和 `source_event_key` 幂等思想。
- `runtime.py` 的保守门槛：`COMMODITY_PURCHASED` 单独无总价不能入账；买入需事件 + 完成态 UI，挂单需创建事件 + 出售页匹配；证据不足只记 observation。
- `WuxianAHCopilot.lua` 已有只读公开挂单读取和购买/挂单/过期事件转发，可复用字段适配经验。

不能直接当成已完成方案：

- 其权威存储是本机 Python/SQLite，Lua 不能直接使用；`WuxianCraftDB` 没有它的本地账本表结构。
- 游戏半边目前没有邮箱发票、邮件金币或 `PLAYER_MONEY` 采集；其 README 明确销售需手动确认，仓库也自报 Windows/客户端实机链路未验证。本轮没有验收其完整功能。
- 邮件去重、商品部分成交数量、过期退件与实际费率仍需本调研列出的实测，不是复用代码即可解决。

接口建议：WuxianCraft 为游戏事实源，后续通过只读 expose 提供 `ledger.summary` / `ledger.export`（铜币整数、UTC 时间、entryID/dedupeKey、evidence、lot/listing/auction 关联）；`ah_copilot` 如需展示，可按 `wuxiancraft:<charKey>:<entryID>` 幂等导入 SQLite 作为分析副本。校正只能在一个权威端进行，再同步，避免双写。Guide 的 `buy/sell` 状态形状应继续按 `docs/ACCEPTANCE.md` 实测后才接入。

## 7. `C_Item.GetItemCount` 与采购清单

手册与在线结果：

```lua
C_Item.GetItemCount(
  itemInfo, includeBank = false, includeUses = false,
  includeReagentBank = false, includeAccountBank = false
) -> count:number
```

- 手册 `call=ok`，在线 `type=function` 且有 `seen=function/presence`。本轮分别用 `(2589,false,false,false)`、`(true,false,false)`、`(true,false,true)` 做只读调用，均返回非 secret `number`。第五参数 `includeAccountBank` 只做了手册核对，未实测。
- 对普通制造材料，采购清单建议一次调用 `C_Item.GetItemCount(itemID,true,false,true)` 获取背包 + 银行 + 材料银行的当前客户端计数，**不要分别调用后再相加**，否则背包/银行会重复。
- `includeUses=false`：该开关名称表示按物品使用次数计入的可能性，材料要的是件数；需用有充能/次数的物品实测其准确行为。
- `itemInfo` 可用物品信息定位。商品材料用 itemID 最简单；有装备等级、后缀、战斗宠物或品质变体时，先验证 itemID 是否会把不同变体合并，必要时用链接并另存 itemKey。
- 它不包含账本中的挂单/邮件语义；在拍卖行、邮箱、其他角色或公会银行里的材料不能默认算作可用。第五参数是否以及何时纳入账号银行，应由玩家选择并实测。
- 银行/材料银行数据的新鲜度和打开银行前后的差异必须测试。可监听 `BAG_UPDATE_DELAYED`（手册 `ok`，在线 `valid=true`）和 `BANKFRAME_OPENED/CLOSED` 刷新采购缓存；`REAGENTBANK_UPDATE`、`PLAYERREAGENTBANKSLOTS_CHANGED` 在本轮在线验证均 `valid=false`，不要注册。
- 采购数应为 `max(0, 计划配方总需求 - 可用自由库存)`；若其他制造计划已预留背包材料，先扣预留再算自由库存。制造完成后等背包更新事件重读，不能用本地减法长期代替客户端计数。

手册该函数没有详细说明各位置缓存和充能语义，因此上述覆盖范围除签名外都保留实测门槛。

## 8. 待玩家 / 后续游戏内实测清单

均使用低价值物品，玩家亲手操作；采集端只记录脱敏事件顺序和数值，不代点确认。

### P0：打通最小账本前必须做

- [ ] **版本**：若交付目标仍是 71037，在 71037 重跑名称验证与只读探针；当前在线证据只覆盖 71619。
- [ ] **商品买入**：记录 `COMMODITY_PURCHASED`、`AUCTION_HOUSE_PURCHASE_COMPLETED`、won notification、`PLAYER_MONEY`、背包事件的顺序/载荷；对照完成态总价、实际金币差额与物品数量。验证重放/重复事件不重复入账。
- [ ] **非商品买入**：核对 `ITEM_PURCHASED` + `PURCHASE_COMPLETED` 的 itemKey、数量、总价来源；分别测一口价和竞标，不假设商品逻辑可复用。
- [ ] **挂单**：商品/非商品各测一笔，比较 `Calculate*Deposit`、出售页 `GetDepositAmount` 和金币差额；记录 `AUCTION_HOUSE_AUCTION_CREATED`、`OWNED_AUCTIONS_UPDATED` 顺序及 `OwnedAuctionInfo` 的 `quantity/buyoutAmount/bidAmount/status` 真值。记录 duration 原始值与小时选项映射。
- [ ] **真实成交发票**：玩家打开邮箱查看并亲手领取，固化 `GetInboxHeaderInfo` / `GetInboxInvoiceInfo` 的返回索引、`invoiceType` 原始枚举、gross/fee/deposit/mailMoney 关系及领取前后 `MAIL_INBOX_UPDATE` / `PLAYER_MONEY` 顺序。
- [ ] **商品部分成交**：至少两笔部分成交再全部成交，确认票面是否有数量；验证按挂单单价推导数量是否始终准确，以及 sold 状态是否早于邮件。
- [ ] **自然过期**：完整过期与部分成交后剩余过期各一例；核对 `AUCTION_HOUSE_AUCTIONS_EXPIRED`、退件附件 itemID/数量、实际没收押金和重新挂单，不能把退件成本记没。
- [ ] **离线兜底**：拍卖行关闭/角色离线时发生成交或过期，下次登录只开邮箱能否完整补账；确认错过哪些事件、邮件首次见票时间如何标记。

### P1：去重、库存和集成

- [ ] 多封同物品、同价、同押金邮件同时存在并逐封领取，验证槽位前移、指纹碰撞和重载后的幂等；无法唯一匹配时必须进入人工队列。
- [ ] 邮箱分页/超过一页时确认 `GetInboxNumItems()` 两个返回值含义；验证系统邮件、普通邮件、COD、拍卖成交、过期、退信等 header 形状，不依赖本地语言主题分类。
- [ ] `C_Item.GetItemCount`：分别把已知数量放入背包、银行、材料银行、账号银行，测试开关组合、银行未打开/打开后的新鲜度、充能物品的 `includeUses`、变体 itemID 和制造后的更新事件。
- [ ] Guide `buy.phase=done/total`、`sell.phase=done/deposit/duration` 的真实形状与 `ah_copilot` 预期是否一致；不一致就保持 observation，不能放宽为猜测入账。
- [ ] 正常 logout/reload、重启、双角色、崩溃恢复与存档体积；验证 WuxianCraft 与 ah_copilot 导入不会双写或重复计数。
- [ ] 用至少 7 天有覆盖记录的数据校准个人日销，区分“零销量”和“没采集”；比较 `duActual` 与现有外部估计，不混成全服真实成交。

## 最终建议

先做**买入 + 挂单 + 邮件票面观察 + 人工确认成交**的小闭环，再逐步放宽自动确认规则；不要从“监听金币变化自动算利润”开始。最小可用标准是：同一事件不重复入账、未知成本不虚构利润、过期不丢库存成本、未打开邮箱的日子不伪造零销量，并且玩家始终亲手完成所有交易和领取动作。
