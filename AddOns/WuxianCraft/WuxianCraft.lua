-- 无限千金（WuxianCraft）0.25.0：统一价格可信度 + 备料独立信号 + 今日机会/进度/待处理与选品库存历史
-- 0.25.0：统一价格新鲜度/异常价口径（自己的搜索/扫描≤24h，咕咕快照按 Data observedCst；旧价/异常价仅参考不生成机会）；备料目标按产物新鲜价与原料7日参考封顶1.5×并拆分可降本/可补货/可倒卖；今日页三块（机会/进度/待处理）；选品补库存可做、最近FIFO成本与最近销售；无新增轮询/自动动作。
-- 0.22.2：生产悬停卡原料成本条为数值栏留宽（label 150 / value 118），金额与占比不再截断；其他卡片保持默认 52/88。
-- 0.22.1：修复生产投料把 operationID=0（含 <=0、空串与 "0"）当成有效操作键；一律视为缺失并回退同秒匹配。
-- 0.22.0：生产页复用现有卡片池展示批次成本、投料构成与差异，不新增写库或自动动作。
-- 0.21.1：仅修正备料筛选 chips、可做排序列头及抽屉 hint 的实机字体截断；其他布局、账本、FIFO、定价与报告口径保持不变。
-- 0.19.3：库存首屏不再建链，悬停按需补齐单行；EvalAll 不再同步计算逐配方产业链。
-- 0.19.1：seller 名称解析按物品表引用建立一次只读索引；同步去抖优先使用可取消的 C_Timer.NewTimer。
-- 0.19.0：现有登录/邮箱/AH 事件去抖链自动同步 Journalator seller 与 TSM Auction；先 Journalator 后 TSM，双来源去重，只读第三方数据。
-- 数据：WuxianCraft_Data.lua（配方结构 + 共享物品元数据 + markets[ah] 三市场咕咕快照，由 skills/wuxian-craft/build_craft.py 生成）
-- 实时价（游戏内运行时取，优先级从高到低；全部按拍卖行分桶，只取当前拍卖行）：
--   1) 你在该拍卖行搜索或浏览物品时，插件只读 C_AuctionHouse 结果并记录（最新，每次都更新）
--   2) 无限副本手册 的整服扫描快照（DF_NS.ProfAuctionScanner，打开拍卖行自动触发扫描）；快照必须带
--      本插件打的 observedAt→拍卖行 标签，标签不匹配当前拍卖行的快照一律丢弃并记录原因
--   3) 该拍卖行对应咕咕市场快照（markets[ah]；缺市场/缺字段就显示缺价，绝不借用另两家）
--   Auctionator 本地价格库按阵营混合中立，不作为任何拍卖行的价格来源。
-- 自动同步：打开拍卖行后等待 AUTO_OPEN_DELAY 秒，若本拍卖行快照超过 AUTO_SYNC_AGE 秒就自动开一次整服扫描；拍卖行开着期间每 AUTO_TICK 秒
--           检查一次（受无限副本手册 15 分钟冷却限制）。每次新快照对关注物品（配方产物+材料）记一条历史
--           {时间, 最低价, 在售量}，保留最新 + 前 10 次共 HIST_MAX 条，用来算趋势（价/量 较上次、较前 10 次均值）。
-- 活跃度（0.4.0）：物品表里的 tr=咕咕流动性排名(0-100)、tv=咕咕24h成交额(铜，fetch_turnover.py 抓的 turnover 接口)。
--           日成交量估 = tv / 咕咕价；库存天 = 在售量 / 日成交量估；pot = 单件利润 × 日成交量估（乐观上限，保留兼容）。
-- 保守日利（0.9.6）：95% 让价并扣 5% 手续费后的利润 × min(咕咕日成交×10%, 在售×25%) × min(1, 活跃排名/90)。
--           库存天<0.2 / 无成交数据 / 无挂单 / 让价后不盈利均不给保守日利；试单最多 3 件（详见 SKILL.md）。
--           「只看可试」= 有保守日利且建议试单 1-3 件；不虚构次低价或上架费，缺数据时降级为固定让价。
-- 0.5.0：加烹饪(185，已学)；「只看我会做的」= IsPlayerSpell(配方 spell) 为真（r.sp 来自无限图鉴 recipes.json 的 spell）。
-- 用无限工坊开发：AGENTS.md 写了怎么热加载、看报错、截图。
local addonName, ns = ...
WoWBridgeNS = WoWBridgeNS or {}                -- 让无限工坊热加载时把这个插件自己的命名空间交给文件
WoWBridgeNS[addonName] = ns
local WB = WoWBridge and WoWBridge.Bind and WoWBridge.Bind(addonName) or {
	Emit = function() return false, "unavailable" end,
	Listening = function() return false end,
	Expose = function() end,
	Request = function(_, _, _, callback) C_Timer.After(0, function() callback(nil, "unavailable") end) end,
}
ns.WB = WB

local function Print(...)
	print("|cffffd100无限千金|r", ...)
end
ns.Print = Print

-- ============================ 小工具 ============================
local QUALITY_RGB = {
	[0] = { 0.62, 0.62, 0.62 },
	[1] = { 1.00, 1.00, 1.00 },
	[2] = { 0.12, 1.00, 0.00 },
	[3] = { 0.00, 0.44, 0.87 },
	[4] = { 0.64, 0.21, 0.93 },
	[5] = { 1.00, 0.50, 0.00 },
}

local function QualityColor(q)
	local c = ITEM_QUALITY_COLORS and ITEM_QUALITY_COLORS[q]
	if c and c.r then return c.r, c.g, c.b end
	local p = QUALITY_RGB[q] or QUALITY_RGB[1]
	return p[1], p[2], p[3]
end

local function MoneyStr(c)
	c = math.floor((tonumber(c) or 0) + 0.5)
	if c < 0 then
		return "-" .. MoneyStr(-c)
	end
	local g = math.floor(c / 10000)
	local s = math.floor((c % 10000) / 100)
	local co = c % 100
	if g > 0 then
		if s > 0 then return ("%d金%d银"):format(g, s) end
		return ("%d金"):format(g)
	elseif s > 0 then
		if co > 0 then return ("%d银%d铜"):format(s, co) end
		return ("%d银"):format(s)
	end
	return ("%d铜"):format(co)
end
ns.MoneyStr = MoneyStr
local VendorMoney

local function PctStr(v)
	v = tonumber(v) or 0
	if v > 0 then return ("+%.1f%%"):format(v) end
	return ("%.1f%%"):format(v)
end

local function ShortPct(v)
	if not v then return "—" end
	local av = math.abs(v)
	if av >= 1e8 then return ("%+.1f亿%%"):format(v / 1e8) end
	if av >= 1e4 then return ("%+.1f万%%"):format(v / 1e4) end
	if av >= 10 then
		return ("%+d%%"):format(math.floor(v + (v >= 0 and 0.5 or -0.5)))
	end
	return ("%+.1f%%"):format(v)
end

-- 件数（每日成交量估）紧凑显示
local function ShortQty(n)
	n = tonumber(n) or 0
	if n >= 1e8 then return ("%.1f亿"):format(n / 1e8) end
	if n >= 10000 then return ("%.1f万"):format(n / 10000) end
	if n >= 100 then return ("%d"):format(math.floor(n + 0.5)) end
	if n >= 10 then return ("%.0f"):format(n) end
	return ("%.1f"):format(n)
end

-- 铜钱紧凑显示（日利潜等大数）
local function ShortMoney(c)
	c = tonumber(c) or 0
	local sign = c < 0 and "-" or ""
	local g = math.abs(c) / 10000
	if g >= 1e8 then return ("%s%.1f亿金"):format(sign, g / 1e8) end
	if g >= 10000 then return ("%s%.1f万金"):format(sign, g / 10000) end
	if g >= 100 then return ("%s%d金"):format(sign, math.floor(g + 0.5)) end
	if g >= 1 then return ("%s%.1f金"):format(sign, g) end
	return MoneyStr(c)
end

-- 单元格用紧凑金额：默认优先完整 MoneyStr，仅当列宽不足时缩短大数/角分，关键数值绝不用「…」截断。
local function TightMoney(value, bare)
	if value == nil then return "—" end
	local c = tonumber(value) or 0
	local sign = c < 0 and "-" or ""
	local av = math.abs(c)
	local gold = av / 10000
	if gold >= 1e8 then return ("%s%.1f%s"):format(sign, gold / 1e8, bare and "亿" or "亿金") end
	if gold >= 1e4 then return ("%s%.1f%s"):format(sign, gold / 1e4, bare and "万" or "万金") end
	if gold >= 100 then return ("%s%d%s"):format(sign, math.floor(gold + 0.5), bare and "" or "金") end
	if gold >= 1 then return ("%s%.1f%s"):format(sign, gold, bare and "" or "金") end
	if av >= 100 then return ("%s%.1f%s"):format(sign, av / 100, bare and "" or "银") end
	return ("%s%d%s"):format(sign, math.floor(av + 0.5), bare and "" or "铜")
end

local function TightQty(n)
	n = tonumber(n) or 0
	local sign = n < 0 and "-" or ""
	local av = math.abs(n)
	if av >= 1e8 then return ("%s%.1f亿"):format(sign, av / 1e8) end
	if av >= 1e4 then return ("%s%.1f万"):format(sign, av / 1e4) end
	return tostring(n)
end

local function TightPct(v)
	if v == nil then return "—" end
	local n = tonumber(v) or 0
	local sign = n < 0 and "-" or ""
	local av = math.abs(n)
	if av >= 1e8 then return ("%s%.1f亿%%"):format(sign, av / 1e8) end
	if av >= 1e4 then return ("%s%.0f万%%"):format(sign, av / 1e4) end
	if av >= 100 then return ("%s%d%%"):format(sign, math.floor(av + 0.5)) end
	if av >= 10 then return ("%s%.0f%%"):format(sign, av) end
	return ("%s%.1f%%"):format(sign, av)
end

local function FitCellText(fs, width, full, compact, ultra)
	full = tostring(full or "")
	fs:SetText(full)
	local function over()
		return (fs.GetStringWidth and fs:GetStringWidth(fs) or 0) > width
	end
	if over() and compact then fs:SetText(tostring(compact)) end
	if over() and ultra then fs:SetText(tostring(ultra)) end
end

-- 保守日利列只有 72px：金额压缩到固定短格式，尾部才放得下试单次数。
local function ConservativeCellText(c, trial)
	local g = tonumber(c)
	local money
	if not g then money = "—"
	else
		g = g / 10000
		if g >= 1e8 then money = ("%d亿金"):format(math.floor(g / 1e8 + 0.5))
		elseif g >= 1e4 then money = ("%d万金"):format(math.floor(g / 1e4 + 0.5))
		elseif g >= 100 then money = ("%d金"):format(math.floor(g + 0.5))
		elseif g >= 1 then money = ("%.1f金"):format(g)
		elseif g >= 0.01 then money = ("%.2f金"):format(g)
		else money = "<.01金" end
	end
	if (tonumber(trial) or 0) > 0 then money = money .. "试" .. tostring(trial) end
	return money
end
ns.ConservativeCellText = ConservativeCellText

-- 库存天数
local function DaysStr(d)
	if not d then return "—" end
	if d >= 10 then return ("%.0f"):format(d) end
	if d >= 1 then return ("%.1f"):format(d) end
	return ("%.2f"):format(d)
end

local function AgeStr(t)
	if not t then return "时间未知" end
	local s = math.max(0, time() - t)
	if s < 45 then return "刚刚" end
	if s < 3600 then return ("%d 分钟前"):format(math.floor(s / 60)) end
	if s < 86400 then return ("%d 小时前"):format(math.floor(s / 3600)) end
	return ("%d 天前"):format(math.floor(s / 86400))
end

local function AgeShort(s)
	if s < 45 then return "刚刚" end
	if s < 3600 then return ("%d分"):format(math.floor(s / 60)) end
	if s < 86400 then return ("%d时"):format(math.floor(s / 3600)) end
	return ("%d天"):format(math.floor(s / 86400))
end

-- ============================ 0.25.0 统一价格可信度 ============================
-- 新鲜：自己搜索/扫描 <=24h，或咕咕静态快照按 Data 的 observedCst <=24h。
-- 旧价/异常价仍可展示作参考，但 usable=false，不生成任何机会/目标/可降本信号。
local PRICE_FRESH_MAX = 24 * 3600
local PRICE_OUTLIER_FACTOR = 3
local function PriceNum(value)
	if type(value) == "boolean" then return nil end
	local ok, number = pcall(tonumber, value)
	if not ok or type(number) ~= "number" or number ~= number
		or number == math.huge or number == -math.huge then return nil end
	return number
end

local function PriceAgeText(seconds)
	seconds = PriceNum(seconds)
	if seconds == nil then return "时间未知" end
	seconds = math.max(0, seconds)
	if seconds < 45 then return "刚刚" end
	if seconds < 3600 then return ("%d 分钟前"):format(math.floor(seconds / 60)) end
	if seconds < 86400 then return ("%d 小时前"):format(math.floor(seconds / 3600)) end
	return ("%d 天前"):format(math.floor(seconds / 86400))
end

local function PriceAgeShort(seconds)
	seconds = PriceNum(seconds)
	if seconds == nil then return "时间未知" end
	seconds = math.max(0, seconds)
	if seconds < 45 then return "刚刚" end
	if seconds < 3600 then return ("%d分"):format(math.floor(seconds / 60)) end
	if seconds < 86400 then return ("%d时"):format(math.floor(seconds / 3600)) end
	return ("%d天"):format(math.floor(seconds / 86400))
end

local function ParseMarketTime(text)
	if type(text) ~= "string" then return nil end
	local y, mo, d, h, mi, sec = text:match("^(%d%d%d%d)%-(%d%d)%-(%d%d)[ T](%d%d):(%d%d):?(%d*)")
	if not y then return nil end
	if type(time) ~= "function" then return nil end
	local ok, epoch = pcall(time, { year = tonumber(y), month = tonumber(mo), day = tonumber(d),
		hour = tonumber(h), min = tonumber(mi), sec = tonumber(sec) or 0 })
	epoch = ok and PriceNum(epoch) or nil
	return epoch and epoch > 0 and epoch or nil
end

local function PriceQuality(rec, now)
	now = PriceNum(now) or (type(time) == "function" and time() or 0)
	rec = type(rec) == "table" and rec or nil
	local out = { state = "missing", usable = false, fresh = false, stale = false, outlier = false,
		missing = true, price = nil, source = nil, sourceName = "缺价", sourceLabel = "缺价",
		shortLabel = "缺价", age = nil, ageText = "时间未知", shortAge = "时间未知" }
	local price = rec and PriceNum(rec.p) or nil
	if not price or price <= 0 then return out end
	out.price, out.missing = price, false
	out.source = rec.src or "none"
	local ref = PriceNum(rec.ref)
	if ref and ref > 0 then out.ref = ref end
	local observedAt = PriceNum(rec.t) or PriceNum(rec.observedAt)
	if not observedAt and rec.observedCst then observedAt = ParseMarketTime(rec.observedCst) end
	out.observedAt = observedAt
	out.age = observedAt and math.max(0, now - observedAt) or nil
	out.ageText = PriceAgeText(out.age)
	out.shortAge = PriceAgeShort(out.age)
	out.fresh = out.age ~= nil and out.age <= PRICE_FRESH_MAX
	out.stale = not out.fresh
	if out.ref then
		out.outlier = price > out.ref * PRICE_OUTLIER_FACTOR or price < out.ref / PRICE_OUTLIER_FACTOR
	end
	out.state = out.outlier and "outlier" or (out.fresh and "fresh" or "stale")
	out.usable = out.state == "fresh"
	local source = out.source
	out.sourceName = source == "ah" and "搜索" or source == "scan" and "扫描"
		or source == "scan0" and "无挂单" or source == "gg" and "快照" or "未知来源"
	if out.state == "outlier" then
		out.sourceLabel = "异常价 · " .. out.sourceName .. " · " .. out.ageText
		out.shortLabel = "异常价"
	elseif out.state == "stale" then
		out.sourceLabel = "旧价 · " .. out.sourceName .. " · " .. out.ageText
		out.shortLabel = "旧价·" .. out.sourceName .. "·" .. out.ageText
	else
		out.sourceLabel = out.sourceName .. " · " .. out.ageText
		out.shortLabel = out.sourceName .. "·" .. out.shortAge
	end
	return out
end

local function PriceSourceLabel(recOrSource, observedAt, now)
	if type(recOrSource) == "table" then return PriceQuality(recOrSource, now).sourceLabel end
	local src = type(recOrSource) == "string" and recOrSource or "none"
	if src == "none" then return "缺价" end
	return PriceQuality({ p = 1, src = src, t = PriceNum(observedAt) }, now).sourceLabel
end
local function UsablePrice(pm, id, now)
	local rec = type(pm) == "table" and pm[id] or nil
	local quality = rec and (rec.quality or PriceQuality(rec, now)) or PriceQuality(nil, now)
	if quality.usable and quality.price then return quality.price, rec, quality end
	return nil, rec, quality
end
ns.UsablePrice = UsablePrice
ns.PriceQuality = PriceQuality
ns.PriceAgeText = PriceAgeText
ns.PriceAgeShort = PriceAgeShort
ns.ParseMarketTime = ParseMarketTime
ns.PriceSourceLabel = PriceSourceLabel
ns.priceFreshMax = PRICE_FRESH_MAX
ns.priceOutlierFactor = PRICE_OUTLIER_FACTOR

local function TimeHM(t)
	if not t then return "?" end
	local ok, v = pcall(date, "%H:%M", t)
	return ok and v or "?"
end

local function ColorHex(c)
	return ("|cff%02x%02x%02x"):format(math.floor(c[1] * 255 + 0.5), math.floor(c[2] * 255 + 0.5), math.floor(c[3] * 255 + 0.5))
end

local GREEN = { 0.30, 0.95, 0.45 }
local RED = { 0.95, 0.40, 0.40 }
local GREY = { 0.70, 0.70, 0.70 }
local GOLD = { 1.00, 0.82, 0.25 }
local ORANGE = { 1.00, 0.60, 0.25 }
local SOFT = { 0.78, 0.95, 0.55 }

-- ============================ 数据 ============================
-- WuxianCraftData:
--   items[id] = {name, q, ilvl}（共享元数据）；markets[ah].items[id] = {p, qty, ch, ref, mv, tr=活跃排名, tv=24h成交额(铜，可缺)}
--   rows[i]   = {item, name, recipe, q, sk, prof, sp=配方法术ID, y, g, out, spec, reags={{id,n},...}, prods={{id,n},...}}
local cache = ns.cache or {}
ns.cache = cache
ns.tracked = ns.tracked or {}
-- 库存新增关注物品只保留运行时追踪 ID；不改 inventory 存档结构，也不借商人目录缓存承载。
cache.inventoryTracked = cache.inventoryTracked or {}
-- 价格表与配方评估只保留一份，直到搜索/扫描/复制行情数据变化才重算。
cache.priceMap = nil
cache.priceMapAH = nil
cache.evalMap = nil
cache.eval = nil
cache.vendorEvalMap = nil
cache.vendorEvalKey = nil
cache.vendorEvalAH = nil
cache.vendorEval = nil
cache.chain = nil
cache.chainMap = nil
cache.chainAH = nil
cache.chainData = nil
cache.chainTopology = nil
cache.chainTopologyData = nil
ns.vendorRevision = (ns.vendorRevision or 0) + 1
local RefreshVendorCatalog

local PROF_ORDER = { 171, 165, 197, 164, 202, 333, 185, 129, 40, 186, 182, 393, 356, 3012 }  -- 全部专业（制造在前，采集/次要/理解在后）
local OWN_MAX_AGE = 24 * 3600       -- 自己搜索捕获超过 24 小时就不再用
local HIST_MAX = 11                 -- 最新 1 次 + 前面 10 次
local AUTO_SYNC_AGE = 300           -- 打开拍卖行时，快照比这更旧就自动扫一次（实际受无限副本手册冷却限制）
local AUTO_OPEN_DELAY = 3          -- 打开拍卖行后等界面稳定再自动同步，避免与开框同帧叠重活
local SCAN_DATA_DELAY = 0.75       -- 扫描器的多次变化通知合并成一次价格重算/记历史
local AUTO_TICK = 60                -- 拍卖行开着时每 60 秒检查一次
local ACTIVE_RANK = 90              -- 「只看活跃」：咕咕流动性排名 ≥ 90
local CONSERVATIVE_UNDERCUT = 0.95  -- 让价 5%：不假设永远卖在最低挂单价
local CONSERVATIVE_DEMAND_SHARE = 0.10 -- 自己最多承接外部日成交的 10%，不是包下全市场
local CONSERVATIVE_STOCK_SHARE = 0.25 -- 日销量最多为当前在售的 25%，避免库存天很小时仍报全天销量
local MIN_TRUST_STOCK_DAYS = 0.2    -- 咕咕日成交与在售快照明显冲突时，不给保守日利
local TRIAL_MAX = 3                 -- 小批量验证：最多 3 件，不把保守日利当成满仓建议
local CONSERVATIVE = {
	undercut = CONSERVATIVE_UNDERCUT,
	demandShare = CONSERVATIVE_DEMAND_SHARE,
	stockShare = CONSERVATIVE_STOCK_SHARE,
	minStockDays = MIN_TRUST_STOCK_DAYS,
	trialMax = TRIAL_MAX,
}
ns.conservativeConfig = CONSERVATIVE

-- ============================ 三拍卖行上下文 ============================
-- 部落 / 联盟 / 中立是三个独立价格市场。位置表和 map ID 只使用公开只读 getter；
-- 未知位置回退玩家阵营并明确标记 source="fallback"，绝不默认成部落。
local AH_ORDER = { "horde", "alliance", "neutral" }
local AH_VALID = { horde = true, alliance = true, neutral = true }
local AH_LABEL = { horde = "部落", alliance = "联盟", neutral = "中立" }
local AH_MARKET_KEY = {
	horde = "forever.pvp.horde.cn",
	alliance = "forever.pvp.alliance.cn",
	neutral = "forever.pvp.neutral.cn",
}
local AH_BY_MARKET_KEY = { [AH_MARKET_KEY.horde] = "horde", [AH_MARKET_KEY.alliance] = "alliance",
	[AH_MARKET_KEY.neutral] = "neutral" }
local AH_ZONES = {
	horde = { ["奥格瑞玛"] = true, ["雷霆崖"] = true, ["幽暗城"] = true, ["银月城"] = true,
		["Orgrimmar"] = true, ["Thunder Bluff"] = true, ["Undercity"] = true, ["Silvermoon City"] = true },
	alliance = { ["暴风城"] = true, ["铁炉堡"] = true, ["达纳苏斯"] = true, ["埃索达"] = true, ["埃克索达"] = true,
		["Stormwind"] = true, ["Stormwind City"] = true, ["Ironforge"] = true, ["Darnassus"] = true,
		["The Exodar"] = true, ["Exodar"] = true },
	neutral = { ["藏宝海湾"] = true, ["加基森"] = true, ["永望镇"] = true, ["Booty Bay"] = true,
		["Gadgetzan"] = true, ["Everlook"] = true },
}
-- 仅精确主城 map ID 兜底；中立拍卖行所在大陆区域没有专用城市 map，不能把整张区域图当成中立。
local AH_MAP_IDS = {
	[1454] = "horde", [1456] = "horde", [1458] = "horde", [1954] = "horde",
	[1453] = "alliance", [1455] = "alliance", [1457] = "alliance", [1947] = "alliance",
}

local function NormalizeAH(ah)
	return type(ah) == "string" and AH_VALID[ah] and ah or nil
end

local function SafeText(fn)
	if type(fn) ~= "function" then return nil end
	local ok, value = pcall(fn)
	if not ok or type(value) ~= "string" then return nil end
	value = value:match("^%s*(.-)%s*$")
	return value ~= "" and value or nil
end

function ns.DetectAuctionHouse()
	local getters = { GetZoneText, GetRealZoneText, GetSubZoneText, GetMinimapZoneText }
	local mapID
	local map = rawget(_G, "C_Map")
	if type(map) == "table" and type(map.GetBestMapForUnit) == "function" then
		local ok, value = pcall(map.GetBestMapForUnit, "player")
		if ok and type(value) == "number" then mapID = value end
	end
	for _, getter in ipairs(getters) do
		local text = SafeText(getter)
		if text then
			for _, ah in ipairs(AH_ORDER) do
				if AH_ZONES[ah][text] then
					return { ah = ah, source = "zone", detail = text, mapID = mapID, fallback = false }
				end
			end
		end
	end
	if mapID and AH_MAP_IDS[mapID] then
		return { ah = AH_MAP_IDS[mapID], source = "map", detail = "map:" .. tostring(mapID),
			mapID = mapID, fallback = false }
	end
	local faction
	if type(UnitFactionGroup) == "function" then
		local ok, value = pcall(UnitFactionGroup, "player")
		if ok then faction = value end
	end
	local ah = faction == "Horde" and "horde" or faction == "Alliance" and "alliance"
		or faction == "Neutral" and "neutral" or nil
	return { ah = ah, source = ah and "fallback" or "unknown", detail = tostring(faction or "unavailable"),
		mapID = mapID, fallback = true }
end

local function IdentityText(info)
	info = info or ns.auctionHouse or ns.DetectAuctionHouse()
	local selected = NormalizeAH(ns.selectedAH)
	local current = NormalizeAH(info and info.ah)
	local src = info and info.source or "unknown"
	local sourceText = src == "zone" and ("区域:" .. tostring(info.detail or "?"))
		or src == "map" and ("地图:" .. tostring(info.detail or "?"))
		or src == "fallback" and ("未知位置→" .. tostring(info.detail or "?") .. "阵营回退")
		or "未识别"
	local view = selected and ("查看:" .. AH_LABEL[selected]) or "查看:未定"
	local detected = current and ("当前识别:" .. AH_LABEL[current]) or "当前识别:未知"
	return view .. " · " .. detected .. "（" .. sourceText .. "）"
end
ns.IdentityText = IdentityText

local function EnsureData()
	local d = WuxianCraftData
	if not d or not d.rows then return nil end
	if cache.data ~= d or cache.vendorRevision ~= ns.vendorRevision then
		cache.data = d
		local bySk = {}
		local profs = {}
		for _, r in ipairs(d.rows) do
			local list = bySk[r.sk]
			if not list then
				list = {}
				bySk[r.sk] = list
			end
			list[#list + 1] = r
		end
		local seen = {}
		for _, sk in ipairs(PROF_ORDER) do
			if bySk[sk] then
				profs[#profs + 1] = { sk = sk, name = (bySk[sk][1] and bySk[sk][1].prof) or tostring(sk) }
				seen[sk] = true
			end
		end
		for _, r in ipairs(d.rows) do
			if not seen[r.sk] then
				seen[r.sk] = true
				profs[#profs + 1] = { sk = r.sk, name = r.prof or tostring(r.sk) }
			end
		end
		cache.bySk = bySk
		cache.profs = profs
		-- 关注物品集合：所有配方的材料 + 产物
		ns.tracked = {}
		local list = {}
		for _, r in ipairs(d.rows) do
			for _, p in ipairs(r.reags or {}) do
				local id = p[1]
				if not ns.tracked[id] then ns.tracked[id] = true; list[#list + 1] = id end
			end
			for _, p in ipairs(r.prods or {}) do
				local id = p[1]
				if not ns.tracked[id] then ns.tracked[id] = true; list[#list + 1] = id end
			end
		end
		cache.trackedList = list
		-- 配方数据或商人目录重建后，重新并入玩家已关注的库存原料；旧存档不需要迁移。
		for id in pairs(cache.inventoryTracked) do
			if not ns.tracked[id] then ns.tracked[id] = true; list[#list + 1] = id end
		end
		cache.vendorRevision = ns.vendorRevision
		if RefreshVendorCatalog then RefreshVendorCatalog() end
	end
	return d
end

local function ItemInfo(id)
	local d = cache.data
	return d and d.items and d.items[id] or cache.extraItems and cache.extraItems[id] or nil
end

-- 新结构：items 只有共享元数据，行情字段只存在于 markets[ah].items。
-- 旧结构仅在其 market key 精确匹配 ah 时兼容；绝不把旧单市场数据借给另两家。
local function MarketBucket(d, ah)
	if not d then return nil end
	if type(d.markets) == "table" then
		return type(d.markets[ah]) == "table" and d.markets[ah] or nil
	end
	if d.market == AH_MARKET_KEY[ah] and type(d.items) == "table" then
		return { market = d.market, observedCst = d.observedCst, complete = true, missing = false, items = d.items }
	end
	return nil
end

local function MarketItem(id, ah)
	local bucket = MarketBucket(cache.data, ah)
	return bucket and type(bucket.items) == "table" and bucket.items[id] or nil
end

local function MarketObserved(ah)
	local bucket = MarketBucket(cache.data, ah)
	return bucket and bucket.observedCst or nil
end

local function MarketMissing(ah)
	local bucket = MarketBucket(cache.data, ah)
	return bucket == nil or bucket.missing == true
end

local function ItemName(id)
	local it = ItemInfo(id)
	return it and it.name or ("物品#" .. tostring(id))
end

-- 把一段文字截到 maxW 像素内（按 UTF-8 字符边界截，尾部加 …）；直接用 fs 自身测量
local function FitText(fs, text, maxW)
	text = text or ""
	if maxW <= 0 then return "" end
	fs:SetText(text)
	if (fs:GetStringWidth() or 0) <= maxW then return text end
	local bounds = {}
	local i, n = 1, #text
	while i <= n do
		bounds[#bounds + 1] = i
		local b = string.byte(text, i)
		local step = 1
		if b then
			if b >= 240 then step = 4
			elseif b >= 224 then step = 3
			elseif b >= 192 then step = 2 end
		end
		i = i + step
	end
	local lo, hi, best = 1, #bounds, 0
	while lo <= hi do
		local mid = math.floor((lo + hi) / 2)
		fs:SetText(string.sub(text, 1, bounds[mid] - 1) .. "…")
		if (fs:GetStringWidth() or 0) <= maxW then
			best = mid
			lo = mid + 1
		else
			hi = mid - 1
		end
	end
	local result = best <= 0 and "…" or string.sub(text, 1, bounds[best] - 1) .. "…"
	fs:SetText(result)
	return result
end

-- ============================ 实时价格层 ============================
-- 每条价格记录: { p=价格(铜)|nil, p2=次低挂单价(铜，仅实际观测到才有), q=在售数量,
--                src="ah"|"scan"|"scan0"|"gg"|"none", t=实时观测时间(秒), absent=true 表示已归属当前拍卖行的最新扫描没有挂单, pfrom="gg" }
-- Auctionator 本地键按阵营混合中立，绝不作为任一拍卖行的价格来源。
local function GetScanner()
	local df = rawget(_G, "DF_NS")
	local S = df and df.ProfAuctionScanner
	if S and type(S.GetAuctionQuote) == "function" then return S end
	return nil
end

local function HasAHBucket(t)
	for _, ah in ipairs(AH_ORDER) do
		if type(t[ah]) == "table" then return true end
	end
	return false
end

local function HasFlatRecords(t)
	for key in pairs(t) do
		if not AH_VALID[key] then return true end
	end
	return false
end

-- 旧扁平 live/hist 没有拍卖行归属：完整保留在 db.legacy，再启用只含三桶的新结构。
-- 旧记录不分配给任何一家，因此不会继续冒充实时价或历史。
local function MigrateBucket(db, name)
	local old = db[name]
	if type(old) ~= "table" then old = {} end
	local flat = HasFlatRecords(old)
	local bucketed = HasAHBucket(old)
	if flat or (not bucketed and next(old) ~= nil) then
		db.legacy = type(db.legacy) == "table" and db.legacy or {}
		if db.legacy[name] == nil then db.legacy[name] = old end
		db.legacy.note = "旧扁平数据拍卖行归属未知，仅作备份；未迁入任何拍卖行"
		db.legacy.migratedAt = db.legacy.migratedAt or time()
		local fresh = {}
		for _, ah in ipairs(AH_ORDER) do
			fresh[ah] = type(old[ah]) == "table" and old[ah] or {}
		end
		db[name] = fresh
	else
		if not bucketed then db[name] = {} end
		for _, ah in ipairs(AH_ORDER) do
			if type(db[name][ah]) ~= "table" then db[name][ah] = {} end
		end
	end
end

local function GetDB()
	local db = WuxianCraftDB
	if type(db) ~= "table" then
		db = (ns.db and type(ns.db) == "table") and ns.db or {}
		WuxianCraftDB = db
	end
	MigrateBucket(db, "live")
	MigrateBucket(db, "hist")
	if type(db.scanTags) ~= "table" then db.scanTags = {} end
	if type(db.scanRejections) ~= "table" then db.scanRejections = {} end
	if type(db.syncStatus) ~= "table" then db.syncStatus = {} end
	db.schemaVersion = 2
	ns.db = db
	return db
end
ns.GetDB = GetDB

local function GetSelectedAH()
	local db = GetDB()
	local ah = NormalizeAH(ns.selectedAH) or NormalizeAH(db.selectedAH)
	if not ah then
		local info = ns.auctionHouse or ns.DetectAuctionHouse()
		ns.auctionHouse = info
		ah = NormalizeAH(info and info.ah)
	end
	-- 位置与阵营都未知时只落到无数据的“中立”界面桶并标未识别；绝不默认部落。
	ah = ah or "neutral"
	ns.selectedAH = ah
	return ah
end
ns.GetSelectedAH = GetSelectedAH

local function InvalidatePrices()
	cache.priceMap = nil
	cache.priceMapAH = nil
	cache.evalMap = nil
	cache.eval = nil
	cache.vendorEvalMap = nil
	cache.vendorEvalKey = nil
	cache.vendorEvalAH = nil
	cache.vendorEval = nil
	cache.chain = nil
	cache.chainMap = nil
	cache.chainAH = nil
	cache.chainData = nil
end

function ns.SelectAuctionHouse(ah, reason)
	ah = NormalizeAH(ah)
	if not ah then return false, "invalid_ah" end
	local db = GetDB()
	ns.selectedAH = ah
	db.selectedAH = ah -- 纯界面选择状态，不是观测数据
	InvalidatePrices()
	if ns.HideRowCard then ns.HideRowCard() end
	local w = ns.window
	if w and w.IsShown and w:IsShown() and ns.Render then ns.Render(true) end
	return true, reason
end

function ns.RefreshAuctionHouseIdentity(autoSelect)
	local info = ns.DetectAuctionHouse()
	ns.auctionHouse = info
	if autoSelect and info.ah then ns.SelectAuctionHouse(info.ah, "identified") end
	return info
end

-- 实测商人记录只补目录和价格关注集合，不虚构咕咕成交价、活跃排名或在售量。
RefreshVendorCatalog = function()
	local d = cache.data
	if not d then return end
	local db = type(WuxianCraftDB) == "table" and WuxianCraftDB or ns.db
	local observations = db and type(db.vendors) == "table" and type(db.vendors.items) == "table"
		and db.vendors.items or {}
	local catalog, extras = {}, {}
	local byID = {}
	local function put(id, seed, observed)
		id = tonumber(id)
		if not id or id <= 0 then return end
		local o = type(observed) == "table" and observed or nil
		local s = type(seed) == "table" and seed or {}
		local measurement = (o and (tonumber(o.price) or 0) > 0) and o.price or nil
		local source = measurement and "measured" or "estimate"
		local sell = tonumber(o and o.sell) or tonumber(s.sell) or 0
		local original = tonumber(o and o.original) or tonumber(s.original) or sell * 4
		-- 信息为空或卖店价为 0 不可覆盖种子：仍展示其估算原始价，不编值为 0 铜。
		if sell <= 0 or original <= 0 then
			sell = tonumber(s.sell) or 0
			original = tonumber(s.original) or sell * 4
		end
		local v = {
			item = id, name = (o and o.name) or s.name or ("物品#" .. id),
			q = tonumber(o and o.q) or tonumber(s.q) or 1,
			icon = tonumber(o and o.icon) or tonumber(s.icon) or 0,
			stack = math.max(1, tonumber(o and o.stack) or tonumber(s.stack) or 1),
			sell = sell, original = original, source = source,
			price = tonumber(measurement and o.price) or nil,
			rawPrice = tonumber(o and o.rawPrice) or nil,
			buyStack = tonumber(o and o.buyStack) or nil,
			available = tonumber(o and o.available) or nil,
			limited = source == "measured" and o.limited == true or false,
			vendor = o and o.vendor, observedAt = o and o.observedAt,
		}
		if not byID[id] then
			byID[id] = true
			catalog[#catalog + 1] = v
		end
		if not d.items[id] then
			extras[id] = { name = v.name, q = v.q, icon = v.icon, p = 0, qty = 0, tr = 0 }
		end
		if not ns.tracked[id] then
			ns.tracked[id] = true
			cache.trackedList[#cache.trackedList + 1] = id
		end
	end
	for _, seed in ipairs(d.vendors or {}) do put(seed.item, seed, observations[seed.item]) end
	for id, observed in pairs(observations) do
		if not byID[tonumber(id)] then put(id, nil, observed) end
	end
	table.sort(catalog, function(a, b) return a.item < b.item end)
	cache.vendorCatalog = catalog
	cache.extraItems = extras
	cache.vendorEvalMap = nil
	cache.vendorEval = nil
end
ns.RefreshVendorCatalog = RefreshVendorCatalog

-- 只追踪正整数物品 ID；运行时集合同时驱动搜索捕获和价格表枚举，不写入库存存档。
local function ValidItemID(id)
	local ok, value = pcall(tonumber, id)
	if not ok or type(value) ~= "number" or value ~= value or value == math.huge or value == -math.huge then
		return nil
	end
	if value <= 0 or value ~= math.floor(value) then return nil end
	return value
end

local function TrackInventoryItem(id)
	id = ValidItemID(id)
	if not id then return false end
	cache.inventoryTracked[id] = true
	EnsureData()
	cache.trackedList = cache.trackedList or {}
	if not ns.tracked[id] then
		ns.tracked[id] = true
		cache.trackedList[#cache.trackedList + 1] = id
	end
	InvalidatePrices()
	return true
end
ns.TrackInventoryItem = TrackInventoryItem

-- p2 是该搜索时刻实际观测到的次低挂单，不用外部 7 日参考价冒充。
-- ah 缺省为界面当前选择；搜索捕获显式传物理识别到的拍卖行，避免“查看别家”时写错桶。
local function RecordLive(id, p, q, p2, ah)
	id = ValidItemID(id)
	if not id or not (p and p > 0) then return false end
	EnsureData() -- 测试/早期调用也要先建立关注物品集合，不能只依赖登录事件
	if ns.tracked and not ns.tracked[id] then return false end
	ah = NormalizeAH(ah) or GetSelectedAH()
	local db = GetDB()
	local bucket = db.live[ah]
	if type(bucket) ~= "table" then bucket = {}; db.live[ah] = bucket end
	local rec = bucket[id]
	if not rec then
		rec = {}
		bucket[id] = rec
	end
	rec.p, rec.q, rec.t = p, q or 0, time()
	rec.p2 = (p2 and p2 > 0) and p2 or nil
	rec.ah = ah
	InvalidatePrices()
	return true
end
ns.RecordLive = RecordLive

local function PhysicalAH()
	local info = ns.RefreshAuctionHouseIdentity(false)
	return NormalizeAH(info and info.ah), info
end

local function FiniteNumber(value)
	local ok, number = pcall(tonumber, value)
	if not ok or type(number) ~= "number" or number ~= number or number == math.huge or number == -math.huge then
		return nil
	end
	return number
end

-- 浏览品类只刷新本物理拍卖行的 live；不复用扫描回调，避免把普通浏览写成趋势历史。
function ns.ScheduleBrowseData(delay)
	if ns._browseDataTimer then ns._browseDataTimer:Cancel() end
	ns._browseDataTimer = C_Timer.After(delay or SCAN_DATA_DELAY, function()
		ns._browseDataTimer = nil
		InvalidatePrices()
		if ns.window and ns.window:IsShown() then ns.ScheduleRender(0.4) end
	end)
end

function ns.CaptureBrowseResults(results)
	if type(results) ~= "table" then return 0 end
	local ah = PhysicalAH()
	if not ah then return 0 end
	EnsureData()
	local captured = 0
	for _, result in ipairs(results) do
		if type(result) == "table" and type(result.itemKey) == "table" then
			local id = ValidItemID(result.itemKey.itemID)
			local price = FiniteNumber(result.minPrice)
			local quantity = FiniteNumber(result.totalQuantity)
			if id and ns.tracked[id] and price and price > 0 and quantity and quantity >= 0
				and quantity == math.floor(quantity) then
				if RecordLive(id, price, quantity, nil, ah) then captured = captured + 1 end
			end
		end
	end
	if captured > 0 then ns.ScheduleBrowseData() end
	return captured
end

local function CaptureCommodity(itemID)
	local ah = PhysicalAH()
	if not ah then return false end
	local A = rawget(_G, "C_AuctionHouse")
	if not A or type(A.GetNumCommoditySearchResults) ~= "function" then return end
	local ok, n = pcall(A.GetNumCommoditySearchResults, itemID)
	if not ok or type(n) ~= "number" or n <= 0 then return end
	local best, second, qty = nil, nil, 0
	local limit = math.min(n, 200)
	for i = 1, limit do
		local ok2, info = pcall(A.GetCommoditySearchResultInfo, itemID, i)
		if ok2 and type(info) == "table" then
			local up = tonumber(info.unitPrice)
			if up and up > 0 then
				if not best or up < best then second, best = best, up
				elseif not second or up < second then second = up end
				qty = qty + (tonumber(info.quantity) or 0)
			end
		end
	end
	if best then return RecordLive(itemID, best, qty, second, ah) end
	return false
end

local function CaptureItemKey(itemKey)
	if type(itemKey) ~= "table" then return false end
	local ah = PhysicalAH()
	if not ah then return false end
	local id = tonumber(itemKey.itemID)
	if not id then return end
	if ns.tracked and not ns.tracked[id] then return end
	local A = rawget(_G, "C_AuctionHouse")
	if not A or type(A.GetNumItemSearchResults) ~= "function" then return end
	local ok, n = pcall(A.GetNumItemSearchResults, itemKey)
	if not ok or type(n) ~= "number" or n <= 0 then return end
	local best, second, qty = nil, nil, 0
	local limit = math.min(n, 200)
	for i = 1, limit do
		local ok2, info = pcall(A.GetItemSearchResultInfo, itemKey, i)
		if ok2 and type(info) == "table" then
			local q = tonumber(info.quantity) or 1
			local b = tonumber(info.buyoutAmount) or 0
			if q > 0 and b > 0 then
				local unit = b / q
				if not best or unit < best then second, best = best, unit
				elseif not second or unit < second then second = unit end
				qty = qty + q
			end
		end
	end
	if best then return RecordLive(id, best, qty, second, ah) end
	return false
end

-- 一个 observedAt 只能归属一个拍卖行。首次打标签后不可改投他行。
function ns.TagScanSnapshot(observedAt, ah, origin)
	observedAt = tonumber(observedAt)
	ah = NormalizeAH(ah)
	if not observedAt or observedAt <= 0 or not ah then return false end
	local db = GetDB()
	local key = tostring(math.floor(observedAt))
	local existing = db.scanTags[key]
	if type(existing) == "table" then return existing.ah == ah end
	local info = ns.auctionHouse or ns.DetectAuctionHouse()
	db.scanTags[key] = { ah = ah, t = math.floor(observedAt), origin = origin or "unknown",
		taggedAt = time(), source = info and info.source or nil, detail = info and info.detail or nil }
	-- 只保留 30 天的标签，避免 SavedVariables 无限增长；历史值本身仍按桶保留。
	local cutoff = time() - 30 * 86400
	for tagKey, tag in pairs(db.scanTags) do
		if type(tag) ~= "table" or (tonumber(tag.t) or 0) < cutoff then db.scanTags[tagKey] = nil end
	end
	return true
end

local function RejectSnapshot(pm, ah, observedAt, reason, tag)
	local rejected = { observedAt = observedAt, expected = ah, reason = reason,
		actual = tag and tag.ah or nil }
	pm.meta.rejectedScan = rejected
	local key = table.concat({ ah, tostring(observedAt), reason, tostring(tag and tag.ah or "nil") }, ":")
	if ns._lastScanRejectKey == key then return end
	ns._lastScanRejectKey = key
	local db = GetDB()
	local list = db.scanRejections
	list[#list + 1] = { observedAt = observedAt, expected = ah, actual = tag and tag.ah or nil,
		reason = reason, at = time() }
	while #list > 20 do table.remove(list, 1) end
end

local function SnapshotAllowed(pm, ah, observedAt)
	observedAt = tonumber(observedAt)
	if not observedAt or observedAt <= 0 then
		RejectSnapshot(pm, ah, observedAt, "missing_observed_at", nil)
		return false
	end
	local tag = GetDB().scanTags[tostring(math.floor(observedAt))]
	if type(tag) ~= "table" or not NormalizeAH(tag.ah) then
		RejectSnapshot(pm, ah, observedAt, "untagged", nil)
		return false
	end
	if tag.ah ~= ah then
		RejectSnapshot(pm, ah, observedAt, "cross_house", tag)
		return false
	end
	return true
end

-- 为所有关注物品算指定拍卖行的价格表（由 GetPriceMap 按拍卖行缓存）。
local function BuildPriceMap(ah)
	ah = NormalizeAH(ah) or GetSelectedAH()
	local d = EnsureData()
	local pm = { ah = ah, market = AH_MARKET_KEY[ah], observed = MarketObserved(ah),
		meta = { ah = ah, market = AH_MARKET_KEY[ah], marketMissing = MarketMissing(ah) }, df = {} }
	if not d or not d.items then return pm end
	local S = GetScanner()
	local own = GetDB().live[ah]
	local now = time()
	local observedCst = MarketObserved(ah)
	local snapshotAt = ParseMarketTime(observedCst)
	local meta = pm.meta
	meta.snapshotText, meta.snapshotAt = observedCst, snapshotAt
	meta.snapshotAge = snapshotAt and math.max(0, now - snapshotAt) or nil
	meta.snapshotAgeText = snapshotAt and PriceAgeText(math.max(0, now - snapshotAt)) or "时间未知"
	meta.snapshotFresh = snapshotAt ~= nil and (now - snapshotAt) <= PRICE_FRESH_MAX or false
	local metaCounts = { total = 0, priced = 0, usable = 0, fresh = 0, stale = 0, outlier = 0, missing = 0 }
	local dfmap = pm.df
	local priceItems = {}
	for id, it in pairs(d.items) do priceItems[id] = it end
	for id, it in pairs(cache.extraItems or {}) do priceItems[id] = it end
	for id in pairs(cache.inventoryTracked or {}) do
		if not priceItems[id] then priceItems[id] = true end
	end
	for id in pairs(priceItems) do
		local liveT, liveP, liveQ, liveP2, liveSrc, absent
		if own then
			local o = own[id]
			if type(o) == "table" and o.t and (now - o.t) <= OWN_MAX_AGE and (tonumber(o.p) or 0) > 0 then
				liveT, liveP, liveQ, liveP2, liveSrc = o.t, tonumber(o.p), tonumber(o.q) or 0, tonumber(o.p2), "ah"
			end
		end
		if S then
			local ok, p, q, book, valid, smeta = pcall(S.GetAuctionQuote, id)
			if ok and valid == true then
				local t = type(smeta) == "table" and tonumber(smeta.observedAt) or nil
				if SnapshotAllowed(pm, ah, t) then
					local qn = tonumber(q) or 0
					local up = (p and p > 0 and qn > 0) and p or 0
					-- 只认扫描器实际返回的挂单价格簿；找不到严格更高的价格就不编次低价。
					local p2
					if type(book) == "table" and type(book.prices) == "table" then
						for _, bp in ipairs(book.prices) do
							bp = tonumber(bp)
							if bp and bp > up and (not p2 or bp < p2) then p2 = bp end
						end
					end
					dfmap[id] = { t = t, p = up, q = qn, p2 = p2 }
					if not liveT or t > liveT then
						if up > 0 then
							liveT, liveP, liveQ, liveP2, liveSrc, absent = t, up, qn, p2, "scan", false
						else
							liveT, liveP, liveQ, liveP2, liveSrc, absent = t, nil, 0, nil, "scan0", true
						end
					end
				end
			end
		end
		local rec
		if liveT then
			rec = { p = liveP, q = liveQ or 0, p2 = liveP2, t = liveT, src = liveSrc, absent = absent,
				observedAt = liveT }
		end
		local mi = MarketItem(id, ah)
		if mi then
			if not rec then
				rec = { p = tonumber(mi.p) or 0, q = tonumber(mi.qty) or 0, src = "gg",
					observedAt = snapshotAt, observedCst = observedCst }
			elseif not rec.p then
				rec.p = tonumber(mi.p) or 0
				rec.pfrom = "gg"
				rec.observedAt = rec.observedAt or snapshotAt
			end
			local mref = PriceNum(mi.ref)
			if mref and mref > 0 then rec.ref = mref end
		end
		local out = rec or { p = 0, q = 0, src = "none" }
		pm[id] = out
		if out.t then
			if out.src == "ah" then
				if not meta.ownT or out.t > meta.ownT then meta.ownT = out.t end
			else
				if not meta.scanT or out.t > meta.scanT then meta.scanT = out.t end
			end
		end
		local q = PriceQuality(out, now)
		out.quality, out.state, out.fresh, out.outlier, out.usable = q, q.state, q.fresh, q.outlier, q.usable
		out.age, out.ageText, out.observedAt, out.ref = q.age, q.ageText, q.observedAt or out.observedAt, q.ref
		metaCounts.total = metaCounts.total + 1
		if out.p and out.p > 0 then metaCounts.priced = metaCounts.priced + 1 end
		if q.usable then metaCounts.usable = metaCounts.usable + 1; metaCounts.fresh = metaCounts.fresh + 1
		elseif q.state == "outlier" then metaCounts.outlier = metaCounts.outlier + 1
		elseif q.state == "stale" then metaCounts.stale = metaCounts.stale + 1
		else metaCounts.missing = metaCounts.missing + 1 end
	end
	meta.counts = metaCounts
	return pm
end

-- 价格来源没变时复用同一份表；缓存 key 含拍卖行，切行/新数据都会失效。
local function GetPriceMap(ah)
	ah = NormalizeAH(ah) or GetSelectedAH()
	if not cache.priceMap or cache.priceMapAH ~= ah then
		cache.priceMap = BuildPriceMap(ah)
		cache.priceMapAH = ah
		cache.evalMap = nil
		cache.eval = nil
		cache.vendorEvalMap = nil
		cache.vendorEvalKey = nil
		cache.vendorEvalAH = nil
		cache.vendorEval = nil
		cache.chain = nil
		cache.chainMap = nil
		cache.chainAH = nil
		cache.chainData = nil
	end
	return cache.priceMap
end
ns.GetPriceMap = GetPriceMap

-- 把已通过拍卖行标签校验的扫描快照记入该拍卖行历史（最新 + 前 10 次，HIST_MAX 条）。
local function UpdateHistory(pm, ah)
	ah = NormalizeAH(ah) or NormalizeAH(pm and pm.ah) or GetSelectedAH()
	if pm and pm.ah and pm.ah ~= ah then return false end
	local db = GetDB()
	local bucket = db.hist[ah]
	if type(bucket) ~= "table" then bucket = {}; db.hist[ah] = bucket end
	local dfm = pm and pm.df
	if not dfm then return false end
	local changed = false
	for id, rec in pairs(dfm) do
		local t = rec.t
		if t and t > 0 then
			local h = bucket[id]
			if not h then
				h = {}
				bucket[id] = h
			end
			local last = h[#h]
			if not last or last.t < t then
				h[#h + 1] = { t = t, p = rec.p or 0, q = rec.q or 0 }
				while #h > HIST_MAX do table.remove(h, 1) end
				changed = true
			elseif last.t == t then
				local np = rec.p or 0
				if np > 0 and (last.p or 0) ~= np then
					last.p = np
					changed = true
				end
			end
		end
	end
	return changed
end
ns.UpdateHistory = UpdateHistory

-- 历史有新增/修正时让配方评估失效；价格表本身不变。
local function RecordHistory(pm, ah)
	local changed = UpdateHistory(pm, ah)
	if changed then
		cache.evalMap = nil
		cache.eval = nil
	end
	return changed
end

local function HistoryOf(id, ah)
	local db = GetDB()
	local bucket = db.hist[ah]
	return type(bucket) == "table" and bucket[id] or nil
end
ns.HistoryOf = HistoryOf

-- 趋势：最近 7×24h 时间窗内的扫描样本；缺时间戳的旧样本不混入趋势。
local TREND_WINDOW = 7 * 86400
local function TrendOf(id, ah, now)
	ah = NormalizeAH(ah) or GetSelectedAH()
	local raw = HistoryOf(id, ah)
	if not raw or #raw < 2 then return nil end
	now = PriceNum(now) or (type(time) == "function" and time() or 0)
	local cutoff = now - TREND_WINDOW
	local h = {}
	for _, entry in ipairs(raw) do
		local t = PriceNum(entry.t)
		if t and t >= cutoff then h[#h + 1] = entry end
	end
	if #h < 2 then return nil end
	local latest = h[#h]
	local prev = h[#h - 1]
	local n = #h - 1
	local sumP, sumQ, validP = 0, 0, 0
	local pmin, pmax
	for i = 1, n do
		local e = h[i]
		if (e.p or 0) > 0 then
			sumP = sumP + e.p
			validP = validP + 1
			if not pmin or e.p < pmin then pmin = e.p end
			if not pmax or e.p > pmax then pmax = e.p end
		end
		sumQ = sumQ + (e.q or 0)
	end
	local avgP = validP > 0 and (sumP / validP) or nil
	local avgQ = n > 0 and (sumQ / n) or nil
	local lp, pp = latest.p or 0, prev.p or 0
	local lq, pq = latest.q or 0, prev.q or 0
	local priceChg = (lp > 0 and pp > 0) and ((lp - pp) / pp * 100) or nil
	local priceVsAvg = (lp > 0 and avgP and avgP > 0) and ((lp - avgP) / avgP * 100) or nil
	local qtyChg = (pq > 0) and ((lq - pq) / pq * 100) or nil
	local qtyVsAvg = (avgQ and avgQ > 0) and ((lq - avgQ) / avgQ * 100) or nil
	local ups, downs = 0, 0
	for i = 2, #h do
		local a, b = h[i - 1].p or 0, h[i].p or 0
		if a > 0 and b > 0 then
			if b > a then ups = ups + 1 elseif b < a then downs = downs + 1 end
		end
	end
	return { latest = latest, prev = prev, n = n, avgP = avgP, avgQ = avgQ, pmin = pmin, pmax = pmax,
		priceChg = priceChg, priceVsAvg = priceVsAvg, qtyChg = qtyChg, qtyVsAvg = qtyVsAvg, ups = ups, downs = downs, ah = ah,
		samples = h, windowDays = 7, windowStart = cutoff, windowCount = #h, scanCount = #raw }
end
ns.TrendOf = TrendOf

local function PriceNote(rec)
	if not rec then return "无价" end
	if rec.src == "none" then return "缺价" end
	local q = rec.quality or PriceQuality(rec)
	if rec.src == "ah" then return "本拍卖行搜索 " .. q.ageText end
	if rec.src == "scan" then return "本拍卖行扫描 " .. q.ageText end
	if rec.src == "scan0" then return "本拍卖行无挂单·咕咕兜底" end
	return "咕咕快照（本拍卖行）" .. (q.state ~= "fresh" and (" · " .. q.ageText) or "")
end

-- ============================ 计算与排序 ============================
-- 纯计算入口：次低价只有调用方提供可信观测时才用；不拿 7 日参考价冒充次低价。
-- input = {cost, revenue, price, qty, out, fee, du, stock, rank, tv, known, nextPrice}
-- 日销量先连续计算再向下取整：不足 1 件时不四舍五入成 1，避免无销量却报利润。
local function CalculateConservative(input)
	input = input or {}
	local out = math.max(1, tonumber(input.out) or 1)
	local qty = math.max(0, math.floor(tonumber(input.qty) or 0))
	local price = tonumber(input.price) or 0
	local revenue = tonumber(input.revenue) or 0
	local cost = tonumber(input.cost) or 0
	local fee = tonumber(input.fee) or 0.05
	local stock = math.max(0, tonumber(input.stock) or qty)
	local du = tonumber(input.du)
	local rank = math.max(0, math.min(100, tonumber(input.rank) or 0))
	local days = (du and du > 0 and stock > 0) and stock / du or nil
	local tv = tonumber(input.tv)
	local trusted = (tv or 0) > 0 and du and du > 0 and stock > 0 and rank > 0
		and days and days >= MIN_TRUST_STOCK_DAYS or false
	local result = {
		trusted = trusted,
		-- 0.25.0：未可信/缺 tv/缺保守日利一律算低置信度，避免出现「可信但保守日利 —」。
		lowConfidence = true,
		stockDays = days,
		trial = 0,
		trialItems = 0,
		priceSource = "none",
	}
	if input.known == false then
		result.reason, result.lowConfidence, result.trusted = "未学配方", false, false
		return result
	end
	if cost <= 0 or revenue <= 0 or price <= 0 then
		result.reason = "缺价" ; return result
	end
	local conservativeRevenue = revenue * CONSERVATIVE_UNDERCUT
	if revenue == price * out and tonumber(input.nextPrice) and input.nextPrice > 0 then
		-- 有真实次低价：最多卖到次低价再让 5%，且绝不高于当前最低价。
		conservativeRevenue = math.min(revenue, input.nextPrice * CONSERVATIVE_UNDERCUT * out)
		result.priceSource = "next"
	else
		result.priceSource = "undercut"
	end
	result.price = conservativeRevenue / out
	result.profit = conservativeRevenue * (1 - fee) - cost
	if result.profit <= 0 then result.reason = "让价后不盈利" ; return result end
	if qty <= 0 then result.reason = "当前无挂单，需求未验证" ; return result end
	-- 试单按制作次数计，但总件数严格不超过 3；单次产出本身超过 3 件时不建议试单。
	local maxTrial = math.floor(TRIAL_MAX / out)
	if maxTrial < 1 then result.reason = "单次产出超过3件，无法小批试单" ; return result end
	if trusted then
		local rankFactor = math.min(1, rank / ACTIVE_RANK)
		local demand = math.min(du * CONSERVATIVE_DEMAND_SHARE, stock * CONSERVATIVE_STOCK_SHARE) * rankFactor
		local units = math.floor(demand + 1e-9)
		result.rankFactor = rankFactor
		result.demand = demand
		result.units = units
		if units > 0 then
			result.daily = result.profit * units / out
			result.trial = math.min(maxTrial, math.max(1, math.floor(units / out)))
		else
			result.reason = "保守日销量不足1件"
			result.trial = 1 -- 只验证成交，不把它算成日收益
		end
	else
		local why
		if tv == 0 then why = "咕咕24h无成交"
		elseif (tv or 0) <= 0 then why = "缺咕咕成交数据"
		elseif rank <= 0 then why = "缺咕咕活跃排名"
		else why = "成交额与在售量矛盾（库存天<0.2）" end
		result.reason = why
		result.trial = tv == 0 and 0 or 1
	end
	result.trialItems = (result.trial or 0) * out
	result.lowConfidence = not (trusted and result.daily and result.daily > 0)
	if result.lowConfidence and not result.reason then
		result.reason = "保守日销量不足1件"
	end
	return result
end
ns.CalculateConservative = CalculateConservative

-- ============================ 产业链指标（0.13.0） ============================
-- 拓扑只随配方数据变化；价格相关结果只按当前拍卖行的 priceMap 身份缓存。
-- 纯自制从有本行价格的叶子做同步松弛，绝不拿可生产节点的直购价播种。
local Chain = {}
ns.Chain = Chain

local function ChainNumber(value)
	if type(value) == "boolean" then return nil end
	local ok, number = pcall(tonumber, value)
	if not ok or type(number) ~= "number" or number ~= number
		or number == math.huge or number == -math.huge then return nil end
	return number
end

local function ChainPositive(value)
	local number = ChainNumber(value)
	return number and number > 0 and number or nil
end

local function ChainFee(data)
	local fee = ChainNumber(type(data) == "table" and data.feeRate or nil) or 0.05
	return fee >= 0 and fee < 1 and fee or 0.05
end

local function ChainPrice(pm, id)
	local rec = type(pm) == "table" and pm[id] or nil
	return ChainPositive(type(rec) == "table" and rec.p or nil)
end

local function ChainQuantity(pm, id)
	local rec = type(pm) == "table" and pm[id] or nil
	local quantity = ChainNumber(type(rec) == "table" and rec.q or nil)
	return quantity and quantity >= 0 and quantity or nil
end

function Chain.DirectSaleNet(pm, id, fee)
	local rec = type(pm) == "table" and pm[id] or nil
	local price = ChainPrice(pm, id)
	if not price then return nil end
	fee = ChainNumber(fee) or 0.05
	local cons = CalculateConservative({ cost = 1, revenue = price, price = price,
		qty = ChainQuantity(pm, id) or 0, out = 1, fee = fee, known = true,
		nextPrice = type(rec) == "table" and ChainPositive(rec.p2) or nil })
	local consPrice = ChainPositive(cons and cons.price)
	if not consPrice then return nil end
	return consPrice * (1 - fee)
end

function Chain.ConservativeNet(pm, row, data)
	local fee = ChainFee(data)
	local revenue = 0
	for _, product in ipairs(row.prods or {}) do
		local price, quantity = ChainPrice(pm, product[1]), ChainPositive(product[2])
		if not price or not quantity then return nil end
		revenue = revenue + price * quantity
	end
	local out = ChainPositive(row.out) or 1
	local mainPrice = ChainPrice(pm, row.item)
	if revenue <= 0 or not mainPrice then return nil end
	local main = pm[row.item]
	local cons = CalculateConservative({ cost = 1, revenue = revenue, price = mainPrice,
		qty = ChainQuantity(pm, row.item) or 0, out = out, fee = fee, known = true,
		nextPrice = type(main) == "table" and ChainPositive(main.p2) or nil })
	local consPrice = ChainPositive(cons and cons.price)
	if not consPrice then return nil end
	return consPrice * out * (1 - fee), consPrice
end

local function BuildChainTopology(data)
	local topology = { nodes = {}, nodeSet = {}, producers = {}, consumers = {}, recipes = {},
		forward = {}, reverse = {}, cyclic = {}, cycleDependent = {}, exposure = {}, recipeByRow = {} }
	local function node(value)
		local id = ChainPositive(value)
		if not id or id ~= math.floor(id) then return nil end
		if not topology.nodeSet[id] then
			topology.nodeSet[id] = true
			topology.nodes[#topology.nodes + 1] = id
			topology.producers[id], topology.consumers[id] = {}, {}
			topology.forward[id], topology.reverse[id] = {}, {}
		end
		return id
	end
	for id in pairs(data.items or {}) do node(id) end
	for index, row in ipairs(data.rows or {}) do
		local item = ChainPositive(row.item)
		local out = row.out == nil and 1 or ChainPositive(row.out)
		local valid = item and out and type(row.reags) == "table" and #row.reags > 0
			and type(row.prods) == "table" and #row.prods > 0 or false
		local reags, prods = {}, {}
		if valid then
			for _, pair in ipairs(row.reags) do
				local id, quantity = ChainPositive(pair[1]), ChainPositive(pair[2])
				if not id or not quantity then valid = false; break end
				reags[#reags + 1] = { id, quantity }
			end
			for _, pair in ipairs(row.prods) do
				local id, quantity = ChainPositive(pair[1]), ChainPositive(pair[2])
				if not id or not quantity then valid = false; break end
				prods[#prods + 1] = { id, quantity }
			end
		end
		if valid then
			item = node(item)
			local edge = { index = index, item = item, out = out, reags = reags, prods = prods,
				prof = row.prof or "", sk = tonumber(row.sk) or 0, recipe = row.recipe or row.name or "", row = row }
			topology.recipes[#topology.recipes + 1] = edge
			topology.recipeByRow[row] = edge
			topology.producers[item][#topology.producers[item] + 1] = edge
			for _, pair in ipairs(reags) do
				local id = node(pair[1])
				topology.consumers[id][#topology.consumers[id] + 1] = edge
				topology.forward[id][item] = true
				topology.reverse[item][id] = true
			end
			for _, pair in ipairs(prods) do node(pair[1]) end
		end
	end
	table.sort(topology.nodes)

	-- 迭代 Kosaraju：只标记环，不用递归，深链和自环也不会爆栈。
	local visited, finish = {}, {}
	for _, start in ipairs(topology.nodes) do
		if not visited[start] then
			visited[start] = true
			local stack = { { id = start, expanded = false } }
			while #stack > 0 do
				local frame = table.remove(stack)
				if frame.expanded then
					finish[#finish + 1] = frame.id
				else
					stack[#stack + 1] = { id = frame.id, expanded = true }
					for neighbor in pairs(topology.forward[frame.id]) do
						if not visited[neighbor] then
							visited[neighbor] = true
							stack[#stack + 1] = { id = neighbor, expanded = false }
						end
					end
				end
			end
		end
	end
	local assigned = {}
	for index = #finish, 1, -1 do
		local start = finish[index]
		if not assigned[start] then
			assigned[start] = true
			local component, stack = {}, { start }
			while #stack > 0 do
				local current = table.remove(stack)
				component[#component + 1] = current
				for neighbor in pairs(topology.reverse[current]) do
					if not assigned[neighbor] then
						assigned[neighbor] = true
						stack[#stack + 1] = neighbor
					end
				end
			end
			if #component > 1 then
				for _, id in ipairs(component) do topology.cyclic[id] = true end
			elseif topology.forward[start][start] then
				topology.cyclic[start] = true
			end
		end
	end

	-- 材料→配方→主产物；节点和配方都去重，菱形不重复，环不会无限遍历。
	-- 曝光集合按需计算：只有被查询的物品才展开，冷启动不再为全部节点各跑一次 BFS。
	topology.exposure = setmetatable({}, { __index = function(store, id)
		if not topology.nodeSet[id] then return nil end
		local descendants, seenRecipes, seenNodes = {}, {}, { [id] = true }
		local queue, head = { id }, 1
		while queue[head] do
			local current = queue[head]
			head = head + 1
			for _, edge in ipairs(topology.consumers[current] or {}) do
				if not seenRecipes[edge.index] then
					seenRecipes[edge.index] = true
					descendants[edge.item] = true
					if not seenNodes[edge.item] then
						seenNodes[edge.item] = true
						queue[#queue + 1] = edge.item
					end
				end
			end
		end
		descendants[id] = nil
		local list = {}
		for downstream in pairs(descendants) do list[#list + 1] = downstream end
		table.sort(list)
		rawset(store, id, list)
		return list
	end })
	-- 环本身及其所有结构下游都保留“环”原因，避免把未知环的传播误标成普通缺价。
	for id in pairs(topology.cyclic) do
		topology.cycleDependent[id] = true
		for _, downstream in ipairs(topology.exposure[id] or {}) do
			topology.cycleDependent[downstream] = true
		end
	end
	return topology
end

local function ChainCandidate(edge, costs, depths)
	local total, depth = 0, 0
	for _, pair in ipairs(edge.reags) do
		local unit, inputDepth = costs[pair[1]], depths[pair[1]]
		if unit == nil or inputDepth == nil then return nil end
		total = total + unit * pair[2]
		if inputDepth > depth then depth = inputDepth end
	end
	local unit = ChainPositive(total / edge.out)
	if not unit then return nil end
	return unit, depth + 1
end

local function ChainRouteCost(edge, costs)
	return ChainCandidate(edge, costs, setmetatable({}, { __index = function() return 0 end }))
end

-- 已选路径的叶子展开按需计算；显式栈而非递归，深链不会叠加 __index 调用层数。
-- 原料 depth 必须严格小于当前节点，环与不完整路径都不会产生展开结果（与全量计算一致）。
local function BuildChainRequirements(chain, id)
	local topology, costs, depths = chain.topology, chain.costs, chain.depths
	if not topology.nodeSet[id] then return nil end
	local failed = {}
	local stack = { id }
	while #stack > 0 do
		local current = stack[#stack]
		if rawget(chain.requirements, current) ~= nil or failed[current] then
			stack[#stack] = nil
		elseif not topology.nodeSet[current] or costs[current] == nil or depths[current] == nil then
			failed[current], stack[#stack] = true, nil
		elseif #topology.producers[current] == 0 then
			rawset(chain.requirements, current, { [current] = 1 })
			stack[#stack] = nil
		else
			local edge = chain.selected[current]
			if not edge then
				failed[current], stack[#stack] = true, nil
			else
				local blocked, incomplete = false, false
				for _, pair in ipairs(edge.reags) do
					local reagent = pair[1]
					if depths[reagent] == nil or depths[reagent] >= depths[current] then
						incomplete = true
						break
					end
					if rawget(chain.requirements, reagent) == nil then
						if failed[reagent] then
							incomplete = true
							break
						end
						blocked = true
						stack[#stack + 1] = reagent
					end
				end
				if incomplete then
					failed[current], stack[#stack] = true, nil
				elseif not blocked then
					local expanded = {}
					for _, pair in ipairs(edge.reags) do
						for leaf, quantity in pairs(chain.requirements[pair[1]]) do
							expanded[leaf] = (expanded[leaf] or 0) + quantity * pair[2] / edge.out
						end
					end
					rawset(chain.requirements, current, expanded)
					stack[#stack] = nil
				end
				-- blocked 时当前节点留在栈上，等子节点展开后再回到这里合并。
			end
		end
	end
	return rawget(chain.requirements, id)
end

-- 单个节点的明细、替代路线与叶子占比；结果写入 chain.items 缓存。
local function BuildChainItem(chain, id)
	local topology, pm, costs, depths = chain.topology, chain.pm, chain.costs, chain.depths
	if not topology.nodeSet[id] then return nil end
	local producers = topology.producers[id]
	local direct, pure = ChainPrice(pm, id), costs[id]
	local isLeaf = #producers == 0
	local best, choice, reasonCode, reason
	if not chain.converged and not isLeaf then
		best, choice, reasonCode = direct, direct and "buy" or "unknown", "not_converged"
		reason = "纯链路未收敛；不输出自制成本"
	elseif isLeaf then
		pure, best = direct, direct
		choice = direct and "buy" or "unknown"
		reasonCode = direct and "leaf" or "missing_price"
		reason = direct and "叶子按本行直购价" or "叶子缺价"
	elseif direct and pure then
		if direct < pure then
			best, choice, reasonCode, reason = direct, "buy", "buy_cheaper", "买更便宜"
		elseif pure < direct then
			best, choice, reasonCode, reason = pure, "craft", "craft_cheaper", "自制更便宜"
		else
			best, choice, reasonCode, reason = direct, "same", "same", "买/造成本相同"
		end
	elseif direct then
		best, choice = direct, "buy"
		local dependsOnCycle = topology.cycleDependent[id] == true
		reasonCode = dependsOnCycle and "unknown_cycle" or "missing_price"
		reason = dependsOnCycle and "纯链路含未知环；仅本行直购可用" or "仅本行直购可用；纯自制缺价"
	elseif pure then
		best, choice, reasonCode, reason = pure, "craft", "craft_only", "仅纯自制路径可用"
	else
		choice = "unknown"
		local dependsOnCycle = topology.cycleDependent[id] == true
		reasonCode = dependsOnCycle and "unknown_cycle" or "missing_price"
		reason = dependsOnCycle and "纯链路含未知环" or "缺价"
	end
	local downstream = topology.exposure[id] or {}
	local examples = {}
	for index = 1, math.min(3, #downstream) do
		local downstreamID = downstream[index]
		examples[index] = { item = downstreamID, name = ItemName(downstreamID) }
	end
	local item = { item = id, name = ItemName(id), direct = direct, pure = pure, best = best,
		choice = choice, reasonCode = reasonCode, reason = reason, isLeaf = isLeaf,
		listedQty = ChainQuantity(pm, id), downstreamCount = #downstream, downstream = downstream,
		downstreamExamples = examples, depth = depths[id], routeCount = #producers,
		cyclic = topology.cycleDependent[id] or nil, leaves = {} }

	-- 同物品的已知纯自制路线排名；缺价路线不参与，不用 0 让路线获胜。
	if #producers >= 2 then
		local routes = {}
		for _, edge in ipairs(producers) do
			local unit = ChainRouteCost(edge, costs)
			if unit then routes[#routes + 1] = { cost = unit, edge = edge } end
		end
		if #routes >= 2 then
			table.sort(routes, function(a, b)
				if a.cost == b.cost then return a.edge.index < b.edge.index end
				return a.cost < b.cost
			end)
			local first, second = routes[1], routes[2]
			item.alternatives = {
				cheapestCost = first.cost, secondCost = second.cost,
				cheapestProf = first.edge.prof, secondProf = second.edge.prof,
				cheapestRecipe = first.edge.recipe, secondRecipe = second.edge.recipe,
				cheapestIndex = first.edge.index, secondIndex = second.edge.index,
				premiumPct = (second.cost - first.cost) / first.cost * 100,
				knownRoutes = #routes, allRoutes = #producers,
			}
		end
	end

	local required = chain.requirements[id]
	if #producers > 0 and required and pure and pure > 0 then
		local leaves = {}
		for leaf, quantity in pairs(required) do
			local price = ChainPrice(pm, leaf)
			leaves[#leaves + 1] = { item = leaf, name = ItemName(leaf), quantity = quantity,
				price = price, listedQty = ChainQuantity(pm, leaf),
				costSharePct = price and (price * quantity / pure * 100) or nil }
		end
		table.sort(leaves, function(a, b)
			local ac, bc = a.costSharePct or -1, b.costSharePct or -1
			if ac == bc then return a.item < b.item end
			return ac > bc
		end)
		item.leaves = leaves
	end
	rawset(chain.items, id, item)
	return item
end

local function BuildChain(data, pm, ah)
	local topology
	if cache.chainTopology and cache.chainTopologyData == data then
		topology = cache.chainTopology
	else
		topology = BuildChainTopology(data)
		cache.chainTopology, cache.chainTopologyData = topology, data
	end
	local chain = { data = data, pm = pm, ah = ah, topology = topology,
		nodeCount = #topology.nodes, recipeCount = #topology.recipes, items = {},
		requirements = {}, recipeMetrics = {}, leafShareCache = {}, converged = false, iterations = 0 }
	local costs, depths, selected = {}, {}, {}
	for _, id in ipairs(topology.nodes) do
		if #topology.producers[id] == 0 then
			costs[id], depths[id] = ChainPrice(pm, id), 0
		end
	end
	local maxRounds = #topology.nodes + 1
	for round = 1, maxRounds do
		chain.iterations = round
		local newCosts, newDepths, newSelected = {}, {}, {}
		for _, id in ipairs(topology.nodes) do
			newCosts[id], newDepths[id], newSelected[id] = costs[id], depths[id], selected[id]
		end
		local changed = false
		for _, edge in ipairs(topology.recipes) do
			local unit, depth = ChainCandidate(edge, costs, depths)
			if unit then
				local old, oldDepth, oldEdge = newCosts[edge.item], newDepths[edge.item], newSelected[edge.item]
				local better = old == nil or unit < old
				local tiedBetter = old ~= nil and unit == old and (oldDepth == nil or depth < oldDepth
					or (depth == oldDepth and (oldEdge == nil or edge.index < oldEdge.index)))
				if better or tiedBetter then
					newCosts[edge.item], newDepths[edge.item], newSelected[edge.item] = unit, depth, edge
					changed = true
				end
			end
		end
		costs, depths, selected = newCosts, newDepths, newSelected
		if not changed then
			chain.converged = true
			break
		end
	end
	if not chain.converged then
		-- 持续降本未收敛时，所有可生产节点的中间结果都不可展示；叶子本行价仍客观可用。
		for _, id in ipairs(topology.nodes) do
			if #topology.producers[id] > 0 then costs[id], depths[id], selected[id] = nil, nil, nil end
		end
	end
	chain.costs, chain.depths, chain.selected = costs, depths, selected

	-- 节点明细、替代路线、叶子展开都改为按需计算并缓存：只有被查询的物品才付代价，
	-- 收敛结果（costs/depths/selected）仍然一次性算完，字段与数值与全量计算完全一致。
	setmetatable(chain.items, { __index = function(_, id) return BuildChainItem(chain, id) end })
	setmetatable(chain.requirements, { __index = function(_, id) return BuildChainRequirements(chain, id) end })
	return chain
end
Chain.Build = BuildChain

function Chain.Get(chain, id)
	id = tonumber(id)
	return chain and id and chain.items[id] or nil
end

function Chain.LeafShares(chain, id, limit)
	id = tonumber(id)
	limit = math.max(1, math.floor(tonumber(limit) or 3))
	if not chain or not id then return {} end
	local key = id .. ":" .. limit
	local cached = chain.leafShareCache[key]
	if cached then return cached end
	local rows, item = {}, Chain.Get(chain, id)
	if item and item.isLeaf and item.direct then
		for _, product in ipairs(chain.topology.exposure[id] or {}) do
			local required = chain.requirements[product]
			local quantity, pure = required and required[id], chain.items[product] and chain.items[product].pure or nil
			if quantity and pure and pure > 0 then
				rows[#rows + 1] = { item = id, product = product, name = ItemName(product), quantity = quantity,
					price = item.direct, listedQty = item.listedQty, costSharePct = item.direct * quantity / pure * 100 }
			end
		end
	end
	table.sort(rows, function(a, b)
		if a.costSharePct == b.costSharePct then return a.product < b.product end
		return a.costSharePct > b.costSharePct
	end)
	local out = {}
	for index = 1, math.min(limit, #rows) do out[index] = rows[index] end
	chain.leafShareCache[key] = out
	return out
end

local function ChainInputCost(row, items, field, pm)
	local total = 0
	for _, pair in ipairs(row.reags or {}) do
		local quantity = ChainPositive(pair[2])
		local item = items[pair[1]]
		local unit = field == "direct" and ChainPrice(pm, pair[1]) or item and item[field] or nil
		if not quantity or not unit then return nil end
		total = total + unit * quantity
	end
	return ChainNumber(total)
end

function Chain.EvaluateRecipe(chain, row, pm)
	if not chain or type(row) ~= "table" or chain.pm ~= pm or not chain.topology.recipeByRow[row] then
		return nil
	end
	local cached = chain.recipeMetrics[row]
	if cached then return cached end
	local one = ChainInputCost(row, chain.items, "direct", pm)
	local full = ChainInputCost(row, chain.items, "pure", pm)
	local best = ChainInputCost(row, chain.items, "best", pm)
	local buyCount, craftCount, unknownCount = 0, 0, 0
	local hasCycle = false
	for _, pair in ipairs(row.reags or {}) do
		local item = chain.items[pair[1]]
		if not item or not item.best then unknownCount = unknownCount + 1
		elseif item.choice == "craft" then craftCount = craftCount + 1
		else buyCount = buyCount + 1 end
		if item and item.cyclic then hasCycle = true end
	end
	local advice, reasonCode
	if not chain.converged then
		advice, reasonCode = "纯链路未收敛；只显示可证明的本行直购", "not_converged"
	elseif not best then
		advice = hasCycle and "部分材料缺价或含未知环" or "部分材料买/造均缺价"
		reasonCode = hasCycle and "unknown_cycle" or "missing_price"
	elseif craftCount > 0 and buyCount > 0 then
		advice, reasonCode = ("建议混合取得：买 %d 项，自制 %d 项"):format(buyCount, craftCount), "mixed"
	elseif craftCount > 0 then
		advice, reasonCode = "建议自制上游：纯自制路径更低或唯一可用", "craft_upstream"
	else
		advice, reasonCode = "建议买上游：本行直购不超过纯自制", "buy_upstream"
	end
	local reason
	if one and full then
		if full > one then reason = "纯自制比一层贵 " .. MoneyStr(full - one) .. "；不要盲目全自制"
		elseif full < one then reason = "纯自制比一层省 " .. MoneyStr(one - full) .. "；混合仍逐项取低"
		else reason = "一层与纯自制成本相同" end
	elseif not full then
		reason = "纯自制缺价或含未知环；未知不按 0"
	else
		reason = "一层材料缺价；纯自制与混合使用可证明路径"
	end
	local net, consPrice = Chain.ConservativeNet(pm, row, chain.data)
	local continuations = {}
	if full and net then
		for _, pair in ipairs(row.reags or {}) do
			local item, quantity = chain.items[pair[1]], ChainPositive(pair[2])
			if item and not item.isLeaf and item.direct and item.pure and quantity then
				local directNet = Chain.DirectSaleNet(pm, pair[1], ChainFee(chain.data))
				if directNet then
					local continuation = (net - (full - item.pure * quantity)) / quantity
					continuations[#continuations + 1] = { item = pair[1], name = item.name, quantity = quantity,
						directNet = directNet, continuationValue = continuation, uplift = continuation - directNet,
						product = row.item, productName = row.name or ItemName(row.item), staticCandidate = true }
				end
			end
		end
	end
	table.sort(continuations, function(a, b)
		if a.uplift == b.uplift then return a.item < b.item end
		return a.uplift > b.uplift
	end)
	local item = chain.items[row.item]
	local metric = { item = row.item, oneLayerCost = one, fullChainCost = full, bestAcquisitionCost = best,
		deltaFullVsOne = one and full and (full - one) or nil,
		deltaBestVsOne = one and best and (best - one) or nil,
		conservativeNet = net, conservativePrice = consPrice, advice = advice, reason = reason,
		reasonCode = reasonCode, buyCount = buyCount, craftCount = craftCount, unknownCount = unknownCount,
		alternatives = item and item.alternatives or nil, leaves = item and item.leaves or {},
		continuations = continuations, staticCandidate = true }
	chain.recipeMetrics[row] = metric
	return metric
end

local function GetChain(pm, ah)
	ah = NormalizeAH(ah) or NormalizeAH(pm and pm.ah) or GetSelectedAH()
	pm = pm or GetPriceMap(ah)
	if pm and pm.ah and pm.ah ~= ah then return nil end
	local data = EnsureData()
	if not data or not pm then return nil end
	if cache.chain and cache.chainMap == pm and cache.chainAH == ah and cache.chainData == data then
		return cache.chain
	end
	cache.chain = BuildChain(data, pm, ah)
	cache.chainMap, cache.chainAH, cache.chainData = pm, ah, data
	return cache.chain
end
ns.GetChain = GetChain

local function PublicChainItem(chain, item)
	if not item then return nil end
	local out = {}
	for key, value in pairs(item) do
		if key ~= "cyclic" then out[key] = value end
	end
	if item.isLeaf then out.leafShares = Chain.LeafShares(chain, item.item, 3) end
	return out
end

WB:Expose("chain", function(args)
	args = type(args) == "table" and args or {}
	local ah = NormalizeAH(args.ah) or GetSelectedAH()
	local chain = GetChain(GetPriceMap(ah), ah)
	if not chain then return { data = false, readOnly = true, ah = ah } end
	local out = { data = true, readOnly = true, ah = ah, converged = chain.converged,
		iterations = chain.iterations, nodeCount = chain.nodeCount, recipeCount = chain.recipeCount }
	local id = tonumber(args.item)
	if id then
		out.found = Chain.Get(chain, id) ~= nil
		out.item = PublicChainItem(chain, Chain.Get(chain, id))
	end
	return out
end, "产业链只读指标：当前/指定拍卖行的直购、纯自制、买/造取低、结构下游、叶子展开、替代路线与叶子成本占比；args: {item, ah}，无写入或游戏操作")

-- 商人套利只使用传入数字，不查询界面、商人或拍卖行，也不写 DB。
-- 成本为实测单价，未采集时才是 sell×4×折扣；挂价是当前最低价再贴边 1 铜。
function ns.CalculateVendor(input)
	input = input or {}
	local measured = tonumber(input.measured)
	local cost = measured and measured > 0 and measured
		or (tonumber(input.original) or 0) * (tonumber(input.discount) or 0.81)
	local fee = tonumber(input.fee) or 0.05
	local price = math.max(0, tonumber(input.price) or 0)
	local edge = math.max(0, price - 1)
	local qty = math.max(0, tonumber(input.qty) or 0)
	local stack = math.max(1, math.floor(tonumber(input.stack) or 20))
	local capital = math.max(0, tonumber(input.capital) or 0)
	local tv = tonumber(input.tv)
	local ggPrice = tonumber(input.guguPrice) or 0
	local du = (tv and tv > 0 and ggPrice > 0) and tv / ggPrice or nil
	local rank = math.max(0, tonumber(input.rank) or 0)
	local rankFactor = math.min(1, rank / ACTIVE_RANK)
	local stockDays = (du and du > 0 and qty > 0) and qty / du or nil
	local trusted = (tv or 0) > 0 and du and du > 0 and qty > 0 and rankFactor > 0
		and stockDays and stockDays >= MIN_TRUST_STOCK_DAYS or false
	local units = trusted and math.floor(math.min(du * CONSERVATIVE_DEMAND_SHARE,
		qty * CONSERVATIVE_STOCK_SHARE) * rankFactor + 1e-9) or nil
	local breakEven = cost > 0 and fee < 1 and cost / (1 - fee) or nil
	local profit = cost > 0 and price > 0 and breakEven and edge * (1 - fee) - cost or nil
	local padding = profit ~= nil and edge - breakEven or nil
	local minMargin = math.max(0, tonumber(input.minMargin) or 5)
	local risk = "yellow"
	if not profit or profit <= 0 or not padding or padding < minMargin then
		risk = "red"
	elseif not trusted or not padding or padding < math.max(minMargin * 2, minMargin + 1) then
		risk = "yellow"
	else
		risk = "green"
	end
	local available = tonumber(input.available)
	local limited = measured ~= nil and measured > 0 and input.limited == true
		and available ~= nil and available >= 0
	local affordGroups = (cost > 0 and stack > 0) and math.floor(capital / (cost * stack) + 1e-9) or 0
	if limited then affordGroups = math.min(affordGroups, math.floor(available / stack)) end
	local trialGroups = 0
	if risk ~= "red" and affordGroups > 0 then
		local cap = 1
		if trusted and units then
			cap = math.min(2, math.max(1, math.floor(units / (2 * stack))))
		end
		trialGroups = math.min(cap, affordGroups)
	end
	local daily = risk ~= "red" and profit and profit > 0 and trusted and units and units > 0
		and profit * units or nil
	local reason
	if not profit then reason = "缺价"
	elseif profit <= 0 then reason = "贴边后不盈利"
	elseif padding < minMargin then reason = "安全垫不足"
	elseif qty <= 0 then reason = "当前无挂单"
	elseif tv == 0 then reason = "咕咕24h无成交"
	elseif (tv or 0) <= 0 then reason = "缺咕咕成交数据"
	elseif rank <= 0 then reason = "缺咕咕活跃排名"
	elseif not trusted then reason = "库存天<0.2"
	elseif units and units <= 0 then reason = "保守日销量不足1件"
	end
	return {
		cost = cost, original = tonumber(input.original) or 0,
		source = measured and measured > 0 and "measured" or "estimate",
		discount = measured and measured > 0 and nil or tonumber(input.discount) or 0.81,
		fee = fee, price = price, secondPrice = tonumber(input.nextPrice), edge = edge, qty = qty,
		profit = profit, roi = profit and cost > 0 and profit / cost * 100 or nil,
		breakEven = breakEven, padding = padding,
		paddingPct = padding and edge > 0 and padding / edge * 100 or nil,
		stockDays = stockDays, rank = rank, rankFactor = rankFactor, tv = tv, du = du, units = units,
		guguPrice = ggPrice, minMargin = minMargin, trusted = trusted,
		daily = daily, dailyProfit = daily, conservativeDaily = daily,
		capacity = units and cost > 0 and units * cost or 0,
		dailyGroups = units and units / stack or nil,
		affordGroups = affordGroups, trialGroups = trialGroups,
		trialCost = trialGroups > 0 and trialGroups * stack * cost or 0,
		trialItems = trialGroups * stack, risk = risk, lowConfidence = not trusted,
		reason = reason, limited = limited, available = available,
	}
end

local function EvalResult(e)
	return { ah = e.ah, item = e.r.item, name = e.r.name, prof = e.r.sk, spec = e.r.spec,
		cost = e.cost, revenue = e.revenue, price = e.price, profit = e.profit, roi = e.roi, qty = e.qty,
		rank = e.rank, tv = e.tv, du = e.du, actDays = e.actDays, pot = e.pot, sp = e.sp, known = e.known,
		conservativePrice = e.consPrice, conservativePriceSource = e.consPriceSource,
		conservativeProfit = e.consProfit, conservativeUnits = e.consUnits,
		conservativeDaily = e.consDaily, trial = e.trial, trialItems = e.trialItems,
		trusted = e.trusted, lowConfidence = e.lowConfidence,
		priceState = e.priceState, priceAgeText = e.priceAgeText, priceSourceLabel = e.priceSourceLabel,
		allPricesUsable = e.allPricesUsable, ref = e.ref,
		conservativeReason = e.consReason }
end

local SORT_LABELS = { name = "物品", cost = "成本", price = "售价", profit = "利润", roi = "利润率", qty = "在售",
	trend = "趋势", active = "活跃", consDaily = "保守日利" }

local function SortDirText(key, desc)
	if key == "name" then return desc and "Z→A" or "A→Z" end
	return desc and "高→低" or "低→高"
end

local function EvalAll(pm, ah)
	local d = EnsureData()
	local mapAH = NormalizeAH(pm and pm.ah)
	ah = NormalizeAH(ah) or mapAH or GetSelectedAH()
	if not d then return {} end
	if mapAH and mapAH ~= ah then return {} end
	local fee = tonumber(d.feeRate) or 0.05
	local ev = {}
	local function take(rec, acc)
		acc.total = acc.total + 1
		if rec then
			local s = rec.src
			if s == "ah" or s == "scan" then acc.live = acc.live + 1
			elseif s == "scan0" then acc.absent = acc.absent + 1
			elseif s == "gg" then acc.gg = acc.gg + 1 end
			if rec.t then
				if not acc.ts or rec.t < acc.ts then acc.ts = rec.t end
				if not acc.tmax or rec.t > acc.tmax then acc.tmax = rec.t end
			end
		else
			acc.none = acc.none + 1
		end
	end
	for _, r in ipairs(d.rows) do
		local acc = { live = 0, absent = 0, gg = 0, none = 0, total = 0 }
		local cost, rev, bad = 0, 0, false
		local allPricesUsable = true
		local function checkUsable(rec)
			local q = rec and (rec.quality or PriceQuality(rec)) or PriceQuality(nil)
			if q.state ~= "fresh" then allPricesUsable = false end
			return q
		end
		for _, p in ipairs(r.reags or {}) do
			local rec = pm[p[1]]
			take(rec, acc)
			checkUsable(rec)
			local pr = rec and rec.p
			if pr and pr > 0 then
				cost = cost + pr * p[2]
			else
				bad = true
			end
		end
		for _, p in ipairs(r.prods or {}) do
			local rec = pm[p[1]]
			take(rec, acc)
			checkUsable(rec)
			local pr = rec and rec.p
			if pr and pr > 0 then
				rev = rev + pr * p[2]
			else
				bad = true
			end
		end
		local e = { r = r, ah = ah, total = acc.total, live = acc.live, absent = acc.absent,
			gg = acc.gg, none = acc.none, ts = acc.ts, tmax = acc.tmax, bad = bad,
			allPricesUsable = allPricesUsable }
		local prec = pm[r.item]
		local pq = prec and (prec.quality or PriceQuality(prec)) or PriceQuality(nil)
		e.priceQuality = pq
		e.priceState = pq.state
		e.priceAgeText = pq.ageText
		e.priceSourceLabel = pq.sourceLabel
		local miRef = MarketItem(r.item, ah)
		e.ref = PriceNum(type(miRef) == "table" and miRef.ref or nil)
		if not bad then
			local profit = rev * (1 - fee) - cost
			e.cost = cost
			e.revenue = rev
			e.profit = profit
			e.roi = cost > 0 and (profit / cost * 100) or 0
			e.price = prec and prec.p or 0
			e.qty = prec and prec.q or 0
		end
		e.tr = TrendOf(r.item, ah)
		e.trend = (e.tr and e.tr.priceChg) or -1e15
		-- 咕咕成交活跃数据只取当前拍卖行对应市场；缺市场/缺 tv 就不估，绝不借用他行。
		local it = MarketItem(r.item, ah) or {}
		local tv = tonumber(it.tv)
		local gp = (it.p and it.p > 0) and it.p or (e.price or 0)
		local du = (tv and tv > 0 and gp > 0) and (tv / gp) or nil
		local stock = ((e.qty or 0) > 0) and e.qty or (tonumber(it.qty) or 0)
		e.rank = tonumber(it.tr) or 0
		e.tv = tv
		e.du = du
		e.actDays = (du and du > 0 and stock > 0) and (stock / du) or nil
		e.pot = (du and du > 0 and (e.profit or 0) > 0) and (e.profit * du) or nil
		e.active = du or -1e15
		e.potential = e.pot or -1e15
		-- 「只看我会做的」：配方里记录的配方法术（IsPlayerSpell）；没记 sp 的当会做（不误藏）
		e.sp = tonumber(r.sp) or 0
		e.known = (e.sp == 0) or (IsPlayerSpell(e.sp) and true or false)
		local cons = CalculateConservative({ cost = e.cost, revenue = e.revenue, price = e.price,
			qty = e.qty, out = r.out, fee = fee, du = du, stock = stock, rank = e.rank, tv = tv,
			known = e.known, nextPrice = pm[r.item] and pm[r.item].p2 })
		e.consPrice, e.consPriceSource = cons.price, cons.priceSource
		e.consProfit, e.consUnits, e.consDaily = cons.profit, cons.units, cons.daily
		e.conservativeDaily = e.consDaily or -1e15 -- 供旧版通用数字排序兼容；展示用 consDaily
		e.trial, e.trialItems, e.lowConfidence, e.consReason = cons.trial, cons.trialItems,
			cons.lowConfidence, cons.reason
		e.consStockDays = cons.stockDays
		e.trusted = cons.trusted == true and cons.lowConfidence ~= true and (cons.daily or 0) > 0
			and allPricesUsable == true and pq.state == "fresh"
		if not allPricesUsable or pq.state ~= "fresh" then
			e.lowConfidence = true
			e.trusted = false
			if not e.consReason or e.consReason == "" then
				e.consReason = pq.state == "stale" and "旧价" or pq.state == "outlier" and "异常价" or "价格不可信"
			end
		end
		ev[#ev + 1] = e
	end
	return ev
end
-- 纯计算入口供热加载后的离屏验证使用；不会打开窗口、搜索拍卖行或触发制作面板。
ns.EvalAll = EvalAll
ns.BuildPriceMap = BuildPriceMap

-- 同一份价格表只评估全部配方一次；价格表或历史变化后 cache.evalMap 会被清掉。
local function GetEval(pm)
	local rebuild = cache.evalMap ~= pm or not cache.eval
	if not rebuild then
		-- 学会/遗忘配方不依赖行情事件；known 也参与保守日利与试单计算，变化时必须整体重估。
		for _, e in ipairs(cache.eval) do
			local known = (e.sp == 0) or (IsPlayerSpell(e.sp) and true or false)
			if e.known ~= known then
				rebuild = true
				break
			end
		end
	end
	if rebuild then
		cache.eval = EvalAll(pm)
		cache.evalMap = pm
	end
	return cache.eval
end

-- ============================ 0.25.0 今日目标 + 今日机会 ============================
local DEFAULT_TODAY_TARGET = 10000000 -- 默认 1000 金
ns.DEFAULT_TODAY_TARGET = DEFAULT_TODAY_TARGET
function ns.GetTodayTarget()
	local db = GetDB()
	local value = PriceNum(type(db) == "table" and db.todayTarget or nil)
	if not value or value <= 0 then return DEFAULT_TODAY_TARGET end
	return math.floor(value + 0.5)
end

function ns.SetTodayTarget(value)
	local target = PriceNum(value)
	if not target or target <= 0 then return false, "invalid_target" end
	target = math.floor(target + 0.5)
	if target < 100 then return false, "too_small" end
	GetDB().todayTarget = target
	return true, target
end

function ns.SetTodayTargetGold(text)
	local gold = PriceNum(type(text) == "string" and text:match("^%s*([%d%.]+)%s*$") or text)
	if not gold or gold <= 0 then return false, "invalid_target" end
	return ns.SetTodayTarget(math.floor(gold * 10000 + 0.5))
end

-- 今日机会：只从新鲜、非异常且扣 5% 手续费后仍盈利的已学配方里选；优先现有库存可做。
-- 最多 3 条，跨已学专业；低置信度/缺数据库存只作为「试单」填充不足的条数，绝不伪装为可信机会。
function ns.TodayOpportunities(pm, inventory, opts)
	opts = type(opts) == "table" and opts or {}
	pm = pm or GetPriceMap(GetSelectedAH())
	local now = PriceNum(opts.now) or (type(time) == "function" and time() or 0)
	local maxCount = math.max(0, math.floor(PriceNum(opts.max) or 3))
	if type(inventory) ~= "table" then
		inventory = ns.GetInventoryReadOnlyReport and ns.GetInventoryReadOnlyReport({ skipChain = true }) or { items = {} }
	end
	local d = EnsureData()
	local fee = tonumber(d and d.feeRate) or 0.05
	local invByID = {}
	for _, row in ipairs(type(inventory.items) == "table" and inventory.items or {}) do
		if row.itemID then invByID[row.itemID] = row end
	end
	local function inventoryAvailable(row)
		if type(row) ~= "table" then return 0 end
		local physical = PriceNum(row.physical)
		if physical ~= nil then return math.max(0, physical) end
		return math.max(0, PriceNum(row.ledger) or 0)
	end
	local meta = type(pm.meta) == "table" and pm.meta or {}
	local counts = type(meta.counts) == "table" and meta.counts or {}
	local result = {
		items = {}, count = 0, empty = true, max = maxCount,
		snapshotText = meta.snapshotText, snapshotAt = meta.snapshotAt,
		snapshotFresh = meta.snapshotFresh == true,
		snapshotAgeText = meta.snapshotAt and PriceAgeText(math.max(0, now - meta.snapshotAt)) or "时间未知",
		freshCount = tonumber(counts.usable) or 0,
		staleCount = tonumber(counts.stale) or 0,
		outlierCount = tonumber(counts.outlier) or 0,
	}
	local trusted, trial = {}, {}
	local reasonCounts = { stale = 0, outlier = 0, missing = 0 }
	local function noteReason(q)
		if not q then reasonCounts.missing = reasonCounts.missing + 1
		elseif q.state == "outlier" then reasonCounts.outlier = reasonCounts.outlier + 1
		elseif q.state == "stale" then reasonCounts.stale = reasonCounts.stale + 1
		else reasonCounts.missing = reasonCounts.missing + 1 end
	end
	for _, e in ipairs(GetEval(pm)) do
		if e.known then
			local r = e.r
			local outCount = math.max(1, PriceNum(r.out) or 1)
			local pricesOk, productQuality, productPrice, productRec = true, nil, nil, nil
			local revenue = 0
			for _, product in ipairs(r.prods or {}) do
				local p, rec, q = UsablePrice(pm, product[1], now)
				if not q or not q.usable or not p then
					pricesOk = false
					noteReason(q)
					break
				end
				if product[1] == r.item then
					productQuality, productPrice, productRec = q, p, rec
				end
				revenue = revenue + p * (PriceNum(product[2]) or 0)
			end
			if not productQuality then productQuality = e.priceQuality end
			if not productPrice then productPrice = PriceNum(e.price) or 0 end
			if not productRec then productRec = pm and pm[r.item] or nil end
			local totalCost, usedInv, usedMarket = 0, false, false
			local stockDoable, craftable = true, nil
			local missing, untracked = {}, {}
			local marketCost, marketKnown = 0, true
			local trackedFocusItemID
			if pricesOk then
				for _, reagent in ipairs(r.reags or {}) do
					local id, qty = reagent[1], PriceNum(reagent[2]) or 0
					local marketPrice, _, marketQ = UsablePrice(pm, id, now)
					if not marketPrice then
						marketKnown = false
					else
						marketCost = marketCost + qty * marketPrice
					end
					local invRow = invByID[id]
					local have = inventoryAvailable(invRow)
					local knownCost = invRow and invRow.costComplete == true and PriceNum(invRow.weightedAverage) or nil
					if invRow then
						if not trackedFocusItemID then trackedFocusItemID = id end
						local per = qty > 0 and math.floor(have / qty) or 0
						if craftable == nil or per < craftable then craftable = per end
						if have < qty then stockDoable = false end
					else
						stockDoable = false
						craftable = 0
						untracked[#untracked + 1] = ItemName(id)
					end
					local covered = (invRow and knownCost and knownCost > 0 and have > 0) and math.min(qty, have) or 0
					if covered > 0 then
						totalCost = totalCost + covered * knownCost
						usedInv = true
					end
					local short = qty - covered
					if short > 1e-9 then
						-- 库存完整成本覆盖的部分不需要市场报价新鲜；未覆盖部分才要求新鲜非异常市价。
						if not marketPrice then
							pricesOk = false
							noteReason(marketQ)
							break
						end
						totalCost = totalCost + short * marketPrice
						usedMarket = true
					end
					local missingNeeded = invRow and math.max(0, qty - have) or qty
					if missingNeeded > 1e-9 then
						missing[#missing + 1] = { itemID = id, name = ItemName(id), need = missingNeeded,
							have = invRow and have or 0, tracked = invRow ~= nil }
					end
				end
			end
			if not stockDoable then craftable = 0 end
			if pricesOk then
				local unitRevenue = revenue / outCount
				local unitCost = totalCost / outCount
				local unitProfit = unitRevenue * (1 - fee) - unitCost
				if unitProfit > 1e-9 then
					local marketQty = PriceNum(e.qty) or (productRec and PriceNum(productRec.q) or 0)
					local stock = marketQty > 0 and marketQty or (productRec and PriceNum(productRec.q) or 0)
					local cons = CalculateConservative({ cost = totalCost, revenue = revenue,
						price = productPrice, qty = marketQty, out = outCount, fee = fee, du = e.du,
						stock = stock, rank = e.rank, tv = e.tv, known = e.known,
						nextPrice = productRec and PriceNum(productRec.p2) or nil })
					local oppTrusted = cons.trusted == true and cons.lowConfidence ~= true
						and (cons.daily or 0) > 0
					local missingNames = {}
					for _, item in ipairs(missing) do
						missingNames[#missingNames + 1] = ("%s×%s"):format(item.name, tostring(item.need))
					end
					local craftOps = stockDoable and math.max(0, craftable or 0) or 0
					local batch = stockDoable and math.max(1, craftable or 0) or 1
					local costBasis = usedInv and (usedMarket and "按现有库存成本 + 补料市价" or "按现有库存成本")
						or "按市价"
					local item = {
						itemID = r.item, name = r.name or r.recipe, recipe = r.recipe, prof = r.sk,
						profName = r.prof, sp = r.sp, known = e.known,
						confidence = oppTrusted and "trusted" or "trial",
						trusted = oppTrusted, lowConfidence = not oppTrusted,
						price = productPrice, priceQuality = productQuality,
						priceAgeText = productQuality and productQuality.ageText or e.priceAgeText,
						priceSourceLabel = productQuality and productQuality.sourceLabel or e.priceSourceLabel,
						priceState = productQuality and productQuality.state or e.priceState,
						unitCost = unitCost, unitProfit = unitProfit,
						marketReplacementCost = marketKnown and (marketCost / outCount) or nil,
						outCount = outCount, batch = batch, batchUnits = batch * outCount,
						batchProfit = unitProfit * batch * outCount,
						stockDoable = stockDoable, craftable = craftOps * outCount, craftOps = craftOps,
						missing = missing, untracked = untracked,
						focusItemID = (#missing > 0 and missing[1].itemID) or trackedFocusItemID or r.item,
						missingText = #missingNames > 0 and ("缺料：" .. table.concat(missingNames, "、")) or nil,
						untrackedText = #untracked > 0 and ("未跟踪：" .. table.concat(untracked, "、")) or nil,
						costBasis = costBasis, costNote = costBasis,
						consDaily = cons.daily, reason = cons.reason,
					}
					if oppTrusted then
						trusted[#trusted + 1] = item
					elseif (cons.trial or 0) > 0 then
						trial[#trial + 1] = item
					end
				end
			end
		end
	end
	local function order(a, b)
		if a.stockDoable ~= b.stockDoable then return a.stockDoable == true end
		if math.abs(a.unitProfit - b.unitProfit) > 1e-9 then return a.unitProfit > b.unitProfit end
		if math.abs(a.batchProfit - b.batchProfit) > 1e-9 then return a.batchProfit > b.batchProfit end
		if a.itemID == b.itemID then return tostring(a.recipe or "") < tostring(b.recipe or "") end
		return (a.itemID or 0) < (b.itemID or 0)
	end
	table.sort(trusted, order)
	table.sort(trial, order)
	local selected = {}
	for _, item in ipairs(trusted) do
		if #selected >= maxCount then break end
		selected[#selected + 1] = item
	end
	local trustedCount = #selected
	for _, item in ipairs(trial) do
		if #selected >= maxCount then break end
		selected[#selected + 1] = item
	end
	result.items = selected
	result.count = #selected
	result.empty = #selected == 0
	result.trustedCount = trustedCount
	result.trialCount = #selected - trustedCount
	if result.empty then
		local usable, priced = result.freshCount, tonumber(counts.priced) or 0
		local reason
		if usable == 0 then
			if result.outlierCount > 0 and result.staleCount == 0 then reason = "outlier"
			elseif result.staleCount > 0 or priced > 0 then reason = "stale"
			else reason = "missing" end
		elseif reasonCounts.stale > 0 and reasonCounts.missing == 0 then reason = "stale"
		elseif reasonCounts.outlier > 0 and reasonCounts.missing == 0 then reason = "outlier"
		elseif reasonCounts.missing > 0 then reason = "missing"
		else reason = "none" end
		result.reason = reason
		local stamp = meta.snapshotText and ("（快照时间 " .. tostring(meta.snapshotText) .. "）") or ""
		if reason == "stale" then
			result.message = ("行情是 %s 的快照%s，先开拍卖行刷新行情"):format(result.snapshotAgeText, stamp)
		elseif reason == "outlier" then
			result.message = ("当前只有异常价%s，先开拍卖行刷新行情"):format(stamp)
		elseif reason == "missing" then
			result.message = ("缺价或行情不可用%s，先开拍卖行刷新行情"):format(stamp)
		else
			result.message = ("当前没有扣 5%% 手续费后仍盈利的新鲜可信机会%s"):format(stamp)
		end
	end
	return result
end

-- 手续费固定 5%；本金按铜保存，折扣和最低垫留在用户 DB，不写回生成数据。
function ns.GetVendorSettings()
	local db = GetDB()
	local s = db.vendorSettings
	if type(s) ~= "table" then s = {}; db.vendorSettings = s end
	if type(s.capital) ~= "number" or s.capital <= 0 then s.capital = 10000000 end
	if type(s.discount) ~= "number" or s.discount <= 0 or s.discount > 1 then s.discount = 0.81 end
	if type(s.minMargin) ~= "number" or s.minMargin < 0 or s.minMargin > 1e9 then s.minMargin = 5 end
	s.fee = 0.05
	return s
end

local function EvalVendors(pm, settings, ah)
	EnsureData()
	ah = NormalizeAH(ah) or NormalizeAH(pm and pm.ah) or GetSelectedAH()
	if pm and pm.ah and pm.ah ~= ah then return { ah = ah, rows = {}, byItem = {}, summary = {} } end
	local rows, byItem = {}, {}
	local sum = { doable = 0, daily = 0, occupied = 0, capacity = 0,
		dailyGroups = 0, total = 0, measured = 0, target = 10000000, gap = 10000000 }
	for _, vendor in ipairs(cache.vendorCatalog or {}) do
		local mi = MarketItem(vendor.item, ah) or {}
		local rec = pm[vendor.item]
		local price = rec and rec.p or 0
		local qty = rec and rec.q or 0
		if qty <= 0 then qty = tonumber(mi.qty) or 0 end
		local input = {
			original = vendor.original, measured = vendor.price, discount = settings.discount,
			fee = settings.fee, price = price, qty = qty, stack = vendor.stack,
			capital = settings.capital, minMargin = settings.minMargin,
			guguPrice = (tonumber(mi.p) or 0) > 0 and mi.p or price,
			tv = mi.tv, rank = mi.tr, available = vendor.available, limited = vendor.limited,
			nextPrice = rec and rec.p2,
		}
		local e = ns.CalculateVendor(input)
		e.ah = ah
		for _, key in ipairs({ "name", "item", "q", "icon", "stack", "sell", "original",
			"rawPrice", "buyStack", "vendor", "observedAt" }) do e[key] = vendor[key] end
		e.available = vendor.available
		e.limited = vendor.limited == true
		e.source = vendor.source
		e.measured = vendor.price
		e.priceSource = rec and rec.src or "none"
		local quality = rec and (rec.quality or PriceQuality(rec)) or PriceQuality(nil)
		e.priceQuality = quality
		e.priceFresh = quality.fresh == true
		e.priceStale = quality.stale == true
		e.priceOutlier = quality.outlier == true
		e.priceUsable = quality.usable == true
		e.priceAgeText = quality.ageText
		e.priceNote = quality.sourceLabel
		e.secondPrice = rec and rec.p2
		e.rank = tonumber(mi.tr) or 0
		-- 0.25.0：旧价/异常价不生成可做/日利/首批机会，只保留参考展示。
		if not quality.usable then
			e.risk = "red"
			e.daily, e.dailyProfit, e.conservativeDaily = nil, nil, nil
			e.trialGroups, e.trialItems, e.trialCost = 0, 0, 0
			e.lowConfidence = true
			e.reason = quality.state == "outlier" and "异常价，不生成机会"
				or quality.state == "stale" and "旧价，不生成机会" or "缺价"
		end
		if e.source == "measured" then sum.measured = sum.measured + 1 end
		if e.risk ~= "red" and e.trialGroups > 0 then sum.doable = sum.doable + 1 end
		if e.risk ~= "red" and e.daily then sum.daily = sum.daily + e.daily end
		if e.risk ~= "red" and e.trialCost > 0 then sum.occupied = sum.occupied + e.trialCost end
		sum.capacity = sum.capacity + (tonumber(e.capacity) or 0)
		sum.dailyGroups = sum.dailyGroups + (tonumber(e.dailyGroups) or 0)
		sum.total = sum.total + 1
		rows[#rows + 1] = e
		byItem[e.item] = e
	end
	sum.count = sum.doable
	sum.cost = sum.occupied
	sum.groups = sum.dailyGroups
	sum.gap = math.max(0, 10000000 - sum.daily)
	return { ah = ah, rows = rows, summary = sum, byItem = byItem }
end

function ns.GetVendorEval(pm, settings, ah)
	ah = NormalizeAH(ah) or NormalizeAH(pm and pm.ah) or GetSelectedAH()
	pm = pm or GetPriceMap(ah)
	settings = settings or ns.GetVendorSettings()
	local key = table.concat({ ah, tonumber(settings.capital) or 10000000, tonumber(settings.discount) or 0.81,
		tonumber(settings.fee) or 0.05, tonumber(settings.minMargin) or 5 }, ":")
	if cache.vendorEvalMap ~= pm or cache.vendorEvalKey ~= key or cache.vendorEvalAH ~= ah or not cache.vendorEval then
		cache.vendorEval = EvalVendors(pm, settings, ah)
		cache.vendorEvalMap = pm
		cache.vendorEvalKey = key
		cache.vendorEvalAH = ah
	end
	return cache.vendorEval
end
ns.EvalVendors = EvalVendors

local function RowSource(e, now)
	if e.bad then return "无价", "gg" end
	local pq = e.priceQuality
	if pq then
		if pq.state == "outlier" then return pq.sourceLabel, "old" end
		if pq.state == "stale" then return pq.sourceLabel, "old" end
		if pq.state == "missing" then return "缺价", "gg" end
		if pq.state == "fresh" then return pq.sourceLabel, "fresh" end
	end
	if e.live >= e.total then
		local age = now - (e.ts or now)
		return AgeShort(age), age <= 300 and "fresh" or (age <= 3600 and "ok" or "old")
	elseif e.absent >= e.total then
		return "无挂单", "absent"
	elseif e.live > 0 or e.absent > 0 then
		return "部分", "part"
	end
	if e.gg > 0 then return "咕咕", "gg" end
	return "缺价", "gg"
end

local SRC_COLOR = {
	fresh = GREEN,
	ok = SOFT,
	old = GREY,
	part = GOLD,
	absent = ORANGE,
	gg = { 0.62, 0.62, 0.62 },
}

local function TrendCellText(tr)
	if not tr or not tr.prev then return "—" end
	local lp = tr.latest.p or 0
	local pstr, pcol
	if lp <= 0 then
		pstr, pcol = "价无", GREY
	elseif tr.priceChg == nil then
		pstr, pcol = "价新", GOLD
	else
		pstr = "价" .. ShortPct(tr.priceChg)
		pcol = tr.priceChg > 0 and GREEN or (tr.priceChg < 0 and RED or GREY)
	end
	local qstr, qcol
	if tr.qtyChg == nil then
		if (tr.prev.q or 0) == 0 and (tr.latest.q or 0) > 0 then
			qstr, qcol = "量新", SOFT
		elseif (tr.latest.q or 0) == 0 and (tr.prev.q or 0) == 0 then
			qstr, qcol = "量0", GREY
		else
			qstr, qcol = "量—", GREY
		end
	else
		qstr = "量" .. ShortPct(tr.qtyChg)
		qcol = tr.qtyChg < 0 and SOFT or (tr.qtyChg > 0 and ORANGE or GREY)
	end
	return ColorHex(pcol) .. pstr .. "|r " .. ColorHex(qcol) .. qstr .. "|r"
end

-- ============================ 视图状态 ============================
ns.view = ns.view or { prof = nil, sort = "profit", desc = true, onlyProfit = false, onlyActive = false,
	onlyTrial = false, onlyMine = false, page = 1 }
-- 0.9.6 起表格列改排保守日利；旧视图若还记着 potential（乐观日利潜）就迁到新列。
if ns.view.sort == "potential" then ns.view.sort = "consDaily" end
ns.view.onlyTrial = ns.view.onlyTrial == true

local function Filtered(ev)
	local view = ns.view
	if view.prof ~= "_all" and not cache.bySk[view.prof] then
		view.prof = cache.profs[1] and cache.profs[1].sk or nil
	end
	local rows, all = {}, {}
	for _, e in ipairs(ev) do
		if view.prof == "_all" or e.r.sk == view.prof then
			all[#all + 1] = e
			if ((not view.onlyProfit) or ((e.profit or -1) > 0))
				and ((not view.onlyActive) or ((e.rank or 0) >= ACTIVE_RANK))
				and ((not view.onlyTrial) or ((e.trial or 0) > 0))
				and ((not view.onlyMine) or e.known) then
				rows[#rows + 1] = e
			end
		end
	end
	local key = view.sort
	local desc = view.desc
	table.sort(rows, function(a, b)
		local av, bv
		if key == "name" then
			av, bv = tostring(a.r.name or ""), tostring(b.r.name or "")
		else
			av, bv = tonumber(a[key]), tonumber(b[key])
			if av == nil then av = -1e15 end
			if bv == nil then bv = -1e15 end
		end
		if av == bv then
			return (tonumber(a.profit) or -1e18) > (tonumber(b.profit) or -1e18)
		end
		if desc then return av > bv end
		return av < bv
	end)
	return rows, all
end

local MODE_ALIAS = { pick = "craft", stock = "inventory", produce = "produce", sales = "business",
	home = "today", review = "review", today = "today" }
local MODE_VALID = { craft = true, vendor = true, inventory = true, business = true,
	today = true, produce = true, review = true }
ns.mode = MODE_VALID[ns.mode] and ns.mode or "today"
ns.pickTab = ns.mode == "vendor" and "vendor" or "craft"
ns.vendorView = ns.vendorView or {
	sort = "consDaily", desc = true, page = 1,
	onlyDoable = false, onlyActive = false, onlyMeasuredUnlimited = false, onlyManageable = false,
}

function ns.FilteredVendors()
	local view = ns.vendorView
	local rows = {}
	for _, e in ipairs(ns.GetVendorEval().rows) do
		if ((not view.onlyDoable) or (e.risk ~= "red" and e.trialGroups > 0))
			and ((not view.onlyActive) or e.rank >= ACTIVE_RANK)
			and ((not view.onlyMeasuredUnlimited) or (e.source == "measured" and not e.limited))
			and ((not view.onlyManageable) or (e.units ~= nil and e.dailyGroups <= 100)) then
			rows[#rows + 1] = e
		end
	end
	local sortKey = { consDaily = "daily", padding = "padding", roi = "roi", profit = "profit",
		units = "units", name = "name", cost = "cost", price = "price" }
	local key, desc = sortKey[view.sort] or "daily", view.desc
	table.sort(rows, function(a, b)
		local av, bv
		if key == "name" then
			av, bv = tostring(a.name or ""), tostring(b.name or "")
		else
			av, bv = tonumber(a[key]) or -1e15, tonumber(b[key]) or -1e15
		end
		if av == bv then return a.item < b.item end
		if desc then return av > bv end
		return av < bv
	end)
	return rows
end

-- ============================ 窗口 ============================
local ROWS_PER_PAGE = 15
-- 0.24.0 制造表 8 个决策列：物品|成本|售价|利润|利润率|在售|活跃|保守日利；趋势/价源/公式进悬停卡。
local CRAFT_FIELDS = { "name", "cost", "price", "profit", "roi", "qty", "active", "consDaily" }
local CRAFT_FIELD = {}
for _, key in ipairs(CRAFT_FIELDS) do CRAFT_FIELD[key] = true end
local COL = { name = 14, cost = 156, price = 272, profit = 388, roi = 514, qty = 588, active = 650,
	consDaily = 800, trend = 990, src = 990 }
local COL_W = { name = 130, cost = 108, price = 108, profit = 118, roi = 66, qty = 54, active = 140,
	consDaily = 190, trend = 60 }
local HEADER_Y = -116
local ROW_START_Y = -138
local ROW_PITCH = 23
-- 商人页复用相同行/格，只有分组含义改变；位置在同一列内不重叠。
local VENDOR_COL = { name = 14, cost = 134, price = 262, profit = 390, padding = 518,
	units = 686, consDaily = 814, batch = 930 }
local VENDOR_W = { name = 112, cost = 120, price = 120, profit = 120, padding = 160,
	units = 120, consDaily = 108, batch = 68 }
local VENDOR_FIELDS = { name = "name", cost = "cost", price = "price", profit = "profit",
	padding = "qty", units = "trend", consDaily = "active", batch = "consDaily" }

-- ============================ 悬停卡片（重点分块 + 表格化，防溢出） ============================
local CARD_W = 480
local CARD_PAD = 16
local CARD_INNER = CARD_W - 2 * CARD_PAD
local CARD_VER = "0.9.6"
local C_DIM = { 0.64, 0.67, 0.72 }
local C_TEXT = { 0.92, 0.94, 0.96 }
local C_HEAD = { 0.98, 0.95, 0.86 }
local C_WHITE = { 0.98, 0.98, 0.98 }
local C_FAINT = { 0.52, 0.55, 0.60 }
local C_FOOT = { 0.44, 0.47, 0.52 }

local function SetFS(fs, font)
	fs:SetFont(font.file, font.size, font.flags)
end

local function EnsureCard()
	local c = ns.card
	if c and c._cardVer == CARD_VER then return c end
	if c then c:Hide() end
	c = _G.WuxianCraftCardV5
	if c and c._cardVer == CARD_VER then
		ns.card = c
		if c.measure then c.measure:SetAlpha(0) end
		return c
	end
	c = CreateFrame("Frame", "WuxianCraftCardV5", UIParent)
	c._cardVer = CARD_VER
	ns.card = c
	c:SetSize(CARD_W, 260)
	c:SetFrameStrata("TOOLTIP")
	c:SetFrameLevel(100)
	c:EnableMouse(false)
	c:SetClampedToScreen(true)
	c:Hide()
	local bg = c:CreateTexture(nil, "BACKGROUND")
	bg:SetAllPoints()
	bg:SetColorTexture(0.035, 0.04, 0.055, 0.97)
	local hdr = c:CreateTexture(nil, "BACKGROUND", nil, 1)
	hdr:SetPoint("TOPLEFT", c, "TOPLEFT")
	hdr:SetPoint("TOPRIGHT", c, "TOPRIGHT")
	hdr:SetHeight(36)
	hdr:SetColorTexture(1, 1, 1, 0.035)
	local bc = { 0.66, 0.54, 0.30, 0.95 }
	local function btex()
		local t = c:CreateTexture(nil, "BORDER")
		t:SetColorTexture(bc[1], bc[2], bc[3], bc[4])
		return t
	end
	local t1 = btex(); t1:SetPoint("TOPLEFT", c, "TOPLEFT"); t1:SetPoint("TOPRIGHT", c, "TOPRIGHT"); t1:SetHeight(2)
	local t2 = btex(); t2:SetPoint("BOTTOMLEFT", c, "BOTTOMLEFT"); t2:SetPoint("BOTTOMRIGHT", c, "BOTTOMRIGHT"); t2:SetHeight(1)
	local t3 = btex(); t3:SetPoint("TOPLEFT", c, "TOPLEFT"); t3:SetPoint("BOTTOMLEFT", c, "BOTTOMLEFT"); t3:SetWidth(1)
	local t4 = btex(); t4:SetPoint("TOPRIGHT", c, "TOPRIGHT"); t4:SetPoint("BOTTOMRIGHT", c, "BOTTOMRIGHT"); t4:SetWidth(1)
	c.title = c:CreateFontString(nil, "OVERLAY")
	c.title:SetPoint("TOPLEFT", c, "TOPLEFT", CARD_PAD, -10)
	c.title:SetJustifyH("LEFT")
	c.title:SetWordWrap(false)
	c.badges = c:CreateFontString(nil, "OVERLAY")
	c.badges:SetPoint("TOPRIGHT", c, "TOPRIGHT", -CARD_PAD, -15)
	c.badges:SetJustifyH("RIGHT")
	c.badges:SetWordWrap(false)
	c.foot = c:CreateFontString(nil, "OVERLAY")
	c.foot:SetPoint("TOPLEFT", c, "TOPLEFT", CARD_PAD, -10)
	c.foot:SetWidth(CARD_INNER)
	c.foot:SetJustifyH("LEFT")
	c.foot:SetWordWrap(true)
	c.foot:SetTextColor(C_FOOT[1], C_FOOT[2], C_FOOT[3])
	c.measure = c:CreateFontString(nil, "OVERLAY")
	c.measure:SetPoint("TOPLEFT", c, "TOPLEFT", 0, 0)
	c.measure:SetAlpha(0)
	c.measure:Show()
	-- 字号层级：标题 19 / 大数字 26 / 小节 13 / 正文 12 / 小字 11 / 脚注 10
	local function spec(fontObj, size, flags)
		c.measure:SetFontObject(fontObj)
		local file, _, fl = c.measure:GetFont()
		return { file = file, size = size, flags = flags or fl or "" }
	end
	c.fonts = {
		title = spec(GameFontNormalLarge, 19),
		huge = spec(GameFontNormalHuge, 26),
		head = spec(GameFontNormal, 13),
		body = spec(GameFontNormalSmall, 12),
		small = spec(GameFontNormalSmall, 11),
		foot = spec(GameFontNormalSmall, 10),
	}
	SetFS(c.title, c.fonts.title)
	SetFS(c.badges, c.fonts.small)
	c.badges:SetTextColor(0.9, 0.9, 0.9)
	SetFS(c.foot, c.fonts.foot)
	-- measure 用于测宽，必须不可见：SetFontObject 会把 SetAlpha 重置成 1，所以字号设完后再隐藏一次
	c.measure:SetAlpha(0)
	c.foot:SetText("咕咕活跃/成交额为外部统计（非实时）。乐观上限=利润×咕咕日成交；保守日利=保守利润×min(日成交×10%，在售×25%)×min(1，活跃/90)。保守售价取次低价让5%（有实际观测时）或最低价让5%，再扣5%手续费；库存天<0.2、缺数据、无挂单、不盈利时不估；试单最多3件。未计押金/上架费。")
	c.texts, c.bars, c.seps, c.sparks, c.tiles, c.ticks, c.stripes = {}, {}, {}, {}, {}, {}, {}
	return c
end

function ns.HideRowCard()
	if ns.card then ns.card:Hide() end
end

-- 把文字截到 maxW 像素内（按 UTF-8 字符边界，尾部加 …）
local function Fits(c, font, text, maxW)
	text = text or ""
	if maxW <= 0 then return "" end
	local m = c.measure
	SetFS(m, font)
	m:SetText(text)
	if (m:GetStringWidth() or 0) <= maxW then return text end
	local bounds = {}
	local i, n = 1, #text
	while i <= n do
		bounds[#bounds + 1] = i
		local b = string.byte(text, i)
		local step = 1
		if b then
			if b >= 240 then step = 4
			elseif b >= 224 then step = 3
			elseif b >= 192 then step = 2 end
		end
		i = i + step
	end
	local lo, hi, best = 1, #bounds, 0
	while lo <= hi do
		local mid = math.floor((lo + hi) / 2)
		m:SetText(string.sub(text, 1, bounds[mid] - 1) .. "…")
		if (m:GetStringWidth() or 0) <= maxW then
			best = mid
			lo = mid + 1
		else
			hi = mid - 1
		end
	end
	if best <= 0 then return "…" end
	return string.sub(text, 1, bounds[best] - 1) .. "…"
end

local function cardSourceColor(rec, now)
	if not rec then return RED end
	local q = rec.quality or PriceQuality(rec, now)
	if q.state == "missing" then return RED end
	if q.state == "outlier" or q.state == "stale" then return ORANGE end
	if rec.src == "ah" then return GREEN end
	if rec.src == "scan" then return q.age and q.age <= 300 and GREEN or SOFT end
	if rec.src == "scan0" then return ORANGE end
	return { 0.62, 0.62, 0.62 }
end

local function cardPriceShort(rec, now)
	if not rec then return "缺价" end
	local q = rec.quality or PriceQuality(rec, now)
	if q.state == "missing" then return "缺价" end
	if q.state == "outlier" then return "异常价" end
	if q.state == "stale" then return "旧价" .. q.shortAge end
	if rec.src == "ah" then return "搜索" .. q.shortAge end
	if rec.src == "scan" then return "扫描" .. q.shortAge end
	if rec.src == "scan0" then return "无挂·咕咕" end
	return "咕咕"
end

local function CompactDateTime(t)
	if type(t) ~= "number" or type(date) ~= "function" then return nil end
	local ok, text = pcall(date, "%m-%d %H:%M", t)
	return ok and text or nil
end

-- 0.25.0 选品悬停的历史/库存洞察：只在悬停时懒计算，不进冷启动/表格渲染。
function ns.CraftInsight(itemID, rec, eval)
	itemID = PriceNum(itemID)
	if not itemID then return nil end
	local out = { craftable = 0, missing = {}, untracked = {}, trackedCount = 0 }
	local inventory = ns.GetInventoryReadOnlyReport and ns.GetInventoryReadOnlyReport({ skipChain = true }) or nil
	local byID = {}
	for _, row in ipairs(type(inventory) == "table" and inventory.items or {}) do
		local id = PriceNum(row.itemID)
		if id then byID[id] = row end
	end
	local recipe = rec and rec.reags and rec or (eval and eval.r) or nil
	if recipe and type(recipe.reags) == "table" then
		local craftable
		for _, reagent in ipairs(recipe.reags) do
			local id, qty = PriceNum(reagent[1]), math.max(1, PriceNum(reagent[2]) or 1)
			local row = byID[id]
			if row then
				out.trackedCount = out.trackedCount + 1
				local have = PriceNum(row.physical)
				if have == nil then have = PriceNum(row.ledger) or 0 end
				have = math.max(0, have)
				local per = math.floor(have / qty)
				if craftable == nil or per < craftable then craftable = per end
				if have < qty then
					out.missing[#out.missing + 1] = { itemID = id, name = row.name or ItemName(id),
						need = qty - have, have = have, tracked = true }
				end
			else
				craftable = 0
				out.untracked[#out.untracked + 1] = { itemID = id, name = ItemName(id) }
				out.missing[#out.missing + 1] = { itemID = id, name = ItemName(id), need = qty, have = 0, tracked = false }
			end
		end
		out.craftOps = craftable or 0
		out.craftable = (craftable or 0) * math.max(1, PriceNum(recipe.out) or 1)
	end
	local production = ns.GetProductionReadOnlyReport and ns.GetProductionReadOnlyReport() or nil
	for _, run in ipairs(type(production) == "table" and production.runs or {}) do
		if PriceNum(run.itemID) == itemID then
			local t = PriceNum(run.time) or 0
			if not out.latestRun or t >= (PriceNum(out.latestRun.time) or 0) then out.latestRun = run end
			if run.costComplete == true and PriceNum(run.unitCost) and
				(not out.latestCompleteRun or t >= (PriceNum(out.latestCompleteRun.time) or 0)) then
				out.latestCompleteRun = run
			end
		end
	end
	local business = ns.GetBusinessReadOnlyReport and ns.GetBusinessReadOnlyReport() or nil
	for _, sale in ipairs(type(business) == "table" and business.sales or {}) do
		if PriceNum(sale.itemID) == itemID then
			local t = PriceNum(sale.time) or 0
			if not out.lastSale or t >= (PriceNum(out.lastSale.time) or 0) then out.lastSale = sale end
		end
	end
	local now = type(time) == "function" and time() or 0
	out.latestRunAgeText = out.latestRun and PriceAgeText(math.max(0, now - (PriceNum(out.latestRun.time) or now))) or nil
	out.latestRunDateText = out.latestRun and CompactDateTime(PriceNum(out.latestRun.time)) or nil
	out.latestCompleteRunAgeText = out.latestCompleteRun and PriceAgeText(math.max(0, now - (PriceNum(out.latestCompleteRun.time) or now))) or nil
	out.latestCompleteRunDateText = out.latestCompleteRun and CompactDateTime(PriceNum(out.latestCompleteRun.time)) or nil
	out.lastSaleAgeText = out.lastSale and PriceAgeText(math.max(0, now - (PriceNum(out.lastSale.time) or now))) or nil
	out.lastSaleDateText = out.lastSale and CompactDateTime(PriceNum(out.lastSale.time)) or nil
	local price = PriceNum(rec and rec.p) or (eval and PriceNum(eval.price)) or 0
	local data = rawget(_G, "WuxianCraftData") or {}
	local fee = PriceNum(data.feeRate) or 0.05
	out.netPrice = price > 0 and price * (1 - fee) or nil
	if out.latestCompleteRun and out.netPrice and PriceNum(out.latestCompleteRun.unitCost)
		and out.latestCompleteRun.unitCost > out.netPrice + 1e-9 then
		out.warnCost = true
	end
	if out.lastSale and out.lastSale.costComplete == true and out.lastSale.profit ~= nil
		and PriceNum(out.lastSale.profit) and out.lastSale.profit < 0 then
		out.warnLoss = true
	end
	return out
end

function ns.ShowRowTooltip(row, e, pm)
	if not e then return end
	if e.inventoryItem and ns.Inventory and ns.Inventory.EnsureChainFields then
		e = ns.Inventory.EnsureChainFields(e, pm) or e
	end
	local c = EnsureCard()
	local r = e.r
	local now = time()
	local fonts = c.fonts
	c._ti, c._bi, c._si, c._spi, c._tli, c._tki, c._sti = 0, 0, 0, 0, 0, 0, 0
	local y = -38
	if not c.craftFootText then c.craftFootText = c.foot:GetText() end
	c.foot:SetText(c.craftFootText)

	-- 放一段限定宽度的文字（超出自动截断加 …）
	local function T(x, yy, w, font, col, text, align)
		c._ti = c._ti + 1
		local o = c.texts[c._ti]
		if not o then
			o = { fs = c:CreateFontString(nil, "OVERLAY") }
			c.texts[c._ti] = o
		end
		local fs = o.fs
		fs:Show()
		SetFS(fs, font)
		fs:ClearAllPoints()
		fs:SetPoint("TOPLEFT", c, "TOPLEFT", x, yy)
		fs:SetWidth(w)
		fs:SetWordWrap(false)
		fs:SetJustifyH(align or "LEFT")
		fs:SetTextColor(col[1], col[2], col[3])
		fs:SetText(Fits(c, font, text or "", w))
		return fs
	end

	-- 长名称完整显示：按真实字体测宽自动换行，避免悬停卡里仍被省略号截断。
	local function FullLines(text, col)
		text = tostring(text or "")
		if text == "" then return end
		local m = c.measure
		SetFS(m, fonts.body)
		local lines, start, i = {}, 1, 1
		local n = #text
		while i <= n do
			local b = string.byte(text, i)
			local step = 1
			if b then
				if b >= 240 then step = 4 elseif b >= 224 then step = 3 elseif b >= 192 then step = 2 end
			end
			local nextI = i + step
			m:SetText(string.sub(text, start, nextI - 1))
			if (m:GetStringWidth() or 0) > CARD_INNER and i > start then
				lines[#lines + 1] = string.sub(text, start, i - 1)
				start = i
			end
			i = nextI
		end
		if start <= n then lines[#lines + 1] = string.sub(text, start) end
		for _, lineText in ipairs(lines) do
			T(CARD_PAD, y, CARD_INNER, fonts.body, col or C_TEXT, lineText)
			y = y - 18
		end
	end

	local function sep(yy, a)
		c._si = c._si + 1
		local t = c.seps[c._si]
		if not t then t = c:CreateTexture(nil, "ARTWORK"); c.seps[c._si] = t end
		t:Show(); t:ClearAllPoints()
		t:SetPoint("TOPLEFT", c, "TOPLEFT", CARD_PAD - 4, yy)
		t:SetSize(CARD_INNER + 8, 1)
		t:SetColorTexture(1, 1, 1, a or 0.10)
	end

	-- 小节标题：细分隔线 + 金色竖标 + 亮色标题（可带右侧小字）
	local function section(title, rightTxt)
		sep(y, 0.10)
		y = y - 11
		c._tki = c._tki + 1
		local tk = c.ticks[c._tki]
		if not tk then tk = c:CreateTexture(nil, "ARTWORK"); c.ticks[c._tki] = tk end
		tk:Show(); tk:ClearAllPoints()
		tk:SetPoint("TOPLEFT", c, "TOPLEFT", CARD_PAD, y - 3)
		tk:SetSize(3, 14)
		tk:SetColorTexture(0.86, 0.72, 0.36, 0.95)
		T(CARD_PAD + 9, y - 3, CARD_INNER - 9, fonts.head, C_HEAD, title)
		if rightTxt then
			T(CARD_PAD + 9, y - 4, CARD_INNER - 9, fonts.small, C_FAINT, rightTxt, "RIGHT")
		end
		y = y - 24
	end

	local function tile(x, yy, w, h, accent)
		c._tli = c._tli + 1
		local t = c.tiles[c._tli]
		if not t then
			t = { bg = c:CreateTexture(nil, "ARTWORK"), accent = c:CreateTexture(nil, "ARTWORK") }
			c.tiles[c._tli] = t
		end
		t.bg:Show(); t.bg:ClearAllPoints(); t.bg:SetPoint("TOPLEFT", c, "TOPLEFT", x, yy)
		t.bg:SetSize(w, h); t.bg:SetColorTexture(1, 1, 1, 0.05)
		t.accent:Show(); t.accent:ClearAllPoints(); t.accent:SetPoint("TOPLEFT", c, "TOPLEFT", x, yy)
		t.accent:SetSize(w, 2); t.accent:SetColorTexture(accent[1], accent[2], accent[3], 0.92)
	end

	local function bar(yy, lbl, frac, col, valStr, valCol, labelWidth, valueWidth)
		labelWidth = labelWidth or 52
		valueWidth = valueWidth or 88
		c._bi = c._bi + 1
		local b = c.bars[c._bi]
		if not b then
			b = { track = c:CreateTexture(nil, "ARTWORK"), fill = c:CreateTexture(nil, "ARTWORK"),
				lbl = c:CreateFontString(nil, "OVERLAY"), val = c:CreateFontString(nil, "OVERLAY") }
			b.lbl:SetWordWrap(false)
			b.val:SetWordWrap(false)
			b.val:SetJustifyH("RIGHT")
			c.bars[c._bi] = b
		end
		b.lbl:Show(); b.lbl:ClearAllPoints(); b.lbl:SetPoint("TOPLEFT", c, "TOPLEFT", CARD_PAD, yy)
		b.lbl:SetWidth(labelWidth)
		SetFS(b.lbl, fonts.small)
		b.lbl:SetText(Fits(c, fonts.small, lbl or "", labelWidth)); b.lbl:SetTextColor(C_DIM[1], C_DIM[2], C_DIM[3])
		local tx, tw = CARD_PAD + labelWidth, CARD_INNER - labelWidth - valueWidth - 8
		b.track:Show(); b.track:ClearAllPoints(); b.track:SetPoint("TOPLEFT", c, "TOPLEFT", tx, yy - 4)
		b.track:SetSize(tw, 8); b.track:SetColorTexture(1, 1, 1, 0.09)
		b._indeterminate = frac == nil
		if frac == nil then
			-- 未观测不是 0%：用整条浅灰填充表示不可判定，数值栏仍由调用方显示“—/未知”。
			b.fill:Show(); b.fill:ClearAllPoints(); b.fill:SetPoint("TOPLEFT", c, "TOPLEFT", tx, yy - 4)
			b.fill:SetSize(tw, 8); b.fill:SetColorTexture(C_DIM[1], C_DIM[2], C_DIM[3], 0.18)
			b.track:SetColorTexture(1, 1, 1, 0.04)
		else
			local fw = math.max(0, math.min(1, frac)) * tw
			if fw > 0.5 then
				b.fill:Show(); b.fill:ClearAllPoints(); b.fill:SetPoint("TOPLEFT", c, "TOPLEFT", tx, yy - 4)
				b.fill:SetSize(fw, 8); b.fill:SetColorTexture(col[1], col[2], col[3], 0.95)
			else
				b.fill:Hide()
			end
		end
		b.val:Show(); b.val:ClearAllPoints(); b.val:SetPoint("TOPRIGHT", c, "TOPRIGHT", -CARD_PAD, yy)
		SetFS(b.val, fonts.body)
		b.val:SetWidth(valueWidth); b.val:SetJustifyH("RIGHT")
		b.val:SetText(Fits(c, fonts.body, valStr or "", valueWidth))
		b.val:SetTextColor(valCol[1], valCol[2], valCol[3])
	end

	local function sparkRow(getter, rowY, hist, upCol, downCol)
		local n = #hist
		local minV, maxV
		for i = 1, n do
			local v = getter(hist[i])
			if v and v > 0 then
				if not minV or v < minV then minV = v end
				if not maxV or v > maxV then maxV = v end
			end
		end
		local x0, bw, gap, hmax = 40, 11, 3, 13
		local baseline = rowY - 16
		local prevV
		for i = 1, n do
			c._spi = c._spi + 1
			local t = c.sparks[c._spi]
			if not t then t = c:CreateTexture(nil, "ARTWORK"); c.sparks[c._spi] = t end
			local v = getter(hist[i])
			t:Show(); t:ClearAllPoints()
			local bx = x0 + (i - 1) * (bw + gap)
			if not v or v <= 0 then
				t:SetPoint("TOPLEFT", c, "TOPLEFT", bx, baseline + 2)
				t:SetSize(bw, 2); t:SetColorTexture(0.62, 0.29, 0.29, 0.9)
			else
				local frac = (maxV and maxV > minV) and ((v - minV) / (maxV - minV)) or 0.5
				local h = 3 + frac * (hmax - 3)
				local col = GREY
				if prevV and prevV > 0 then
					if v > prevV then col = upCol elseif v < prevV then col = downCol end
				end
				t:SetPoint("TOPLEFT", c, "TOPLEFT", bx, baseline + h)
				t:SetSize(bw, h)
				t:SetColorTexture(col[1], col[2], col[3], i == n and 1.0 or 0.62)
			end
			prevV = v
		end
	end

	if e.sale then
		-- 成交流水悬停卡：只读展示全部原始字段与口径，不搜索、不交易、不写库。
		local sale = e.sale
		local num = FiniteNumber
		local function money(v)
			v = num(v)
			return v ~= nil and MoneyStr(v) or "—"
		end
		local function shortMoney(v)
			v = num(v)
			return v ~= nil and ShortMoney(v) or "—"
		end
		local item = nil
		if ns.GetInventoryItem then
			local okItem, value = pcall(ns.GetInventoryItem, sale.itemID)
			if okItem and type(value) == "table" then item = value end
		end
		item = item or {}
		local fullName = item.name or ItemName(sale.itemID)
		local qty = num(sale.quantity) or 0
		local unknown = num(sale.unknownQuantity) or 0
		local complete = sale.costComplete == true
		local coverage = qty > 0 and ((qty - unknown) / qty * 100) or nil
		local sourceLabel = sale.source == "journalator" and "导入" or sale.source == "tsm" and "TSM*" or "手工"
		local badges = { ColorHex(complete and GREEN or ORANGE) .. (complete and "[成本完整]|r" or "[成本未知]|r") }
		badges[#badges + 1] = ColorHex(GREY) .. "[" .. sourceLabel .. "]|r"
		c.badges:SetText(table.concat(badges, " "))
		c.badges:ClearAllPoints(); c.badges:SetPoint("TOPRIGHT", c, "TOPRIGHT", -CARD_PAD, -15)
		local badgeWidth = c.badges:GetStringWidth() or 0
		local titleWidth = math.max(60, CARD_INNER - badgeWidth - 12)
		c.title:SetWidth(titleWidth)
		local titleText = Fits(c, fonts.title, fullName, titleWidth)
		c.title:SetText(titleText)
		c.title:SetTextColor(QualityColor(item.quality or 1))
		if titleText ~= fullName then FullLines(fullName, C_TEXT) end
		local gross, fee, net, knownCOGS, profit = sale.gross, sale.fee, sale.net, sale.knownCOGS, sale.profit
		if gross == nil and net ~= nil and fee ~= nil then gross = (num(net) or 0) + (num(fee) or 0) end
		local function adaptiveMetric(x, yy, width, font, col, full, compact)
			local fs = T(x, yy, width, font, col, full)
			if compact and compact ~= full and fs.GetText and fs:GetText(fs) ~= full then
				fs:SetText(Fits(c, font, compact, width))
			end
			return fs
		end
		local function tileMetric(x, width, label, value, sub, col, valueCompact, subCompact)
			tile(x, y, width, 64, col)
			T(x + 10, y - 8, width - 20, fonts.small, C_DIM, label)
			adaptiveMetric(x + 10, y - 22, width - 20, fonts.huge, col, value, valueCompact)
			adaptiveMetric(x + 10, y - 50, width - 20, fonts.small, col, sub, subCompact)
		end
		local tileW, gap = 142, 10
		local profitColor = complete and ((num(profit) or 0) >= 0 and GREEN or RED) or ORANGE
		tileMetric(CARD_PAD, tileW, "净回款", money(net), "手续费 " .. money(fee), C_TEXT,
			shortMoney(net), "手续费 " .. shortMoney(fee))
		tileMetric(CARD_PAD + tileW + gap, tileW, "已匹配成本", money(knownCOGS),
			"成本覆盖 " .. (coverage and ("%.1f%%"):format(coverage) or "—"), complete and C_TEXT or ORANGE,
			shortMoney(knownCOGS), nil)
		tileMetric(CARD_PAD + 2 * (tileW + gap), CARD_INNER - 2 * (tileW + gap), "实现利润",
			complete and money(profit) or "—", complete and "成本完整" or "成本未知不按0", profitColor,
			complete and shortMoney(profit) or "—", nil)
		y = y - 68

		section("成交明细")
		local function line(label, value, color)
			T(CARD_PAD, y, 104, fonts.small, C_FAINT, label)
			T(CARD_PAD + 108, y, CARD_INNER - 108, fonts.body, color or C_TEXT, value)
			y = y - 18
		end
		local fullTime = "—"
		if sale.time ~= nil then
			local okTime, value = pcall(date, "%Y-%m-%d %H:%M", sale.time)
			if okTime and value then fullTime = tostring(value) end
		end
		line("时间", fullTime)
		line("物品 / 数量", ("#%s × %s"):format(tostring(sale.itemID or "—"), tostring(qty)))
		local function pairLine(label, full, compact, color)
			local lw = 104
			local vx, vw = CARD_PAD + 108, CARD_INNER - 108
			T(CARD_PAD, y, lw, fonts.small, C_FAINT, label)
			local fs = T(vx, y, vw, fonts.body, color or C_TEXT, full)
			if compact and compact ~= full and fs.GetText and fs:GetText(fs) ~= full then
				fs:SetText(Fits(c, fonts.body, compact, vw))
			end
			y = y - 18
		end
		pairLine("总价 / 手续费", money(gross) .. " / " .. money(fee),
			shortMoney(gross) .. " / " .. shortMoney(fee))
		line("净回款", money(net))
		pairLine("已匹配成本", money(knownCOGS) .. (complete and "" or ("（未知 %d 件）"):format(unknown)),
			complete and shortMoney(knownCOGS) or (shortMoney(knownCOGS) .. ("（未知%d件）"):format(unknown)),
			complete and C_TEXT or ORANGE)
		pairLine("实现利润", complete and money(profit) or "—（成本未知）",
			complete and shortMoney(profit) or "—（成本未知）", profitColor)
		if not complete then line("已知利润", money(sale.knownProfit) .. " · 成本未知不按0", ORANGE) end
		line("成本覆盖", coverage and ("%.1f%% · 已知 %d / 共 %d 件"):format(coverage, qty - unknown, qty) or "—")
		local ahName = AH_LABEL[sale.ah] or tostring(sale.ah or "—")
		local ahNote = sale.ahInferred and "（角色阵营推断）" or (sale.ahSource == "character_faction" and "（角色阵营）" or "")
		line("AH / 来源", ahName .. ahNote .. " · " .. sourceLabel)
		line("操作ID", tostring(sale.operationID or "—"))
		local feeShort = sale.feeSource == "tsm_inferred" and "TSM 净额反推"
			or sale.feeSource == "journalator_consignment" and "Journalator 寄售费"
			or sale.feeSource == "actual" and "实际输入"
			or sale.feeSource == "estimated_rate" and ("按费率 %.1f%% 估算"):format((tonumber(sale.feeRate) or 0.05) * 100)
			or tostring(sale.feeSource or "—")
		line("手续费口径", feeShort, sale.source == "tsm" and ORANGE or C_DIM)
		local feeExplain
		if sale.feeSource == "tsm_inferred" or sale.source == "tsm" then
			feeExplain = ("TSM* 推导：手续费按费率 %.1f%% 由 TSM 净额反推%s；AH 按角色阵营推断。")
				:format((tonumber(sale.feeRate) or 0.05) * 100,
					sale.tsmUnitNet ~= nil and ("（TSM 单价净额 " .. money(sale.tsmUnitNet) .. "）") or "")
		elseif sale.feeSource == "journalator_consignment" or sale.source == "journalator" then
			feeExplain = "Journalator 导入：寄售手续费与 AH 取导入证据值。"
		elseif sale.feeSource == "actual" then
			feeExplain = "手续费为记账时输入的实际费。"
		elseif sale.feeSource == "estimated_rate" then
			feeExplain = ("手续费按数据费率 %.1f%% 估算。"):format((tonumber(sale.feeRate) or 0.05) * 100)
		else
			feeExplain = "手续费口径未注明；按记录值显示。"
		end
		local noteText = type(sale.note) == "string" and sale.note or ""
		local foot = (noteText ~= "" and ("备注：" .. noteText .. " · ") or "") .. feeExplain
			.. " 未知成本不按0；押金/上架费未计；未知成本时利润显示—。"
		c.foot:SetText(foot)
		for i = c._ti + 1, #c.texts do c.texts[i].fs:Hide() end
		for i = c._bi + 1, #c.bars do
			local b = c.bars[i]
			b.track:Hide(); b.fill:Hide(); b.lbl:Hide(); b.val:Hide()
		end
		for i = c._si + 1, #c.seps do c.seps[i]:Hide() end
		for i = c._spi + 1, #c.sparks do c.sparks[i]:Hide() end
		for i = c._tli + 1, #c.tiles do c.tiles[i].bg:Hide(); c.tiles[i].accent:Hide() end
		for i = c._tki + 1, #c.ticks do c.ticks[i]:Hide() end
		for i = c._sti + 1, #c.stripes do c.stripes[i]:Hide() end
		c.foot:ClearAllPoints()
		c.foot:SetPoint("TOPLEFT", c, "TOPLEFT", CARD_PAD, y - 4)
		local footHeight = c.foot:GetStringHeight() or 0
		if footHeight <= 0 then footHeight = 24 end
		y = y - 4 - footHeight
		c:SetSize(CARD_W, -y + 4)
		c:ClearAllPoints()
		c:SetPoint("TOPLEFT", row, "TOPRIGHT", 10, 14)
		c:Show()
		return
	end

	if e.productionRun then
		-- 生产记录分支只消费报告快照；不写库、不搜索、不打开制作面板，也不触发库存/产业链计算。
		local run = e.productionRun
		local num = FiniteNumber
		local function money(value)
			value = num(value)
			return value ~= nil and MoneyStr(value) or "—"
		end
		local function qty(value)
			value = num(value)
			return value ~= nil and tostring(value) or "—"
		end
		local badges = {}
		badges[#badges + 1] = ColorHex(run.costComplete and GREEN or ORANGE)
			.. (run.costComplete and "[成本完整]|r" or "[成本未完整]|r")
		if run.isCrit then badges[#badges + 1] = ColorHex(GOLD) .. "[暴击]|r" end
		if run.bonus then badges[#badges + 1] = ColorHex(SOFT) .. "[额外]|r" end
		c.badges:SetText(table.concat(badges, " "))
		c.badges:ClearAllPoints(); c.badges:SetPoint("TOPRIGHT", c, "TOPRIGHT", -CARD_PAD, -15)
		local badgeWidth = c.badges:GetStringWidth() or 0
		local titleWidth = math.max(60, CARD_INNER - badgeWidth - 12)
		c.title:SetWidth(titleWidth)
		local runName = run.name or ("物品 #" .. tostring(run.itemID or "—"))
		local runTitle = Fits(c, fonts.title, runName, titleWidth)
		c.title:SetText(runTitle)
		c.title:SetTextColor(QualityColor(run.quality or 1))
		if runTitle ~= runName then FullLines(runName, { QualityColor(run.quality or 1) }) end
		local rowConclusion = ns.Business and ns.Business.ProductionRowConclusion
			and ns.Business.ProductionRowConclusion(run, e.previousRun)
			or { text = "制作记录 · 成本口径见下方", tone = "net" }
		local conclusionColor = rowConclusion.tone == "good" and GREEN
			or rowConclusion.tone == "serious" and ORANGE
			or rowConclusion.tone == "warning" and ORANGE or C_TEXT
		T(CARD_PAD, y, CARD_INNER, fonts.body, conclusionColor, rowConclusion.text)
		y = y - 18

		local tileW, gap = 142, 10
		local function metric(x, width, label, value, sub, col)
			tile(x, y, width, 64, col)
			T(x + 10, y - 8, width - 20, fonts.small, C_DIM, label)
			T(x + 10, y - 22, width - 20, fonts.huge, col, value)
			T(x + 10, y - 50, width - 20, fonts.small, col, sub)
		end
		metric(CARD_PAD, tileW, run.costComplete and "总成本" or "已知成本", money(run.knownCost),
			run.costComplete and "成本完整" or "成本未完整", run.costComplete and GREEN or ORANGE)
		metric(CARD_PAD + tileW + gap, tileW, "单件成本", money(run.unitCost),
			run.costComplete and (run.changePct ~= nil and "较该产物上次有变化" or "无同产物上次完整记录") or "不计单件趋势",
			run.unitCost ~= nil and C_TEXT or ORANGE)
		metric(CARD_PAD + 2 * (tileW + gap), CARD_INNER - 2 * (tileW + gap), "剩余 / 产出",
			qty(run.remaining) .. " / " .. qty(run.quantity), "剩余成本 " .. money(run.remainingCost),
			run.remainingCost ~= nil and C_TEXT or ORANGE)
		y = y - 68

		section("本次原料成本构成", ("匹配 %d 笔"):format(run.materialsMatched or 0))
		if run.materialsMissing then
			T(CARD_PAD, y, CARD_INNER, fonts.body, ORANGE, "未关联投料明细（旧记录或缺少操作ID）")
			y = y - 18
		else
			for _, material in ipairs(run.materialRows or {}) do
				local share = num(material.sharePct)
				local valueText = money(material.knownCost) .. " · " .. (share and ("%.1f%%"):format(share) or "—")
				if material.costComplete == false then valueText = valueText .. " *" end
				bar(y, ("%s ×%s"):format(material.name or "—", qty(material.quantity)), share and share / 100 or nil,
					{ 0.224, 0.529, 0.898 }, valueText, material.costComplete == false and ORANGE or C_TEXT, 150, 118)
				y = y - 22
			end
			if run.materialsMismatch then
				T(CARD_PAD, y, CARD_INNER, fonts.small, ORANGE,
					("明细合计与批次记录差 %s（以批次为准）"):format(money(math.abs(num(run.materialsCostDelta) or 0))))
				y = y - 18
			end
			if run.materialsKnownComplete == false then
				T(CARD_PAD, y, CARD_INNER, fonts.small, ORANGE, "带 * 的投料缺成本；未知不按 0")
				y = y - 18
			end
		end
		c.foot:SetText(("时间 %s · 配方 #%s · 批次 #%s · 制作完成自动归档 · 未知不按0")
			:format(tostring(run.time and date("%m-%d %H:%M", run.time) or "—"), tostring(run.recipeID or "—"), tostring(run.id or "—")))
		for i = c._ti + 1, #c.texts do c.texts[i].fs:Hide() end
		for i = c._bi + 1, #c.bars do
			local b = c.bars[i]; b.track:Hide(); b.fill:Hide(); b.lbl:Hide(); b.val:Hide()
		end
		for i = c._si + 1, #c.seps do c.seps[i]:Hide() end
		for i = c._spi + 1, #c.sparks do c.sparks[i]:Hide() end
		for i = c._tli + 1, #c.tiles do c.tiles[i].bg:Hide(); c.tiles[i].accent:Hide() end
		for i = c._tki + 1, #c.ticks do c.ticks[i]:Hide() end
		for i = c._sti + 1, #c.stripes do c.stripes[i]:Hide() end
		c.foot:ClearAllPoints()
		c.foot:SetPoint("TOPLEFT", c, "TOPLEFT", CARD_PAD, y - 4)
		local footHeight = c.foot:GetStringHeight() or 0
		if footHeight <= 0 then footHeight = 24 end
		y = y - 4 - footHeight
		c:SetSize(CARD_W, -y + 4)
		c:ClearAllPoints()
		local point, relativePoint, offsetX = "TOPLEFT", "TOPRIGHT", 10
		if type(row.GetLeft) == "function" and type(row.GetRight) == "function"
			and UIParent and type(UIParent.GetWidth) == "function" then
			local okLeft, left = pcall(row.GetLeft, row)
			local okRight, right = pcall(row.GetRight, row)
			local okWidth, screenWidth = pcall(UIParent.GetWidth, UIParent)
			left, right, screenWidth = okLeft and FiniteNumber(left) or nil,
				okRight and FiniteNumber(right) or nil, okWidth and FiniteNumber(screenWidth) or nil
			if left and right and screenWidth and right + 10 + CARD_W > screenWidth and left - 10 - CARD_W >= 0 then
				point, relativePoint, offsetX = "TOPRIGHT", "TOPLEFT", -10
			end
		end
		c:SetPoint(point, row, relativePoint, offsetX, 14)
		c:Show()
		return
	end

	if e.inventoryItem then
		-- 原料库存复用制造卡的标题、指标块、分区、条形、斑马纹和对象池。
		local num = FiniteNumber
		local function money(v)
			v = num(v)
			return v ~= nil and MoneyStr(v) or "—"
		end
		local function shortMoney(v)
			v = num(v)
			return v ~= nil and ShortMoney(v) or "—"
		end
		local function qty(v)
			v = num(v)
			return v ~= nil and tostring(v) or "—"
		end
		local t = e.targets or {}
		local valuation = e.valuation or {}
		local invCells = ns.Inventory and ns.Inventory.DecisionCells and ns.Inventory.DecisionCells(e)
		local buyKey = invCells and invCells.buyKey or "missing"
		local statusColor
		if buyKey == "lower" or buyKey == "none" then statusColor = GREEN
		elseif buyKey == "restock" or buyKey == "resale" or buyKey == "stale" then statusColor = ORANGE
		else statusColor = RED end
		c.badges:SetText(ColorHex(statusColor)
			.. (invCells and invCells.badges or ("[" .. (e.status or "待核对") .. "]")) .. "|r")
		c.badges:ClearAllPoints()
		c.badges:SetPoint("TOPRIGHT", c, "TOPRIGHT", -CARD_PAD, -15)
		local badgeWidth = c.badges:GetStringWidth() or 0
		local titleWidth = math.max(60, CARD_INNER - badgeWidth - 12)
		c.title:SetWidth(titleWidth)
		c.title:SetText(Fits(c, fonts.title,
			("%s#%s %s"):format(e.pinned and "★ " or "", tostring(e.itemID or "—"), e.name or "?"), titleWidth))
		local qr, qg, qb = QualityColor(e.quality or 1)
		c.title:SetTextColor(qr, qg, qb)
		local rowConclusion = ns.Inventory and ns.Inventory.RowConclusion and ns.Inventory.RowConclusion(e)
			or { text = e.status or "待核对", tone = "warning" }
		local conclusionColor = rowConclusion.tone == "good" and GREEN
			or rowConclusion.tone == "critical" and RED or ORANGE
		T(CARD_PAD, y, CARD_INNER, fonts.body, conclusionColor, rowConclusion.text)
		y = y - 18

		local difference = num(e.difference)
		local differenceText = difference and ("%+.0f"):format(difference) or "—"
		local differenceColor = not difference and GREY or difference == 0 and GREEN or ORANGE
		local tileW, gap = 142, 10
		local function metric(x, width, label, value, sub, col)
			tile(x, y, width, 64, col)
			T(x + 10, y - 8, width - 20, fonts.small, C_DIM, label)
			T(x + 10, y - 22, width - 20, fonts.huge, col, value)
			T(x + 10, y - 50, width - 20, fonts.small, col, sub)
		end
		metric(CARD_PAD, tileW, "实盘 / 台账", qty(e.physical) .. " / " .. qty(e.ledger),
			"差异 " .. differenceText, differenceColor)
		metric(CARD_PAD + tileW + gap, tileW, "目标买价", shortMoney(e.target),
			"当前 " .. shortMoney(e.currentPrice), GOLD)
		local buySub = invCells
			and ((invCells.state == "stale" and "先开拍卖行刷新行情" or invCells.buyLabel) .. " · " .. invCells.stockLabel)
			or (e.status or "待核对")
		metric(CARD_PAD + 2 * (tileW + gap), CARD_INNER - 2 * (tileW + gap), "可做次数",
			qty(e.craftCount), buySub, statusColor)
		y = y - 68

		section("账实对照 / 成本完整性")
		local matchRatio
		local physical, ledger = num(e.physical), num(e.ledger)
		if physical ~= nil and ledger ~= nil then
			local largest = math.max(physical, ledger)
			matchRatio = largest > 0 and math.min(physical, ledger) / largest or 1
		end
		bar(y, "账实一致", matchRatio, differenceColor, "差异 " .. differenceText, differenceColor)
		y = y - 22
		local unknownCostQty = num(e.unknownCostQuantity)
		local knownRatio, costText
		if ledger ~= nil and ledger > 0 and unknownCostQty ~= nil then
			knownRatio = math.max(0, math.min(1, (ledger - unknownCostQty) / ledger))
			costText = unknownCostQty > 0 and ("未知 " .. qty(unknownCostQty)) or "完整"
		elseif ledger == 0 then
			costText = "无批次"
		else
			costText = "—"
		end
		bar(y, "成本完整", knownRatio, unknownCostQty and unknownCostQty > 0 and ORANGE or GREEN,
			costText, unknownCostQty and unknownCostQty > 0 and ORANGE or C_DIM)
		y = y - 22
		local componentText = ns.Inventory and ns.Inventory.ComponentText
			and ns.Inventory.ComponentText(e.components, e.physicalComplete) or "—"
		local physicalDetail = ("实盘分项 %s · 观测 %s")
			:format(componentText, tostring(e.physicalObservedAt or "—"))
		if e.physicalReason then
			physicalDetail = ("实盘未确认:%s · 分项 %s · 观测 %s")
				:format(tostring(e.physicalReason), componentText, tostring(e.physicalObservedAt or "—"))
		end
		T(CARD_PAD, y, CARD_INNER, fonts.small, e.physicalReason and ORANGE or C_DIM, physicalDetail)
		y = y - 15

		section("价格 / 估值 / 目标")
		local function grid(leftLabel, leftValue, rightLabel, rightValue, rightColor)
			T(CARD_PAD, y, 52, fonts.small, C_DIM, leftLabel)
			T(70, y, 146, fonts.body, C_TEXT, leftValue)
			T(238, y, 52, fonts.small, C_DIM, rightLabel)
			T(292, y, 172, fonts.body, rightColor or C_TEXT, rightValue, "RIGHT")
			y = y - 18
		end
		grid("加权均价", money(e.weightedAverage) .. (e.costComplete and "" or " *"),
			"持仓成本", money(e.holdingCost), e.costComplete and C_TEXT or ORANGE)
		grid("保守净价", money(e.conservativeNet), "保守估值", money(valuation.conservativeValue))
		local profit = num(valuation.profit)
		grid("成品保本", money(t.craftBreakEven), "浮盈", money(profit),
			not profit and GREY or profit >= 0 and GREEN or RED)
		T(CARD_PAD, y, CARD_INNER, fonts.small, C_DIM,
			("当前 %s · %s · 重置成本 %s"):format(money(e.currentPrice),
				e.priceSourceLabel or "缺价", money(valuation.replacementCost)))
		y = y - 15
		T(CARD_PAD, y, CARD_INNER, fonts.small, GOLD,
			("目标=max(成品 %s, 转卖 %s) · 净利率 %s · 已知成本 %s")
				:format(money(t.craftTarget), money(t.resaleTarget),
					num(t.targetRate) and ("%g%%"):format(num(t.targetRate) * 100) or "—", money(e.knownCost)))
		y = y - 16
		local bestRecipe = t.recipes and t.recipes[1]
		if bestRecipe then
			T(CARD_PAD, y, CARD_INNER, fonts.small, C_TEXT,
				("最优成品：%s · 本原料用量 %s · 其他材料 %s · 其余可行配方 %s")
					:format(bestRecipe.name or bestRecipe.recipe or tostring(bestRecipe.item or "?"),
						qty(bestRecipe.use), money(bestRecipe.otherCost), qty(math.max(0, #t.recipes - 1))))
			y = y - 15
		end
		if (t.skipped or 0) > 0 or (t.excludedAbnormal or 0) > 0 then
			T(CARD_PAD, y, CARD_INNER, fonts.small, ORANGE,
				("跳过 %d 条（缺价/旧价/异常价）· 剔除异常目标 %d 条 · 封顶≤1.5×参考 %s")
					:format(t.skipped or 0, t.excludedAbnormal or 0, money(t.cap)))
			y = y - 15
		elseif t.cap then
			T(CARD_PAD, y, CARD_INNER, fonts.small, C_DIM,
				("目标封顶 ≤1.5×参考 %s（超过视为异常并排除）"):format(money(t.cap)))
			y = y - 15
		end

		section("批次结构")
		local active, activeTotal = {}, 0
		for _, lot in ipairs(e.lots or {}) do
			local remaining = num(lot.remaining)
			if remaining and remaining > 0 then
				active[#active + 1] = lot
				activeTotal = activeTotal + remaining
			end
		end
		local function segment(x, yy, width, height, col, alpha)
			c._spi = c._spi + 1
			local texture = c.sparks[c._spi]
			if not texture then texture = c:CreateTexture(nil, "ARTWORK"); c.sparks[c._spi] = texture end
			texture:Show(); texture:ClearAllPoints()
			texture:SetPoint("TOPLEFT", c, "TOPLEFT", x, yy)
			texture:SetSize(math.max(0, width), height)
			texture:SetColorTexture(col[1], col[2], col[3], alpha or 0.9)
		end
		segment(CARD_PAD, y - 3, CARD_INNER, 8, C_FAINT, 0.16)
		local groups = {}
		for index, lot in ipairs(active) do
			local remaining = num(lot.remaining)
			local known = num(lot.remainingCost) ~= nil
			if index <= 5 then
				groups[index] = { remaining = remaining, known = known }
			else
				groups[5].remaining = groups[5].remaining + remaining
				groups[5].known = groups[5].known and known
			end
		end
		if activeTotal > 0 then
			local x = CARD_PAD
			local available = CARD_INNER - math.max(0, #groups - 1) * 2
			for index, group in ipairs(groups) do
				local width = group.remaining / activeTotal * available
				segment(x, y - 3, width, 8, group.known and { 0.30, 0.58, 0.78 } or C_FAINT, 0.92)
				x = x + width + (index < #groups and 2 or 0)
			end
		end
		y = y - 16
		T(CARD_PAD, y, CARD_INNER, fonts.small, C_DIM,
			("%d 个有效批次 · 已知成本 %s · 未知成本数量 %s")
				:format(#active, money(e.knownCost), qty(e.unknownCostQuantity)))
		y = y - 15
		T(CARD_PAD, y, 120, fonts.small, C_DIM, "来源 / 批次")
		T(140, y, 50, fonts.small, C_DIM, "剩余", "RIGHT")
		T(194, y, 130, fonts.small, C_DIM, "单价", "RIGHT")
		T(328, y, 136, fonts.small, C_DIM, "持仓占比", "RIGHT")
		y = y - 17
		for index = 1, math.min(2, #active) do
			local lot = active[index]
			if index % 2 == 0 then
				c._sti = c._sti + 1
				local stripe = c.stripes[c._sti]
				if not stripe then stripe = c:CreateTexture(nil, "BACKGROUND"); c.stripes[c._sti] = stripe end
				stripe:Show(); stripe:ClearAllPoints()
				stripe:SetPoint("TOPLEFT", c, "TOPLEFT", CARD_PAD - 4, y - 2)
				stripe:SetSize(CARD_INNER + 8, 18)
				stripe:SetColorTexture(1, 1, 1, 0.026)
			end
			T(CARD_PAD, y, 120, fonts.small, C_TEXT,
				("%s #%s"):format(ns.Inventory and ns.Inventory.SourceLabel and ns.Inventory.SourceLabel(lot.source)
					or tostring(lot.source or "未知"), tostring(lot.id or "—")))
			T(140, y, 50, fonts.small, C_TEXT, qty(lot.remaining), "RIGHT")
			T(194, y, 130, fonts.small, num(lot.unitCost) and C_TEXT or ORANGE, money(lot.unitCost), "RIGHT")
			T(328, y, 136, fonts.small, C_DIM,
				activeTotal > 0 and ("%.1f%%"):format(num(lot.remaining) / activeTotal * 100) or "—", "RIGHT")
			y = y - 18
		end
		T(CARD_PAD, y, CARD_INNER, fonts.small, C_FAINT,
			#active > 2 and ("另有 " .. (#active - 2) .. " 批未展开；灰色段/— = 成本未知")
				or "灰色段/— = 成本未知；未知不按 0")
		y = y - 18

		section("产业链暴露 / 叶子占比")
		T(CARD_PAD, y, CARD_INNER, fonts.body, C_TEXT,
			("身份 %s · 结构下游 %s · 当前在售 %s · 本行直购 %s")
				:format(e.chainKind or "—", qty(e.downstreamCount), qty(e.listedQty), money(e.currentPrice)))
		y = y - 18
		T(CARD_PAD, y, CARD_INNER, fonts.small, C_DIM,
			("纯自制 %s · 混合取得 %s · %s"):format(money(e.pureCraftCost),
				money(e.bestAcquisitionCost), e.acquisitionReason or "缺价"))
		y = y - 17
		if #(e.downstreamExamples or {}) > 0 then
			local names = {}
			for _, example in ipairs(e.downstreamExamples) do names[#names + 1] = example.name or tostring(example.item) end
			T(CARD_PAD, y, CARD_INNER, fonts.small, C_DIM, "下游示例：" .. table.concat(names, "、"))
			y = y - 17
		end
		for index = 1, math.min(2, #(e.leafShares or {})) do
			local share = e.leafShares[index]
			local sharePct = num(share.costSharePct)
			T(CARD_PAD, y, 270, fonts.small, C_TEXT,
				("叶子成本占比 · %s · 用量 %s · 在售 %s")
					:format(share.name or tostring(share.product or "?"), qty(share.quantity), qty(share.listedQty)))
			T(292, y, 60, fonts.small, sharePct and C_TEXT or ORANGE,
				sharePct and ("%.1f%%"):format(sharePct) or "—", "RIGHT")
			segment(360, y - 5, 104, 6, C_FAINT, 0.16)
			if sharePct then segment(360, y - 5, 104 * math.max(0, math.min(1, sharePct / 100)), 6, SOFT, 0.95) end
			y = y - 20
		end
		if e.chainKind == "叶子" and #(e.leafShares or {}) == 0 then
			T(CARD_PAD, y, CARD_INNER, fonts.small, ORANGE, "叶子成本占比 —（本行缺价或下游纯链未知）")
			y = y - 18
		end
		if e.alternatives then
			local premium = num(e.alternatives.premiumPct)
			T(CARD_PAD, y, CARD_INNER, fonts.small, C_DIM,
				("替代路线：%s %s → %s %s · 次便宜溢价 %s")
					:format(e.alternatives.cheapestProf or "?", e.alternatives.cheapestRecipe or "?",
						e.alternatives.secondProf or "?", e.alternatives.secondRecipe or "?",
						premium and ("%.1f%%"):format(premium) or "—"))
			y = y - 18
		end
		if #(e.reasons or {}) > 0 then
			T(CARD_PAD, y, CARD_INNER, fonts.small, ORANGE, "低可信/待核对：" .. table.concat(e.reasons, " · "))
			y = y - 18
		end

		for i = c._ti + 1, #c.texts do c.texts[i].fs:Hide() end
		for i = c._bi + 1, #c.bars do
			local b = c.bars[i]; b.track:Hide(); b.fill:Hide(); b.lbl:Hide(); b.val:Hide()
		end
		for i = c._si + 1, #c.seps do c.seps[i]:Hide() end
		for i = c._spi + 1, #c.sparks do c.sparks[i]:Hide() end
		for i = c._tli + 1, #c.tiles do c.tiles[i].bg:Hide(); c.tiles[i].accent:Hide() end
		for i = c._tki + 1, #c.ticks do c.ticks[i]:Hide() end
		for i = c._sti + 1, #c.stripes do c.stripes[i]:Hide() end
		c.foot:SetText((e.accountIncluded and "" or "账号银行未加载时不计入，未知不当 0。")
			.. "实盘不含邮件/挂单；可做仅按本原料。Journalator 时间=邮件处理。")
		c.foot:ClearAllPoints()
		c.foot:SetPoint("TOPLEFT", c, "TOPLEFT", CARD_PAD, y - 4)
		local footHeight = c.foot:GetStringHeight() or 0
		if footHeight <= 0 then footHeight = 24 end
		y = y - 4 - footHeight
		c:SetSize(CARD_W, -y + 4)
		c:ClearAllPoints()
		local point, relativePoint, offsetX = "TOPLEFT", "TOPRIGHT", 10
		if type(row.GetLeft) == "function" and type(row.GetRight) == "function"
			and UIParent and type(UIParent.GetWidth) == "function" then
			local okLeft, left = pcall(row.GetLeft, row)
			local okRight, right = pcall(row.GetRight, row)
			local okWidth, screenWidth = pcall(UIParent.GetWidth, UIParent)
			left, right, screenWidth = okLeft and FiniteNumber(left) or nil,
				okRight and FiniteNumber(right) or nil, okWidth and FiniteNumber(screenWidth) or nil
			if left and right and screenWidth and right + 10 + CARD_W > screenWidth and left - 10 - CARD_W >= 0 then
				point, relativePoint, offsetX = "TOPRIGHT", "TOPLEFT", -10
			end
		end
		c:SetPoint(point, row, relativePoint, offsetX, 14)
		c:Show()
		return
	end

	if not e.r then
		local rc = e.risk == "green" and GREEN or (e.risk == "yellow" and ORANGE or RED)
		local riskText = e.risk == "green" and "绿" or (e.risk == "yellow" and "黄" or "红")
		c.badges:SetText(ColorHex(rc) .. "[" .. riskText .. "灯]|r")
		c.badges:ClearAllPoints()
		c.badges:SetPoint("TOPRIGHT", c, "TOPRIGHT", -CARD_PAD, -15)
		local bw = c.badges:GetStringWidth() or 0
		c.title:SetWidth(math.max(60, CARD_INNER - bw - 12))
		local vendorFullName = e.name or "?"
		local vendorTitle = Fits(c, fonts.title, vendorFullName, CARD_INNER - bw - 12)
		c.title:SetText(vendorTitle)
		c.title:SetTextColor(QualityColor(e.q or 1))
		if vendorTitle ~= vendorFullName then FullLines(vendorFullName, { QualityColor(e.q or 1) }) end
		local tw = 219
		tile(CARD_PAD, y, tw, 64, rc)
		T(CARD_PAD + 12, y - 9, tw - 24, fonts.small, C_DIM, "贴边后单件净利")
		T(CARD_PAD + 12, y - 23, tw - 24, fonts.huge, rc, MoneyStr(e.profit or 0))
		T(CARD_PAD + 12, y - 51, tw - 24, fonts.small, rc, "ROI " .. (e.roi and ("%.2f%%"):format(e.roi) or "—"))
		local tx2 = CARD_PAD + tw + 10
		tile(tx2, y, CARD_INNER - tw - 10, 64, e.daily and GREEN or GREY)
		T(tx2 + 12, y - 9, CARD_INNER - tw - 34, fonts.small, C_DIM, "保守日利 / 首批")
		T(tx2 + 12, y - 23, CARD_INNER - tw - 34, fonts.huge, e.daily and GREEN or GREY, e.daily and ShortMoney(e.daily) or "—")
		T(tx2 + 12, y - 51, CARD_INNER - tw - 34, fonts.small, C_DIM,
			e.trialGroups .. "组 · " .. MoneyStr(e.trialCost))
		y = y - 76
		local function line(text, color)
			T(CARD_PAD, y, CARD_INNER, fonts.small, color or C_DIM, text)
			y = y - 18
		end
		section("成本 / AH 贴边", AH_LABEL[e.ah or GetSelectedAH()] .. " · " .. (e.source == "measured" and "实测" or "估算"))
		if e.source == "measured" then
			line(("实测单价 %s · 原始 %s×%s组 · 商人 %s · %s")
				:format(VendorMoney(e.cost), VendorMoney(e.rawPrice), tostring(e.buyStack or 1),
					tostring(e.vendor or "?"), AgeStr(e.observedAt)))
			line(e.limited and ("限量 " .. tostring(e.available or 0) .. " 件") or "不限量；实测价优先于折扣公式", rc)
		else
			line(("原始 %s×4×折扣 %.2f = %s；仍为种子估算，限量待验证")
				:format(MoneyStr(e.sell or 0), ns.GetVendorSettings().discount, MoneyStr(e.cost)), ORANGE)
		end
		line((e.priceNote or "无价") .. " · 最低 " .. VendorMoney(e.price) .. " · 次低 " .. VendorMoney(e.secondPrice) .. "（仅真实观测）")
		for _, extra in ipairs({1, 5, 10}) do
			line(("贴边 %s（再压%d铜）后净利 %s"):format(VendorMoney(e.edge - extra), extra,
				VendorMoney(e.profit and (e.edge - extra) * (1 - e.fee) - e.cost or nil)))
		end
		section("安全垫 / 批量", "固定手续费 5%")
		line(("保本 %s · 安全垫 %s · 占贴边价 %s · 最低垫 %d铜")
			:format(VendorMoney(e.breakEven), VendorMoney(e.padding),
				e.paddingPct and ("%.2f%%"):format(e.paddingPct) or "—", e.minMargin))
		line(("保守日销 %s件 · 资金容量 %s · 日操作 %s组")
			:format(e.units and tostring(e.units) or "—", MoneyStr(e.capacity or 0),
				e.dailyGroups and ("%.2f"):format(e.dailyGroups) or "—"))
		line("日成交=tv/咕咕价；日销=floor(min(日成交×10%，在售×25%)×min(1，活跃/90))", C_FAINT)
		line(("tv=%s · 咕咕价=%s · 在售=%d · 活跃=%.2f · 库存天=%s")
			:format(tostring(e.tv or "缺"), e.guguPrice and tostring(e.guguPrice) or "缺", e.qty or 0,
				e.rank or 0, e.stockDays and ("%.3f"):format(e.stockDays) or "—"), C_FAINT)
		line(e.reason and ("低可信/风险说明：" .. e.reason) or "风险由净利、最低安全垫和成交可信度共同决定",
			(e.lowConfidence or e.risk == "red") and ORANGE or C_FAINT)
		local vah = NormalizeAH(e.ah) or GetSelectedAH()
		local vhist = HistoryOf(e.item, vah)
		local vtrend = TrendOf(e.item, vah)
		section("近7天趋势 / 历史", vtrend and ("近7天 %d 次（总参 %d）"):format(vtrend.windowCount, #vhist)
			or ("近7天样本不足（共 %d 次）"):format(vhist and #vhist or 0))
		if not vhist or #vhist == 0 then
			line("暂无同拍卖行历史同步；本次为 " .. (e.source == "measured" and "实测" or "估算")
				.. " · " .. AgeStr(e.observedAt or now), C_FAINT)
		elseif not vtrend then
			local last = vhist[#vhist]
			line(("近7天样本不足，不判趋势；最近同步 %s · 价 %s · 在售 %s")
				:format(AgeStr(last.t or e.observedAt or now),
					(last.p or 0) > 0 and MoneyStr(last.p) or "无挂单", tostring(last.q or 0)), C_FAINT)
		else
			local lp = vtrend.latest and vtrend.latest.p or 0
			line(("最新价 %s · 在售 %d 件 · 较上次 价%s / 量%s")
				:format(lp > 0 and MoneyStr(lp) or "无挂单", vtrend.latest and vtrend.latest.q or 0,
					vtrend.priceChg and ShortPct(vtrend.priceChg) or "—",
					vtrend.qtyChg and ShortPct(vtrend.qtyChg) or "—"), C_FAINT)
			line(("较前%d次均 %s / %s · 区间 %s · 涨%d/跌%d")
				:format(vtrend.n,
					vtrend.priceVsAvg and ShortPct(vtrend.priceVsAvg) or "—",
					vtrend.qtyVsAvg and ShortPct(vtrend.qtyVsAvg) or "—",
					(vtrend.pmin and vtrend.pmax) and (MoneyStr(vtrend.pmin) .. " ~ " .. MoneyStr(vtrend.pmax)) or "—",
					vtrend.ups or 0, vtrend.downs or 0), C_FAINT)
		end
		section("商人套利 · 风险说明")
		line("首批只验证成交，不是满仓、复利或承诺收益。选中行后点「拍卖行搜索」；不自动搜索、不打开制作面板。", C_FAINT)
		c.foot:SetText("押金/上架费/撤单损耗未计，咕咕成交为外部估算；首批仅用于验证成交。")
		for i = c._ti + 1, #c.texts do c.texts[i].fs:Hide() end
		for i = c._bi + 1, #c.bars do
			local b = c.bars[i]
			b.track:Hide(); b.fill:Hide(); b.lbl:Hide(); b.val:Hide()
		end
		for i = c._si + 1, #c.seps do c.seps[i]:Hide() end
		for i = c._spi + 1, #c.sparks do c.sparks[i]:Hide() end
		for i = c._tli + 1, #c.tiles do
			c.tiles[i].bg:Hide(); c.tiles[i].accent:Hide()
		end
		for i = c._tki + 1, #c.ticks do c.ticks[i]:Hide() end
		for i = c._sti + 1, #c.stripes do c.stripes[i]:Hide() end
		c.foot:ClearAllPoints()
		c.foot:SetPoint("TOPLEFT", c, "TOPLEFT", CARD_PAD, y - 8)
		c:SetSize(CARD_W, -y + 20)
		c:ClearAllPoints()
		c:SetPoint("TOPLEFT", row, "TOPRIGHT", 10, 14)
		c:Show()
		return
	end -- 商人分支：保留制造卡片原有流程

	-- 标题 + 徽标（标题按徽标宽度截断，避免相撞）
	local badges = {}
	if e.known then badges[#badges + 1] = ColorHex(GREEN) .. "[已学]|r"
	else badges[#badges + 1] = ColorHex(ORANGE) .. "[未学]|r" end
	if e.tv == 0 then
		badges[#badges + 1] = ColorHex(RED) .. "[24h无成交]|r"
	elseif e.rank and e.rank > 0 then
		local rc = e.rank >= ACTIVE_RANK and GREEN or (e.rank >= 50 and SOFT or GREY)
		badges[#badges + 1] = ColorHex(rc) .. ("[活跃 %.1f]|r"):format(e.rank)
	end
	c.badges:SetText(table.concat(badges, " "))
	c.badges:ClearAllPoints(); c.badges:SetPoint("TOPRIGHT", c, "TOPRIGHT", -CARD_PAD, -15)
	local bw = c.badges:GetStringWidth() or 0
	local titleMax = CARD_INNER - bw - 12
	c.title:SetWidth(math.max(60, titleMax))
	local craftFullName = r.name or "?"
	local craftTitle = Fits(c, fonts.title, craftFullName, titleMax)
	c.title:SetText(craftTitle)
	local cr, cg, cb = QualityColor(r.q or 1)
	c.title:SetTextColor(cr, cg, cb)
	if craftTitle ~= craftFullName then FullLines(craftFullName, { cr, cg, cb }) end

	-- ① 核心结论（两个并列指标块）
	local profit = e.profit or 0
	local pc = profit > 0 and GREEN or RED
	if e.bad then
		tile(CARD_PAD, y, CARD_INNER, 54, RED)
		T(CARD_PAD + 12, y - 11, CARD_INNER - 24, fonts.body, RED, "有材料或产物缺价，算不出利润")
		T(CARD_PAD + 12, y - 32, CARD_INNER - 24, fonts.small, C_DIM, "下方材料/售价中标红的行是缺价项")
		y = y - 54 - 12
	else
		local tw = 219
		tile(CARD_PAD, y, tw, 64, pc)
		T(CARD_PAD + 12, y - 9, tw - 24, fonts.small, C_DIM, "单件净利润")
		T(CARD_PAD + 12, y - 23, tw - 24, fonts.huge, pc, MoneyStr(profit))
		T(CARD_PAD + 12, y - 51, tw - 24, fonts.small, pc,
			"利润率 " .. ShortPct(e.roi or 0) .. " · 单价 " .. MoneyStr(e.price or 0))
		local tx2 = CARD_PAD + tw + 10
		local tw2 = CARD_INNER - tw - 10
		local potCol = (e.pot and e.pot > 0) and GOLD or GREY
		tile(tx2, y, tw2, 64, potCol)
		T(tx2 + 12, y - 9, tw2 - 24, fonts.small, C_DIM, "日利潜（乐观上限）")
		T(tx2 + 12, y - 23, tw2 - 24, fonts.huge, potCol, (e.pot and e.pot > 0) and ShortMoney(e.pot) or "—")
		local subR, subRC
		if e.tv == 0 then
			subR, subRC = "24h无成交", RED
		elseif e.du and e.du > 0 then
			subR = ("日成交≈%s · 库存%s天"):format(ShortQty(e.du), DaysStr(e.actDays))
			subRC = (e.actDays and e.actDays <= 1) and GREEN or ((e.actDays and e.actDays <= 3) and SOFT or C_DIM)
		else
			subR, subRC = "无咕咕成交数据", C_DIM
		end
		T(tx2 + 12, y - 51, tw2 - 24, fonts.small, subRC, subR)
		y = y - 64 - 12
	end

	-- ①-b 保守估算：旧「日利潜」保留为乐观上限，这里给可行动的保守口径与试单量。
	if not e.bad then
		section("保守估算 / 建议试单", e.lowConfidence and "低可信" or nil)
		local cDaily = (not e.lowConfidence and e.trusted ~= false and e.consDaily and e.consDaily > 0)
			and ShortMoney(e.consDaily) or "数据不足"
		local cUnits = e.consUnits and (tostring(e.consUnits) .. " 件/日") or "—"
		local cTrial = (e.trial or 0) > 0
			and (tostring(e.trial) .. " 次 / " .. tostring(e.trialItems or 0) .. " 件") or "不建议"
		local cc = e.consDaily and e.consDaily > 0 and GREEN or C_DIM
		T(CARD_PAD, y, CARD_INNER, fonts.body, cc,
			"保守日利 " .. cDaily .. " · 建议试单 " .. cTrial .. " · 保守日销量 " .. cUnits)
		y = y - 19
		local cPrice = e.consPrice and MoneyStr(e.consPrice) or "—"
		local cProfit = e.consProfit and MoneyStr(e.consProfit) or "—"
		local basis = e.consPriceSource == "next" and "次低价让5%" or "最低价让5%"
		T(CARD_PAD, y, CARD_INNER, fonts.small, C_DIM,
			"保守售价 " .. cPrice .. "（" .. basis .. "）· 单次保守利润 " .. cProfit)
		y = y - 19
		local why = e.consReason
		if not why then
			why = "日销量=min(咕咕日成交×10%，在售×25%)×min(1，活跃/90)"
		end
		T(CARD_PAD, y, CARD_INNER, fonts.small, e.lowConfidence and RED or C_FAINT, why)
		y = y - 19
	end

	-- ② 产业链：一层 / 纯自制 / 混合取得共用同一保守出售口径，中间步骤不扣手续费。
	local cm = e.chain
	if not cm then
		local chain = pm and GetChain(pm, e.ah) or nil
		cm = chain and Chain.EvaluateRecipe(chain, r, pm) or nil
		if cm then e.chain = cm end
	end
	if cm then
		local function chainMoney(value) return value and MoneyStr(value) or "—" end
		local function chainLine(text, color)
			T(CARD_PAD, y, CARD_INNER, fonts.small, color or C_DIM, text)
			y = y - 18
		end
		section("产业链 · 买/造", AH_LABEL[e.ah or GetSelectedAH()] .. " · 静态候选")
		chainLine("一层成本 " .. chainMoney(cm.oneLayerCost) .. " · 纯自制 " .. chainMoney(cm.fullChainCost))
		chainLine("混合取得 " .. chainMoney(cm.bestAcquisitionCost) .. " · " .. tostring(cm.advice or "—"),
			cm.bestAcquisitionCost and SOFT or ORANGE)
		chainLine("原因：" .. tostring(cm.reason or "—"), C_FAINT)
		if cm.leaves and #cm.leaves > 0 then
			chainLine("叶子成本（最便宜纯链 · 前3）", C_HEAD)
			for index = 1, math.min(3, #cm.leaves) do
				local leaf = cm.leaves[index]
				local share = leaf.costSharePct and ("%.1f%%"):format(leaf.costSharePct) or "—"
				chainLine(("%s ×%.3f · 占比 %s · 在售 %s"):format(leaf.name or ItemName(leaf.item),
					leaf.quantity or 0, share, tostring(leaf.listedQty or "—")))
			end
		end
		if cm.alternatives then
			local alt = cm.alternatives
			chainLine(("替代路线：%s %s · 成本 %s"):format(alt.cheapestProf or "?",
				alt.cheapestRecipe or "?", chainMoney(alt.cheapestCost)), C_DIM)
			chainLine(("次便宜：%s %s · 成本 %s · 溢价 %.1f%%"):format(alt.secondProf or "?",
				alt.secondRecipe or "?", chainMoney(alt.secondCost), alt.premiumPct or 0), C_DIM)
		end
		for index = 1, math.min(2, #(cm.continuations or {})) do
			local value = cm.continuations[index]
			chainLine(("%s：直卖 %s → 继续制造 %s · 差 %s"):format(value.name or ItemName(value.item),
				chainMoney(value.directNet), chainMoney(value.continuationValue), chainMoney(value.uplift)),
				value.uplift and value.uplift >= 0 and SOFT or ORANGE)
		end
		if #(cm.continuations or {}) > 0 then
			chainLine("继续制造为整配方摊派的静态候选，非成交承诺；未计制作时间/冷却/配方是否已学。", C_FAINT)
		end
	end

	-- ② 活跃 / 库存天 条形
	if not e.bad then
		local drew = 0
		if e.tv == 0 then
			bar(y, "活跃", 0, GREY, "无成交", RED); drew = drew + 1; y = y - 19
		elseif e.rank and e.rank > 0 then
			local rc = e.rank >= ACTIVE_RANK and GREEN or (e.rank >= 50 and SOFT or GREY)
			bar(y, "活跃", e.rank / 100, rc, ("%.1f / 100"):format(e.rank), rc); drew = drew + 1; y = y - 19
		end
		if e.actDays then
			local dc = e.actDays <= 1 and GREEN or (e.actDays <= 3 and SOFT or ORANGE)
			bar(y, "库存天", 1 - math.min(e.actDays, 7) / 7, dc, DaysStr(e.actDays) .. " 天", dc); drew = drew + 1; y = y - 19
		elseif e.tv and e.tv > 0 then
			bar(y, "库存天", 0, GREY, "—", GREY); drew = drew + 1; y = y - 19
		end
		if drew > 0 then y = y - 4 end
	end

	-- ③ 配方 + 字段网格
	section("配方 / 概要", AH_LABEL[e.ah or GetSelectedAH()] .. "拍卖行")
	local sl, sc = RowSource(e, now)
	local srcCol = SRC_COLOR[sc] or GREY
	local pq = e.priceQuality
	local srcTxt
	if pq then
		srcTxt = pq.sourceLabel
		srcCol = pq.state == "fresh" and (pq.source == "ah" and GREEN or SOFT)
			or (pq.state == "stale" or pq.state == "outlier") and ORANGE or RED
	elseif sc == "fresh" or sc == "ok" then srcTxt = "全部实时 · " .. tostring(sl)
	elseif sc == "old" then srcTxt = "旧价/较旧 · " .. tostring(sl)
	elseif sc == "part" then srcTxt = "部分实时 / 缺价"
	elseif sc == "absent" then srcTxt = "整服无挂单"
	elseif sc == "gg" then srcTxt = "咕咕快照（本拍卖行）"
	else srcTxt = "缺价" end
	local function kv(x, yy, label, val, col, valW)
		T(x, yy, 52, fonts.small, C_DIM, label)
		T(x + 54, yy, valW or 146, fonts.body, col or C_WHITE, val)
	end
	local profTxt = tostring(r.prof or "")
	if r.spec and r.spec ~= "" then profTxt = profTxt .. " · " .. r.spec end
	T(CARD_PAD, y, 52, fonts.small, C_DIM, "配方")
	T(CARD_PAD + 54, y, CARD_INNER - 54, fonts.body, C_WHITE,
		(r.recipe and r.recipe ~= "" and r.recipe or r.name or "?") .. " · " .. profTxt)
	y = y - 20
	if not e.bad then
		kv(CARD_PAD, y, "成本", MoneyStr(e.cost or 0)); kv(238, y, "总售价", MoneyStr(e.revenue or 0), nil, 170); y = y - 19
		kv(CARD_PAD, y, "在售", ("%d 件"):format(e.qty or 0)); kv(238, y, "每次产出", ("%d 件"):format(r.out or 1), nil, 170); y = y - 19
		kv(CARD_PAD, y, "技能", ("黄%d / 灰%d"):format(r.y or 0, r.g or 0)); kv(238, y, "价源", srcTxt, srcCol, 170); y = y - 19
	else
		kv(CARD_PAD, y, "技能", ("黄%d / 灰%d"):format(r.y or 0, r.g or 0)); kv(238, y, "价源", srcTxt, srcCol, 170); y = y - 19
	end

	-- ③-b 库存 / 历史（0.25.0：悬停时懒计算；缺价/未跟踪不当作 0）
	local ins = ns.CraftInsight and ns.CraftInsight(r.item, r, e) or nil
	if ins then
		section("库存 / 历史")
		local invLine
		if (ins.trackedCount or 0) == 0 and #ins.untracked > 0 then
			local names = {}
			for _, item in ipairs(ins.untracked) do names[#names + 1] = item.name end
			invLine = "库存可做 0 件 · 相关原料均未跟踪（未跟踪：" .. table.concat(names, "、") .. "）"
		else
			invLine = ("库存可做 %d 件"):format(ins.craftable or 0)
			if #ins.untracked > 0 then
				local names = {}
				for _, item in ipairs(ins.untracked) do names[#names + 1] = item.name end
				invLine = invLine .. " · 未跟踪：" .. table.concat(names, "、")
			end
		end
		T(CARD_PAD, y, CARD_INNER, fonts.small, (ins.craftable or 0) > 0 and GREEN or C_DIM, invLine)
		y = y - 17
		if #ins.missing > 0 then
			local names = {}
			for _, item in ipairs(ins.missing) do
				names[#names + 1] = ("%s×%s"):format(item.name, tostring(item.need))
			end
			T(CARD_PAD, y, CARD_INNER, fonts.small, C_DIM, "缺料：" .. table.concat(names, "、"))
			y = y - 17
		end
		local function whenText(dateText, ageText)
			if dateText and ageText then return dateText .. "（" .. ageText .. "）" end
			return dateText or ageText or "时间未知"
		end
		if ins.latestRun then
			if ins.latestCompleteRun and ins.latestCompleteRun.unitCost then
				local sameRun = not ins.latestRun or not ins.latestCompleteRun
					or ins.latestRun.id == ins.latestCompleteRun.id
				local label = sameRun and "最近制作" or "最近完整制作"
				local txt = ("%s %s · 单件 FIFO 成本 %s"):format(label,
					whenText(ins.latestCompleteRunDateText, ins.latestCompleteRunAgeText),
					MoneyStr(ins.latestCompleteRun.unitCost))
				T(CARD_PAD, y, CARD_INNER, fonts.small, ins.warnCost and ORANGE or C_DIM, txt)
				y = y - 17
				if ins.warnCost then
					T(CARD_PAD, y, CARD_INNER, fonts.small, ORANGE,
						("成本警告：高于当前扣费净价 %s"):format(MoneyStr(ins.netPrice or 0)))
					y = y - 17
				end
			else
				T(CARD_PAD, y, CARD_INNER, fonts.small, C_DIM,
					("最近制作 %s · 成本未完整（不计单件成本）"):format(
						whenText(ins.latestRunDateText, ins.latestRunAgeText)))
				y = y - 17
			end
		else
			T(CARD_PAD, y, CARD_INNER, fonts.small, C_FAINT, "最近制作 —（暂无该产物制作记录）")
			y = y - 17
		end
		if ins.lastSale then
			local qty = PriceNum(ins.lastSale.quantity) or 0
			local gross = PriceNum(ins.lastSale.gross) or 0
			local unit = qty > 0 and gross / qty or nil
			local txt = ("最近销售 %s · 单价 %s ×%s"):format(
				whenText(ins.lastSaleDateText, ins.lastSaleAgeText),
				unit and MoneyStr(unit) or "—", tostring(qty))
			T(CARD_PAD, y, CARD_INNER, fonts.small, ins.warnLoss and ORANGE or C_DIM, txt)
			y = y - 17
			if ins.warnLoss then
				T(CARD_PAD, y, CARD_INNER, fonts.small, ORANGE,
					("亏损警告：最近成交亏损 %s"):format(MoneyStr(ins.lastSale.profit or 0)))
				y = y - 17
			end
		else
			T(CARD_PAD, y, CARD_INNER, fonts.small, C_FAINT, "最近销售 —（销售流水无记录）")
			y = y - 17
		end
		local refPrice = e.ref
		if refPrice and refPrice > 0 then
			T(CARD_PAD, y, CARD_INNER, fonts.small, C_DIM,
				("7日参考 %s%s"):format(MoneyStr(refPrice),
					pq and pq.state == "outlier" and " · 当前价偏离参考超3倍，已排除" or ""))
			y = y - 17
		end
	end

	-- ④ 材料 / 售价 表格（名称 | 数量 | 小计 | 价源 | 较上次）
	section("材料 / 售价明细")
	local M_NAME, M_QTY, M_SUM, M_SRC, M_CHG = CARD_PAD, 156, 196, 288, 384
	local M_NAME_W, M_QTY_W, M_SUM_W, M_SRC_W, M_CHG_W = 136, 36, 86, 92, 80
	T(M_NAME, y, M_NAME_W, fonts.small, C_FAINT, "物品")
	T(M_QTY, y, M_QTY_W, fonts.small, C_FAINT, "数量", "RIGHT")
	T(M_SUM, y, M_SUM_W, fonts.small, C_FAINT, "小计", "RIGHT")
	T(M_SRC, y, M_SRC_W, fonts.small, C_FAINT, "价源", "RIGHT")
	T(M_CHG, y, M_CHG_W, fonts.small, C_FAINT, "较上次", "RIGHT")
	y = y - 18
	local rowN = 0
	local function tableRow(name, qtyTxt, money, recId, isProduct)
		rowN = rowN + 1
		if rowN % 2 == 0 then
			c._sti = c._sti + 1
			local t = c.stripes[c._sti]
			if not t then t = c:CreateTexture(nil, "BACKGROUND"); c.stripes[c._sti] = t end
			t:Show(); t:ClearAllPoints()
			t:SetPoint("TOPLEFT", c, "TOPLEFT", CARD_PAD - 4, y + 2)
			t:SetSize(CARD_INNER + 8, 16)
			t:SetColorTexture(1, 1, 1, 0.026)
		end
		local rec = pm and pm[recId]
		local pr = rec and rec.p or 0
		if pr and pr > 0 then
			T(M_NAME, y, M_NAME_W, fonts.body, isProduct and C_WHITE or { 0.82, 0.86, 0.90 }, name)
			T(M_QTY, y, M_QTY_W, fonts.small, C_DIM, qtyTxt, "RIGHT")
			T(M_SUM, y, M_SUM_W, fonts.body, C_WHITE, MoneyStr(money), "RIGHT")
			T(M_SRC, y, M_SRC_W, fonts.small, cardSourceColor(rec, now), cardPriceShort(rec, now), "RIGHT")
		else
			T(M_NAME, y, M_NAME_W, fonts.body, RED, name)
			T(M_QTY, y, M_QTY_W, fonts.small, RED, qtyTxt, "RIGHT")
			T(M_SUM, y, M_SUM_W, fonts.body, RED, "无价", "RIGHT")
			T(M_SRC, y, M_SRC_W, fonts.small, RED, cardPriceShort(rec, now), "RIGHT")
		end
		local treg = TrendOf(recId, e.ah)
		local chgTxt, chgCol = "—", C_FAINT
		if treg and treg.priceChg then
			chgTxt = ShortPct(treg.priceChg)
			chgCol = treg.priceChg > 0 and GREEN or (treg.priceChg < 0 and RED or GREY)
		end
		T(M_CHG, y, M_CHG_W, fonts.body, chgCol, chgTxt, "RIGHT")
		y = y - 18
	end
	for _, p in ipairs(r.reags or {}) do
		local rec = pm and pm[p[1]]
		local pr = rec and rec.p or 0
		tableRow(ItemName(p[1]), "×" .. tostring(p[2]), pr * p[2], p[1], false)
	end
	for _, p in ipairs(r.prods or {}) do
		local rec = pm and pm[p[1]]
		local pr = rec and rec.p or 0
		tableRow("售价 " .. ItemName(p[1]), "×" .. tostring(p[2]), pr * p[2], p[1], true)
	end

	-- ⑤ 近7天趋势（只使用最近 7×24h 时间窗样本；样本不足不冒充趋势）
	local hist = HistoryOf(r.item, e.ah)
	local tr = TrendOf(r.item, e.ah)
	if hist and #hist >= 2 then
		local samples = tr and tr.samples or nil
		section(tr and ("近7天趋势 · %d 次扫描（总 %d 次）"):format(#samples, #hist)
			or ("近7天趋势 · 样本不足（共 %d 次）"):format(#hist))
		if not tr or not samples or #samples < 2 then
			local last = hist[#hist]
			T(CARD_PAD, y, CARD_INNER, fonts.small, C_FAINT,
				("近7天样本不足，不判趋势；最近同步 %s %s/%d"):format(
					AgeShort(math.max(0, now - (last.t or now))),
					(last.p or 0) > 0 and MoneyStr(last.p) or "无", last.q or 0))
			y = y - 18
		else
			T(200, y - 1, 128, fonts.small, C_FAINT, "最新", "RIGHT")
			T(336, y - 1, 128, fonts.small, C_FAINT, "较上次", "RIGHT")
			y = y - 19
			local last = samples[#samples]
			local lp, lq = last.p or 0, last.q or 0
			local pChg = tr.priceChg
			local qChg = tr.qtyChg
			-- 价
			local pTxt, pCol = "—", C_FAINT
			if lp > 0 and pChg then
				pTxt = ShortPct(pChg) .. (pChg > 0 and " ▲" or (pChg < 0 and " ▼" or ""))
				pCol = pChg > 0 and GREEN or (pChg < 0 and RED or GREY)
			end
			T(CARD_PAD, y - 2, 22, fonts.body, C_DIM, "价")
			T(200, y - 2, 128, fonts.body, lp > 0 and C_WHITE or RED, lp > 0 and MoneyStr(lp) or "无挂单", "RIGHT")
			T(336, y - 2, 128, fonts.body, pCol, pTxt, "RIGHT")
			sparkRow(function(h) return h.p end, y, samples, GREEN, RED)
			y = y - 22
			-- 量
			local qTxt, qCol = "—", C_FAINT
			if qChg then
				qTxt = ShortPct(qChg) .. (qChg > 0 and " ▲" or (qChg < 0 and " ▼" or ""))
				qCol = qChg > 0 and ORANGE or (qChg < 0 and SOFT or GREY)
			end
			T(CARD_PAD, y - 2, 22, fonts.body, C_DIM, "量")
			T(200, y - 2, 128, fonts.body, C_WHITE, ("%d 件"):format(lq), "RIGHT")
			T(336, y - 2, 128, fonts.body, qCol, qTxt, "RIGHT")
			sparkRow(function(h) return h.q end, y, samples, ORANGE, SOFT)
			y = y - 22
			local p1 = {}
			if tr.priceVsAvg then p1[#p1 + 1] = "价 " .. ShortPct(tr.priceVsAvg) end
			if tr.qtyVsAvg then p1[#p1 + 1] = "量 " .. ShortPct(tr.qtyVsAvg) end
			if #p1 > 0 then
				T(CARD_PAD, y, 76, fonts.small, C_FAINT, ("较前%d次均"):format(tr.n))
				T(94, y, 370, fonts.small, C_DIM, table.concat(p1, " · "))
				y = y - 18
			end
			local p2 = {}
			if tr.pmin and tr.pmax then p2[#p2 + 1] = MoneyStr(tr.pmin) .. " ~ " .. MoneyStr(tr.pmax) end
			if tr.ups + tr.downs > 0 then p2[#p2 + 1] = ("涨%d / 跌%d"):format(tr.ups, tr.downs) end
			if #p2 > 0 then
				T(CARD_PAD, y, 76, fonts.small, C_FAINT, "区间 / 涨跌")
				T(94, y, 370, fonts.small, C_DIM, table.concat(p2, " · "))
				y = y - 18
			end
			local parts, txt = {}, ""
			for i = #samples, math.max(1, #samples - 2), -1 do
				local h = samples[i]
				local one = ("%s %s/%d"):format(AgeShort(math.max(0, now - (h.t or now))),
					(h.p or 0) > 0 and MoneyStr(h.p) or "无", h.q or 0)
				local cand = #parts == 0 and one or (txt .. " · " .. one)
				if Fits(c, fonts.small, cand, 370) == cand then
					parts[#parts + 1] = one
					txt = cand
				else
					break
				end
			end
			if txt ~= "" then
				T(CARD_PAD, y, 76, fonts.small, C_FAINT, "最近同步")
				T(94, y, 370, fonts.small, C_FAINT, txt)
				y = y - 18
			end
		end
	end

	-- 隐藏未用池
	for i = c._ti + 1, #c.texts do c.texts[i].fs:Hide() end
	for i = c._bi + 1, #c.bars do
		local b = c.bars[i]
		b.track:Hide(); b.fill:Hide(); b.lbl:Hide(); b.val:Hide()
	end
	for i = c._si + 1, #c.seps do c.seps[i]:Hide() end
	for i = c._spi + 1, #c.sparks do c.sparks[i]:Hide() end
	for i = c._tli + 1, #c.tiles do
		local t = c.tiles[i]
		t.bg:Hide(); t.accent:Hide()
	end
	for i = c._tki + 1, #c.ticks do c.ticks[i]:Hide() end
	for i = c._sti + 1, #c.stripes do c.stripes[i]:Hide() end

	-- 脚注（10 号小字，自动换行）
	c.foot:ClearAllPoints()
	c.foot:SetPoint("TOPLEFT", c, "TOPLEFT", CARD_PAD, y - 8)
	local fh = c.foot:GetStringHeight() or 0
	if fh <= 0 then fh = 26 end
	y = y - 8 - fh
	c:SetSize(CARD_W, -y + 12)
	c:ClearAllPoints()
	c:SetPoint("TOPLEFT", row, "TOPRIGHT", 10, 14)
	c:Show()
end

-- ============================ 点击条目：拍卖行搜索产物 + 打开制作面板选中配方（0.9.2；0.9.3 修复搜索/未学误报） ============================
local function ShownAHFrame()
	local f = rawget(_G, "AuctionHouseFrame")
	if f and f.IsShown and f:IsShown() then return f end
	local old = rawget(_G, "AuctionFrame")
	if old and old.IsShown and old:IsShown() then return old end
	return nil
end

-- 原生浏览结果：UPDATED 只读当前结果表，ADDED 直接消费事件载荷；两者都只读并按物理拍卖行记录 live。
if not ns._ahEvtFrame then
	local fr = CreateFrame("Frame")
	fr:RegisterEvent("AUCTION_HOUSE_BROWSE_RESULTS_UPDATED")
	fr:RegisterEvent("AUCTION_HOUSE_BROWSE_RESULTS_ADDED")
	fr:RegisterEvent("AUCTION_HOUSE_BROWSE_FAILURE")
	fr:SetScript("OnEvent", function(_, ev, arg1)
		ns._ahEvt = (ns._ahEvt or 0) + 1
		ns._ahEvtName = ev
		if ev == "AUCTION_HOUSE_BROWSE_RESULTS_UPDATED" then
			local A = rawget(_G, "C_AuctionHouse")
			if A and type(A.GetBrowseResults) == "function" then
				local ok, results = pcall(A.GetBrowseResults)
				if ok then ns.CaptureBrowseResults(results) end
			end
		elseif ev == "AUCTION_HOUSE_BROWSE_RESULTS_ADDED" then
			ns.CaptureBrowseResults(arg1)
		end
	end)
	ns._ahEvtFrame = fr
end

-- Auctionator 的精确搜索（本服开着 Auctionator 的拍卖行标签页；原生搜索框可能被它的标签盖住）
local function SearchAuctionator(name)
	local A = rawget(_G, "Auctionator")
	local v1 = A and A.API and A.API.v1
	local fn = v1 and v1.MultiSearchExact
	if type(fn) ~= "function" then return false end
	local ok, res = pcall(fn, "WuxianCraft", { name })
	return ok and res ~= false
end

-- 原生购买页搜索：填搜索框 + 触发搜索，返回走过的路径名（或 nil）
local function SearchNativeAH(f, name)
	local bar = f.SearchBar
	if f.SetSearchText then pcall(f.SetSearchText, f, name) end
	if bar and bar.SetSearchText then pcall(bar.SetSearchText, bar, name) end
	local sb = bar and bar.SearchBox
	if sb and sb.SetText then pcall(sb.SetText, sb, name) end
	if bar and type(bar.StartSearch) == "function" then
		local ok, res = pcall(bar.StartSearch, bar)
		if ok and res ~= false then return "start" end
	end
	if sb and type(sb.OnEnterPressed) == "function" then
		local ok, r = pcall(sb.OnEnterPressed, sb)
		if ok and r ~= false then return "enter" end
	end
	if sb and type(sb.GetScript) == "function" then
		local h = sb:GetScript("OnEnterPressed")
		if type(h) == "function" then
			local ok, r = pcall(h, sb)
			if ok and r ~= false then return "script" end
		end
	end
	if type(f.SendBrowseQuery) == "function" then
		local ok, res = pcall(f.SendBrowseQuery, f, name, 0, 0, {})
		if ok and res ~= false then return "send" end
	end
	local A = rawget(_G, "C_AuctionHouse")
	if A and A.SendBrowseQuery then
		local ok, res = pcall(A.SendBrowseQuery, { searchString = name, minLevel = 0, maxLevel = 0, filters = {}, itemClassFilters = {}, sorts = {} })
		if ok and res ~= false then return "ch" end
	end
	return nil
end

-- 在拍卖行按物品名搜索；返回 true/false, 路径或原因
local function SearchInAH(name)
	if not name or name == "" then return false, "no_name" end
	local f = ShownAHFrame()
	if not f then return false, "ah_closed" end
	-- 1) Auctionator API：切到它的 Shopping 标签并精确搜索（拍卖行开着时可用）
	if SearchAuctionator(name) then return true, "ah_auctionator" end
	-- 2) 原生购买页搜索（没装/没启用 Auctionator 时）
	local dm = rawget(_G, "AuctionHouseFrameDisplayMode")
	if dm and dm.Buy and f.SetDisplayMode then
		local okM, mode = pcall(f.GetDisplayMode, f)
		if not okM or mode ~= dm.Buy then
			local okSet, res = pcall(f.SetDisplayMode, f, dm.Buy)
			if not okSet or res == false then return false, "ah_mode_failed" end
		end
	end
	-- 搜索只在当前点击的同步调用链里完成；不再用延时回调补搜外部拍卖行 UI。
	local path = SearchNativeAH(f, name)
	if path then return true, "ah_" .. path end
	return false, "ah_fail"
end
ns.SearchInAH = SearchInAH

local function CurrentCraftRecipeID()
	local pf = rawget(_G, "ProfessionsFrame")
	local cp = pf and pf.CraftingPage
	local form = cp and cp.SchematicForm
	if form and form.GetRecipeInfo then
		local ok, info = pcall(form.GetRecipeInfo, form)
		if ok and type(info) == "table" then return tonumber(info.recipeID) end
	end
	return nil
end
ns.CurrentCraftRecipeID = CurrentCraftRecipeID

-- 在已打开的制作面板里选中配方（面板开着时 GetRecipeInfo 才是完整的）
local function SelectCraftRecipe(sp)
	local pf = rawget(_G, "ProfessionsFrame")
	local cp = pf and pf.CraftingPage
	local api = rawget(_G, "C_TradeSkillUI")
	if not (pf and pf:IsShown() and cp and api) then return false end
	if CurrentCraftRecipeID() == sp then return true end
	if cp.SelectRecipe and api.GetRecipeInfo then
		local okI, info = pcall(api.GetRecipeInfo, sp)
		if okI and type(info) == "table" then pcall(cp.SelectRecipe, cp, info) end
	end
	return CurrentCraftRecipeID() == sp
end

-- 打开制作面板并选中配方（异步确认，最多约 4 秒）；返回 true 或 false, 原因
local function OpenCraftRecipe(sk, sp)
	local api = rawget(_G, "C_TradeSkillUI")
	if not api then return false, "no_api" end
	if type(sp) ~= "number" or sp <= 0 then return false, "no_sp" end
	-- 0.9.3：学过没有只看 IsPlayerSpell（面板没开时 GetRecipeInfo(sp).learned 会是 false，曾误报「还没学会」）
	if type(IsPlayerSpell) == "function" and not IsPlayerSpell(sp) then return false, "not_learned" end
	local loadUI = rawget(_G, "ProfessionsFrame_LoadUI")
	if type(loadUI) == "function" then pcall(loadUI) end
	if SelectCraftRecipe(sp) then return true end
	local opened = false
	if api.OpenRecipe then
		local ok, res = pcall(api.OpenRecipe, sp)
		if ok and res ~= false then opened = true end
	end
	if not opened and sk and sk > 0 and api.OpenTradeSkill then
		local ok, res = pcall(api.OpenTradeSkill, sk)
		if ok and res == false then return false, "not_learned" end
		if ok then opened = true end
	end
	if not opened then return false, "open_failed" end
	-- 面板已同步显示时，在本次点击里完成选中；后续只轮询确认，不再调用受保护 API。
	if SelectCraftRecipe(sp) then return true end
	ns._clickTok = (ns._clickTok or 0) + 1
	local tok = ns._clickTok
	local tries = 0
	local function tick()
		if ns._clickTok ~= tok then return end
		local pf = rawget(_G, "ProfessionsFrame")
		if pf and pf:IsShown() and CurrentCraftRecipeID() == sp then return end
		tries = tries + 1
		if tries < 20 and C_Timer and C_Timer.After then
			C_Timer.After(0.2, tick)
		else
			Print("制作面板没有选中该配方：请点击条目重试")
		end
	end
	if C_Timer and C_Timer.After then C_Timer.After(0.15, tick) end
	return true
end

-- 点击条目：1) 拍卖行开着→切到购买并按物品名搜索；2) 已学→打开制作面板并选中该配方
function ns.ClickRow(row, e)
	if not e or not e.r then return end
	local r = e.r
	if ns.HideRowCard then ns.HideRowCard() end
	local ahOk, ahWhy = SearchInAH(r.name or ItemName(r.item))
	local sp = tonumber(r.sp) or 0
	local sk = tonumber(r.sk) or 0
	local craftOk, craftWhy
	if sp <= 0 then
		craftOk, craftWhy = false, "no_sp"
	elseif not e.known then
		craftOk, craftWhy = false, "not_learned"
	else
		craftOk, craftWhy = OpenCraftRecipe(sk, sp)
	end
	if not ahOk then
		if ahWhy == "ah_closed" then
			Print(("拍卖行没打开：打开拍卖行后再点条目，可搜索「%s」"):format(r.name or "?"))
		elseif ahWhy == "ah_fail" or ahWhy == "ah_mode_failed" then
			Print(("拍卖行搜索没触发：「%s」"):format(r.name or "?"))
		end
	end
	if not craftOk then
		if craftWhy == "not_learned" then
			Print(("「%s」还没学会（或没学这个专业），制作面板里选不到"):format(r.name or "?"))
		elseif craftWhy == "no_sp" then
			Print(("「%s」没有配方 ID，制作面板里选不到"):format(r.name or "?"))
		elseif craftWhy == "open_failed" or craftWhy == "no_api" or craftWhy == "no_recipe" then
			Print(("打开制作面板失败：「%s」"):format(r.name or "?"))
		end
	end
end

function ns.ClickVendorRow(_, e)
	if not e or not e.item then return end
	if ns.HideRowCard then ns.HideRowCard() end
	local ok, why = SearchInAH(e.name or ItemName(e.item))
	if not ok then
		if why == "ah_closed" then Print("拍卖行没打开：打开后再点商人物品搜索") else Print("拍卖行搜索没触发：「" .. e.name .. "」") end
	end
	return ok, why
end

-- 0.24.0 选品行选中与操作条：点击行只选中/高亮，不触发搜索、不打开制作面板；
-- 受保护/外部调用只放在操作条按钮的真实 OnClick 回调里。
local function PickKey(mode, e)
	if not e then return nil end
	if mode == "vendor" then return "v:" .. tostring(e.item) end
	local r = e.r or {}
	return "c:" .. tostring(r.sk or "") .. ":" .. tostring(r.sp or "") .. ":" .. tostring(r.item or "")
end

local function IsUnresolvedName(raw)
	return type(raw) ~= "string" or raw == "" or raw:match("^物品%s*#%s*%d+$") ~= nil
end

local function PickName(mode, e)
	if not e then return nil, nil end
	local id = mode == "vendor" and e.item or (e.r and e.r.item)
	local raw = mode == "vendor" and e.name or (e.r and e.r.name)
	if IsUnresolvedName(raw) then
		local resolved = ItemName(id)
		if type(resolved) == "string" and not IsUnresolvedName(resolved) then raw = resolved end
	end
	if IsUnresolvedName(raw) then return nil, id end
	return raw, id
end

local function SearchPickSelection(mode)
	if mode ~= "craft" and mode ~= "vendor" then return end
	local w = ns.window
	if not w or not ns.pickSelection or not ns.pickSelection[mode] or not w.pickSelectedEval then return end
	local name, id = PickName(mode, w.pickSelectedEval)
	if not name then
		Print(("物品名称尚未解析：#%s 暂未搜索；请先查看该物品或稍后名称加载后再点"):format(tostring(id or "?")))
		return
	end
	local ok, why = SearchInAH(name)
	if not ok then
		if why == "ah_closed" then
			if mode == "vendor" then Print("拍卖行没打开：打开后再点「拍卖行搜索」")
			else Print(("拍卖行没打开：打开拍卖行后再点「拍卖行搜索」，可搜索「%s」"):format(name)) end
		elseif why == "ah_fail" or why == "ah_mode_failed" then
			Print(("拍卖行搜索没触发：「%s」"):format(name))
		end
	end
end

local function OpenPickRecipeSelection()
	local w = ns.window
	if not w or not ns.pickSelection or not ns.pickSelection.craft or not w.pickSelectedEval then return end
	local r = w.pickSelectedEval.r
	if not r then return end
	local sp = tonumber(r.sp) or 0
	local sk = tonumber(r.sk) or 0
	if sp <= 0 then
		Print(("「%s」没有配方 ID，制作面板里选不到"):format(r.name or "?"))
		return
	end
	if not w.pickSelectedEval.known then
		Print(("「%s」还没学会（或没学这个专业），制作面板里选不到"):format(r.name or "?"))
		return
	end
	local ok, why = OpenCraftRecipe(sk, sp)
	if not ok then
		if why == "not_learned" then
			Print(("「%s」还没学会（或没学这个专业），制作面板里选不到"):format(r.name or "?"))
		elseif why == "open_failed" or why == "no_api" or why == "no_recipe" then
			Print(("打开制作面板失败：「%s」"):format(r.name or "?"))
		end
	end
end

ns.pickSelection = ns.pickSelection or { craft = nil, vendor = nil }

function ns.ClearPickSelection(mode)
	local sel = ns.pickSelection
	if not sel then return end
	if mode == "craft" or mode == "vendor" then sel[mode] = nil else sel.craft, sel.vendor = nil, nil end
	local w = ns.window
	if not w then return end
	for _, row in ipairs(w.rows or {}) do
		if row.selected then
			row.selected = false
			if row.selBg then row.selBg:Hide() end
		end
	end
	w.pickSelectedEval = nil
	if ns.UpdatePickActionBar then ns.UpdatePickActionBar() end
end

function ns.UpdatePickActionBar()
	local w = ns.window
	if not w or not w.pickActionBar then return end
	local mode = (ns.mode == "craft" or ns.mode == "vendor") and ns.mode or nil
	local sel = ns.pickSelection
	local eval = w.pickSelectedEval
	local active = mode and sel and sel[mode] and eval and PickKey(mode, eval) == sel[mode]
	if not active then
		if w.pickSearchButton and w.pickSearchButton.Disable then w.pickSearchButton:Disable() end
		if w.pickRecipeButton and w.pickRecipeButton.Disable then w.pickRecipeButton:Disable() end
		if w.pickSelectionLabel then w.pickSelectionLabel:SetText("") end
		w.pickSelectionFullName = nil
		if w.pickActionBar.labelHit then w.pickActionBar.labelHit:Hide() end
		w.pickActionBar:Hide()
		return
	end
	local craft = mode == "craft"
	local name = PickName(mode, eval) or "?"
	local labelWidth = craft and 96 or 146
	local searchX = craft and 106 or 152
	w.pickSelectionLabel:SetWidth(labelWidth)
	FitText(w.pickSelectionLabel, "已选：" .. name, labelWidth)
	w.pickSelectionLabel:Show()
	w.pickSelectionFullName = name
	if w.pickActionBar.labelHit then
		w.pickActionBar.labelHit:ClearAllPoints()
		w.pickActionBar.labelHit:SetPoint("TOPLEFT", w.pickActionBar, "TOPLEFT", 2, -1)
		w.pickActionBar.labelHit:SetSize(labelWidth, 20)
		w.pickActionBar.labelHit:Show()
	end
	w.pickSearchButton:ClearAllPoints()
	w.pickSearchButton:SetPoint("TOPLEFT", w.pickActionBar, "TOPLEFT", searchX, -1)
	w.pickSearchButton:Show()
	if w.pickSearchButton.Enable then w.pickSearchButton:Enable() end
	if craft then
		w.pickRecipeButton:ClearAllPoints()
		w.pickRecipeButton:SetPoint("TOPLEFT", w.pickActionBar, "TOPLEFT", 198, -1)
		w.pickRecipeButton:Show()
		if w.pickRecipeButton.Enable then w.pickRecipeButton:Enable() end
	else
		w.pickRecipeButton:Hide()
		if w.pickRecipeButton.Disable then w.pickRecipeButton:Disable() end
	end
	w.pickActionBar:Show()
end

local function SelectPickRow(row)
	local w = ns.window
	if not w or not row or not row.eval or not row.pickKey then return end
	local mode = row.vendor and "vendor" or "craft"
	if ns.mode ~= mode then return end
	ns.pickSelection = ns.pickSelection or {}
	if ns.pickSelection[mode] == row.pickKey then
		ns.ClearPickSelection(mode)
		return
	end
	for _, other in ipairs(w.rows or {}) do
		local selected = other == row
		other.selected = selected
		if other.selBg then if selected then other.selBg:Show() else other.selBg:Hide() end end
	end
	ns.pickSelection[mode] = row.pickKey
	w.pickSelectedEval = row.eval
	GameTooltip:Hide()
	if ns.HideRowCard then ns.HideRowCard() end
	ns.UpdatePickActionBar()
end

-- 0.25.0 今日机会卡动作：选中制造配方并跳到对应页（只改界面与选中，不打开制作面板/不搜索）。
function ns.FocusCraftItem(itemID, sk, sp)
	itemID, sk, sp = PriceNum(itemID), PriceNum(sk), PriceNum(sp)
	local w = ns.window
	if not w then return false, "no_window" end
	if not itemID then return false, "invalid_item" end
	local pm = GetPriceMap(GetSelectedAH())
	local ev = GetEval(pm)
	local target
	for _, e in ipairs(ev) do
		if e.r and e.r.item == itemID and (not sk or sk == 0 or e.r.sk == sk)
			and (not sp or sp == 0 or (PriceNum(e.r.sp) or 0) == sp) then
			target = e
			break
		end
	end
	if not target then
		for _, e in ipairs(ev) do
			if e.r and e.r.item == itemID then target = e; break end
		end
	end
	if not target then return false, "not_found" end
	ns.SetMode("craft")
	ns.view.prof = target.r.sk
	local rows = Filtered(ev)
	local index
	for i, e in ipairs(rows) do if e == target then index = i; break end end
	if not index then
		ns.view.onlyProfit, ns.view.onlyActive, ns.view.onlyTrial, ns.view.onlyMine = false, false, false, false
		rows = Filtered(ev)
		for i, e in ipairs(rows) do if e == target then index = i; break end end
	end
	if not index then return false, "not_found" end
	ns.view.page = math.max(1, math.ceil(index / ROWS_PER_PAGE))
	ns.pickSelection = ns.pickSelection or {}
	ns.pickSelection.craft = PickKey("craft", target)
	ns.Render()
	return true, target
end

function ns.SetMode(mode)
	mode = MODE_ALIAS[mode] or mode
	ns.mode = MODE_VALID[mode] and mode or "today"
	if ns.mode == "craft" or ns.mode == "vendor" then ns.pickTab = ns.mode end
	local w = ns.window
	if not w then return end
	if ns.HideRowCard then ns.HideRowCard() end
	if ns.ClearPickSelection then ns.ClearPickSelection() end
	if ns.SetPageSummary then ns.SetPageSummary(nil) end
	local craft = ns.mode == "craft"
	local vendor = ns.mode == "vendor"
	for modeName, b in pairs(w.modeButtons or {}) do
		local fs = b:GetFontString()
		if fs then
			local selected = modeName == ns.mode or (modeName == "pick" and (craft or vendor))
			if selected then fs:SetTextColor(1, 0.82, 0) else fs:SetTextColor(1, 1, 1) end
		end
	end
	for _, h in pairs(w.headers or {}) do
		if craft then h:Show() else h:Hide() end
	end
	for _, item in ipairs(w.vendorControls or {}) do
		if vendor then item:Show() else item:Hide() end
	end
	for _, h in pairs(w.vendorHeaders or {}) do
		if vendor then h:Show() else h:Hide() end
	end
	for _, item in ipairs({ w.tabBar, w.filter, w.filterLabel, w.filterActive, w.filterActiveLabel,
		w.filterMine, w.filterMineLabel, w.filterTrial, w.filterTrialLabel,
		w.filterAllProf, w.filterAllProfLabel }) do
		if item then
			if craft then item:Show() else item:Hide() end
		end
	end
	for _, row in ipairs(w.rows or {}) do
		for key, fs in pairs(row.fs or {}) do
			fs:ClearAllPoints()
			if craft and CRAFT_FIELD[key] then
				fs:SetPoint("LEFT", row, "LEFT", COL[key] - 8, 0)
				fs:SetWidth(COL_W[key] or 60)
				fs:Show()
			else
				fs:Hide()
			end
		end
		if not (craft or vendor) then row:Hide() end
		if row.consBar and not craft then row.consBar:Hide() end
		if row.selBg and not (craft or vendor) then row.selBg:Hide() end
	end
	if ns.ApplyInventoryMode then ns.ApplyInventoryMode(w, ns.mode == "inventory") end
	if ns.ApplyBusinessMode then ns.ApplyBusinessMode(w, ns.mode == "business") end
	if ns.ApplyWorkflowMode then ns.ApplyWorkflowMode(w, ns.mode) end
	local paged = craft or vendor or ns.mode == "inventory" or ns.mode == "business"
	for _, item in ipairs({ w.prev, w.next, w.pageText, w.note }) do
		if item then if paged then item:Show() else item:Hide() end end
	end
	if w.sub then w.sub:Show() end
	if ns.UpdatePickActionBar then ns.UpdatePickActionBar() end
	if ns.RenderAHSelector then ns.RenderAHSelector() end
	if w:IsShown() then ns.Render() end
end

function ns.SetPageSummary(text, tip)
	local w = ns.window
	if not w or not w.pageSummary then return end
	w.pageSummaryTip = tip
	if text and text ~= "" then
		FitText(w.pageSummary, text, 540)
		w.pageSummary:Show()
		if w.pageSummaryHit then w.pageSummaryHit:Show() end
	else
		w.pageSummary:SetText("")
		w.pageSummary:Hide()
		if w.pageSummaryHit then w.pageSummaryHit:Hide() end
	end
end

local WINDOW_VER = "0.25.0"
local function MakeWindow()
	local w = ns.window
	if w and w._craftVer ~= WINDOW_VER then
		-- 热加载时旧版窗口的控件结构可能不同：隐藏旧窗口重建
		if w.Hide then w:Hide() end
		w = nil
		ns.window = nil
	end
	if not w then
		w = CreateFrame("Frame", "WuxianCraftFrame", UIParent, "BasicFrameTemplateWithInset")
		w._craftVer = WINDOW_VER
		ns.window = w
	end
	w:SetSize(1010, 546)
	w:SetFrameStrata("DIALOG")
	w:ClearAllPoints()
	w:SetPoint("CENTER")
	w:SetMovable(true)
	w:EnableMouse(true)
	w:RegisterForDrag("LeftButton")
	w:SetScript("OnDragStart", w.StartMoving)
	w:SetScript("OnDragStop", w.StopMovingOrSizing)
	w:SetClampedToScreen(true)

	local title = w.TitleText or w:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
	title:ClearAllPoints()
	title:SetPoint("TOPLEFT", w, "TOPLEFT", 14, -7)
	title:SetJustifyH("LEFT")
	title:SetWidth(190)
	title:SetText("无限千金 · 实时行情")
	w.title = title
	-- 三拍卖行选择固定在标题栏右侧；切换只改变查看上下文，不改任何观测数据。
	w.ahButtons = {}
	for i, ah in ipairs({ "horde", "alliance", "neutral" }) do
		local b = CreateFrame("Button", nil, w, "UIPanelButtonTemplate")
		b:SetSize(54, 20)
		b:SetPoint("TOPRIGHT", w, "TOPRIGHT", -14 - (3 - i) * 58, -4)
		b:SetText(AH_LABEL[ah])
		b.ah = ah
		b:SetScript("OnClick", function() ns.SelectAuctionHouse(ah, "manual") end)
		b:SetScript("OnEnter", function(self)
			GameTooltip:SetOwner(self, "ANCHOR_BOTTOM")
			GameTooltip:AddLine("查看" .. AH_LABEL[ah] .. "拍卖行数据")
			GameTooltip:AddLine(IdentityText(), 0.85, 0.85, 0.85, true)
			GameTooltip:Show()
		end)
		b:SetScript("OnLeave", function() GameTooltip:Hide() end)
		w.ahButtons[ah] = b
	end
	if w.CloseButton then
		w.CloseButton:SetScript("OnClick", function()
			if ns.ToggleWindow then ns.ToggleWindow(false) end
		end)
	end

	-- 0.24.0 统一页眉：短功能副标题（左 270）+ 紧凑 AH 异常提示（中 160）+ 页面摘要（右 540）。
	local sub = w.sub or w:CreateFontString(nil, "ARTWORK", "GameFontNormalSmall")
	sub:ClearAllPoints()
	sub:SetPoint("TOPLEFT", w, "TOPLEFT", 14, -25)
	sub:SetJustifyH("LEFT")
	sub:SetWidth(270)
	sub:SetTextColor(0.78, 0.78, 0.78)
	sub:SetText("")
	w.sub = sub
	local ahHint = w.ahHint or w:CreateFontString(nil, "ARTWORK", "GameFontNormalSmall")
	ahHint:ClearAllPoints()
	ahHint:SetPoint("TOPLEFT", w, "TOPLEFT", 290, -25)
	ahHint:SetWidth(160)
	ahHint:SetJustifyH("RIGHT")
	ahHint:SetTextColor(1, 0.75, 0.3)
	ahHint:SetText("")
	ahHint:Hide()
	w.ahHint = ahHint
	local pageSummary = w.pageSummary or w:CreateFontString(nil, "ARTWORK", "GameFontNormalSmall")
	pageSummary:ClearAllPoints()
	pageSummary:SetPoint("TOPRIGHT", w, "TOPRIGHT", -14, -25)
	pageSummary:SetWidth(540)
	pageSummary:SetJustifyH("RIGHT")
	pageSummary:SetTextColor(0.78, 0.78, 0.78)
	pageSummary:SetText("")
	pageSummary:Hide()
	w.pageSummary = pageSummary
	w.craftSummary = pageSummary
	local summaryHit = CreateFrame("Button", nil, w)
	summaryHit:SetSize(540, 18)
	summaryHit:SetPoint("TOPRIGHT", w, "TOPRIGHT", -14, -25)
	summaryHit:Hide()
	summaryHit:SetScript("OnEnter", function(self)
		local tip = w.pageSummaryTip
		if not tip then return end
		GameTooltip:SetOwner(self, "ANCHOR_BOTTOM")
		GameTooltip:AddLine(tip.title or "页面摘要", 1, 0.82, 0.25)
		for _, line in ipairs(tip.lines or {}) do GameTooltip:AddLine(line, 0.85, 0.85, 0.85, true) end
		GameTooltip:Show()
	end)
	summaryHit:SetScript("OnLeave", function() GameTooltip:Hide() end)
	w.pageSummaryHit = summaryHit
	w.modeButtons = {}
	-- 六阶段与标题、AH 选择器各占固定区间；阶段点击只切界面。
	for _, spec in ipairs({ { "today", "今日经营", 214, 70 }, { "pick", "选品", 290, 58 },
		{ "inventory", "备料", 354, 58 }, { "produce", "生产", 418, 58 },
		{ "business", "销售", 482, 58 }, { "review", "复盘", 546, 58 } }) do
		local mode, text, left = spec[1], spec[2], spec[3]
		local b = CreateFrame("Button", nil, w, "UIPanelButtonTemplate")
		b:SetSize(spec[4], 20)
		b:SetPoint("TOPLEFT", w, "TOPLEFT", left, -4)
		b:SetText(text)
		b:SetScript("OnClick", function() ns.SetMode(mode) end)
		w.modeButtons[mode] = b
	end

	-- 专业标签页
	w.tabBar = w.tabBar or CreateFrame("Frame", nil, w)
	w.tabBar:SetPoint("TOPLEFT", w, "TOPLEFT", 14, -56)
	w.tabBar:SetSize(528, 50) -- 7×76 中最后一个标签止于 528，不占右侧筛选区。
	w.tabs = w.tabs or {}
	local function MakeTabs()
		local profs = cache.profs or {}
		for i, p in ipairs(profs) do
			local b = w.tabs[i]
			if not b then
				b = CreateFrame("Button", nil, w.tabBar, "UIPanelButtonTemplate")
				b:SetSize(72, 22)
				local col = (i - 1) % 7
				local row = math.floor((i - 1) / 7)
				b:SetPoint("TOPLEFT", w.tabBar, "TOPLEFT", col * 76, -row * 26)
				b:SetScript("OnClick", function()
					if ns.ClearPickSelection then ns.ClearPickSelection("craft") end
					ns.view.prof = p.sk
					ns.view.page = 1
					ns.Render()
				end)
				w.tabs[i] = b
			end
			b.sk = p.sk
			b:SetText(p.name)
			b:Show()
		end
		for i = #profs + 1, #w.tabs do
			w.tabs[i]:Hide()
		end
	end
	w.MakeTabs = MakeTabs

	-- 只看盈利
	if not w.filter then
		local cb = CreateFrame("CheckButton", nil, w, "UICheckButtonTemplate")
		cb:SetSize(20, 20)
		cb:SetPoint("TOPRIGHT", w, "TOPRIGHT", -24, -56)
		cb:SetScript("OnClick", function(self)
			if ns.ClearPickSelection then ns.ClearPickSelection("craft") end
			ns.view.onlyProfit = self:GetChecked() == true
			ns.view.page = 1
			ns.Render()
		end)
		local lbl = cb:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
		lbl:SetPoint("RIGHT", cb, "LEFT", -2, 0)
		lbl:SetText("只看盈利")
		lbl:SetTextColor(0.9, 0.9, 0.9)
		w.filter = cb
		w.filterLabel = lbl
	end

	-- 只看活跃（咕咕流动性排名 ≥ ACTIVE_RANK）
	if not w.filterActive then
		local cb = CreateFrame("CheckButton", nil, w, "UICheckButtonTemplate")
		cb:SetSize(20, 20)
		cb:SetPoint("TOPRIGHT", w, "TOPRIGHT", -124, -56)
		cb:SetScript("OnClick", function(self)
			if ns.ClearPickSelection then ns.ClearPickSelection("craft") end
			ns.view.onlyActive = self:GetChecked() == true
			ns.view.page = 1
			ns.Render()
		end)
		local lbl = cb:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
		lbl:SetPoint("RIGHT", cb, "LEFT", -2, 0)
		lbl:SetText("只看活跃")
		lbl:SetTextColor(0.9, 0.9, 0.9)
		w.filterActive = cb
		w.filterActiveLabel = lbl
	end

	-- 只看我会做的（IsPlayerSpell(配方 sp) 为真）
	if not w.filterMine then
		local cb = CreateFrame("CheckButton", nil, w, "UICheckButtonTemplate")
		cb:SetSize(20, 20)
		cb:SetPoint("TOPRIGHT", w, "TOPRIGHT", -226, -56)
		cb:SetScript("OnClick", function(self)
			if ns.ClearPickSelection then ns.ClearPickSelection("craft") end
			ns.view.onlyMine = self:GetChecked() == true
			ns.view.page = 1
			ns.Render()
		end)
		local lbl = cb:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
		lbl:SetPoint("RIGHT", cb, "LEFT", -2, 0)
		lbl:SetText("只看我会做")
		lbl:SetTextColor(0.9, 0.9, 0.9)
		w.filterMine = cb
		w.filterMineLabel = lbl
	end

	-- 全部职业（跨专业查看制造配方；简单 toggle，不改变默认专业页签）
	if not w.filterAllProf then
		local cb = CreateFrame("CheckButton", nil, w, "UICheckButtonTemplate")
		cb:SetSize(20, 20)
		cb:SetPoint("TOPRIGHT", w, "TOPRIGHT", -338, -56)
		cb:SetScript("OnClick", function(self)
			if ns.ClearPickSelection then ns.ClearPickSelection("craft") end
			if self:GetChecked() == true then
				ns.view.prof = "_all"
			elseif ns.view.prof == "_all" then
				ns.view.prof = cache.profs[1] and cache.profs[1].sk or nil
			end
			ns.view.page = 1
			ns.Render()
		end)
		local lbl = cb:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
		lbl:SetPoint("RIGHT", cb, "LEFT", -2, 0)
		lbl:SetText("全部职业")
		lbl:SetTextColor(0.9, 0.9, 0.9)
		w.filterAllProf = cb
		w.filterAllProfLabel = lbl
	end

	-- 只看可试（建议试单 1-3 件；冲突/未知需求也可能给 1 件验证，不新增列，放在筛选区第二行右侧）
	if not w.filterTrial then
		local cb = CreateFrame("CheckButton", nil, w, "UICheckButtonTemplate")
		cb:SetSize(20, 20)
		cb:SetPoint("TOPRIGHT", w, "TOPRIGHT", -24, -82)
		cb:SetScript("OnClick", function(self)
			if ns.ClearPickSelection then ns.ClearPickSelection("craft") end
			ns.view.onlyTrial = self:GetChecked() == true
			ns.view.page = 1
			ns.Render()
		end)
		local lbl = cb:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
		lbl:SetPoint("RIGHT", cb, "LEFT", -2, 0)
		lbl:SetText("只看可试")
		lbl:SetTextColor(0.9, 0.9, 0.9)
		w.filterTrial = cb
		w.filterTrialLabel = lbl
	end

	w.vendorControls, w.vendorFilters, w.vendorSettings = {}, {}, {}
	local function VendorText(x, y, text, width)
		local fs = w:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
		fs:SetPoint("TOPLEFT", w, "TOPLEFT", x, y)
		fs:SetText(text)
		fs:SetTextColor(0.80, 0.80, 0.80)
		fs:SetWidth(width)
		FitText(fs, text, width)
		w.vendorControls[#w.vendorControls + 1] = fs
		return fs
	end
	local function VendorInput(key, x, width)
		local box = CreateFrame("EditBox", nil, w, "InputBoxTemplate")
		box:SetSize(width, 20)
		box:SetPoint("TOPLEFT", w, "TOPLEFT", x, -56)
		box:SetAutoFocus(false)
		box:SetJustifyH("LEFT")
		box:SetScript("OnEnterPressed", function(self) self:ClearFocus() end)
		box:SetScript("OnEscapePressed", function(self) self:ClearFocus() end)
		box:SetScript("OnEditFocusLost", function(self)
			local settings = ns.GetVendorSettings()
			local n = tonumber(self:GetText())
			local valid = n ~= nil and n == n and n ~= math.huge and n ~= -math.huge
			if key == "capital" and valid and n > 0 and n < 1e12 then
				settings.capital = math.floor(n * 10000)
			elseif key == "discount" and valid and n > 0 and n <= 1 then
				settings.discount = n
			elseif key == "minMargin" and valid and n >= 0 and n < 1e9 then
				settings.minMargin = math.floor(n)
			else
				self:SetText(key == "capital" and tostring(settings.capital / 10000)
					or key == "discount" and tostring(settings.discount) or tostring(settings.minMargin))
				return
			end
			cache.vendorEval = nil
			if ns.ClearPickSelection then ns.ClearPickSelection("vendor") end
			ns.Render()
		end)
		w.vendorSettings[key] = box
		w.vendorControls[#w.vendorControls + 1] = box
	end
	VendorText(14, -61, "本金(G)", 56)
	VendorInput("capital", 72, 64)
	VendorText(146, -61, "折扣", 32)
	VendorInput("discount", 182, 45)
	VendorText(237, -61, "手续费固定5%", 100)
	VendorText(339, -61, "安全垫(铜)", 77)
	VendorInput("minMargin", 420, 60)
	for _, spec in ipairs({ { "onlyDoable", "只看可做", 14, 90 },
		{ "onlyActive", "只看活跃", 102, 90 },
		{ "onlyMeasuredUnlimited", "只看实测且不限量", 190, 152 },
		{ "onlyManageable", "只看操作量可控", 340, 142 } }) do
		local key, text, x, width = spec[1], spec[2], spec[3], spec[4]
		local cb = CreateFrame("CheckButton", nil, w, "UICheckButtonTemplate")
		cb:SetSize(20, 20)
		cb:SetPoint("TOPLEFT", w, "TOPLEFT", x, -82)
		cb:SetScript("OnClick", function(self)
			if ns.ClearPickSelection then ns.ClearPickSelection("vendor") end
			ns.vendorView[key] = self:GetChecked() == true
			ns.vendorView.page = 1
			ns.Render()
		end)
		local label = cb:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
		label:SetPoint("LEFT", cb, "RIGHT", 2, 0)
		FitText(label, text, width - 24)
		cb.label = label
		w.vendorFilters[key] = cb
		w.vendorControls[#w.vendorControls + 1] = cb
	end
	w.vendorHeaders = {}
	for _, spec in ipairs({ { "name", "物品(估/实·限)", 14, 112, 0 },
		{ "cost", "折后/原价", 134, 120, 0 }, { "price", "最低/贴边", 262, 120, 0 },
		{ "profit", "单件净利", 390, 64, 0 }, { "roi", "ROI", 458, 52, 0 },
		{ "padding", "保本/安全垫%", 518, 160, 0 }, { "units", "保守日销/在售", 686, 120, 0 },
		{ "consDaily", "保守日利", 814, 108, 0 }, { "batch", "批量风险", 930, 68, 0 } }) do
		local key, text, x, width = spec[1], spec[2], spec[3], spec[4]
		local h = CreateFrame("Button", nil, w)
		h:SetSize(width, 18)
		h:SetPoint("TOPLEFT", w, "TOPLEFT", x, HEADER_Y)
		h.fs = h:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
		h.fs:SetPoint("LEFT", h, "LEFT", 0, 0)
		FitText(h.fs, text, width)
		if key ~= "batch" then
			h:SetScript("OnClick", function()
				if ns.ClearPickSelection then ns.ClearPickSelection("vendor") end
				if ns.vendorView.sort == key then ns.vendorView.desc = not ns.vendorView.desc
				else ns.vendorView.sort, ns.vendorView.desc = key, key ~= "name" end
				ns.vendorView.page = 1
				ns.Render()
			end)
		end
		w.vendorHeaders[key] = h
	end

	-- 表头（8 个决策列，可点击排序；趋势/价源/公式进悬停卡）
	w.headers = w.headers or {}
	for _, key in ipairs(CRAFT_FIELDS) do
		local h = w.headers[key]
		if not h then
			h = CreateFrame("Button", nil, w)
			h:SetSize(COL_W[key], 18)
			h:SetPoint("TOPLEFT", w, "TOPLEFT", COL[key], HEADER_Y)
			local fs = h:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
			fs:SetPoint("LEFT", h, "LEFT", 0, 0)
			h.fs = fs
			h.fs:SetText(SORT_LABELS[key])
			h:SetScript("OnClick", function()
				if ns.ClearPickSelection then ns.ClearPickSelection("craft") end
				local view = ns.view
				if view.sort == key then
					view.desc = not view.desc
				else
					view.sort = key
					view.desc = (key ~= "name")
				end
				view.page = 1
				ns.Render()
			end)
			h:SetScript("OnEnter", function() h.hover = true; ns.RenderHeaders() end)
			h:SetScript("OnLeave", function() h.hover = false; ns.RenderHeaders() end)
			w.headers[key] = h
		end
	end
	-- 旧版价源表头不再显示（vendor 使用自己的 vendorHeaders）。
	if w.srcHeader and w.srcHeader.Hide then w.srcHeader:Hide() end

	-- 数据行（trend 仅作为商人套利单元格复用，不在制造表显示）
	w.rows = w.rows or {}
	local fieldOf = { "name", "cost", "price", "profit", "roi", "qty", "active", "consDaily", "trend" }
	for i = 1, ROWS_PER_PAGE do
		local row = w.rows[i]
		if not row then
			row = CreateFrame("Button", nil, w)
			row:SetPoint("TOPLEFT", w, "TOPLEFT", 8, ROW_START_Y - (i - 1) * ROW_PITCH)
			row:SetSize(994, 22)
			row.bg = row:CreateTexture(nil, "BACKGROUND")
			row.bg:SetAllPoints()
			row.bg:SetColorTexture(1, 1, 1, 0.08)
			row.bg:Hide()
			row.selBg = row.selBg or row:CreateTexture(nil, "BACKGROUND", nil, 1)
			row.selBg:SetAllPoints()
			row.selBg:SetColorTexture(0.25, 0.42, 0.65, 0.30)
			row.selBg:Hide()
			row.fs = {}
			for _, key in ipairs(fieldOf) do
				local fs = row:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
				fs:SetPoint("LEFT", row, "LEFT", COL[key] - 8, 0)
				fs:SetText("")
				row.fs[key] = fs
			end
			row:SetScript("OnEnter", function(self)
				if self.eval then
					self.bg:Show()
					ns.ShowRowTooltip(self, self.eval, ns._pm)
					if self.nameTruncated and self.nameFull and self.nameFull ~= "" then
						local quality = self.eval.r and self.eval.r.q or self.eval.q or 1
						local qr, qg, qb = QualityColor(quality)
						GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
						GameTooltip:AddLine(self.nameFull, qr, qg, qb, true)
						GameTooltip:Show()
					end
				end
			end)
			row:SetScript("OnLeave", function(self)
				self.bg:Hide()
				GameTooltip:Hide()
				if ns.HideRowCard then ns.HideRowCard() end
			end)
			w.rows[i] = row
		end
		-- 0.24.0：行点击只选中/高亮并显示选中行操作条，不触发搜索或制作面板。
		row.consBar = row.consBar or row:CreateTexture(nil, "BACKGROUND")
		row.consBar:SetPoint("BOTTOMLEFT", row, "BOTTOMLEFT", COL.consDaily - 8, 0)
		row.consBar:SetSize(0, 1)
		row.consBar:SetColorTexture(0.098, 0.620, 0.439, 1)
		row.consBar:Hide()
		row:SetScript("OnClick", function(self)
			if self.eval and self.pickKey then SelectPickRow(self) end
		end)
	end

	-- 选中行操作条（选品两子页共用；无选中行隐藏且按钮禁用；受保护调用只在按钮 OnClick）
	if not w.pickActionBar then
		local bar = CreateFrame("Frame", nil, w)
		bar:SetPoint("TOPLEFT", w, "TOPLEFT", 552, -82)
		bar:SetSize(270, 22)
		bar.bg = bar:CreateTexture(nil, "BACKGROUND")
		bar.bg:SetAllPoints()
		bar.bg:SetColorTexture(0.10, 0.13, 0.18, 0.90)
		local label = bar:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
		label:SetPoint("LEFT", bar, "LEFT", 4, 0)
		label:SetWidth(146)
		label:SetJustifyH("LEFT")
		label:SetWordWrap(false)
		label:SetTextColor(0.92, 0.94, 0.96)
		bar.label = label
		local labelHit = CreateFrame("Button", nil, bar)
		labelHit:SetPoint("TOPLEFT", bar, "TOPLEFT", 2, -1)
		labelHit:SetSize(146, 20)
		labelHit:SetScript("OnEnter", function(self)
			local text = ns.window and ns.window.pickSelectionFullName
			if not text then return end
			GameTooltip:SetOwner(self, "ANCHOR_BOTTOM")
			GameTooltip:AddLine(text, 0.92, 0.94, 0.96, true)
			GameTooltip:Show()
		end)
		labelHit:SetScript("OnLeave", function() GameTooltip:Hide() end)
		labelHit:Hide()
		bar.labelHit = labelHit
		local search = CreateFrame("Button", nil, bar, "UIPanelButtonTemplate")
		search:SetSize(88, 20)
		search:SetPoint("TOPLEFT", bar, "TOPLEFT", 106, -1)
		search:SetText("拍卖行搜索")
		if search.Disable then search:Disable() end
		search:SetScript("OnClick", function()
			SearchPickSelection(ns.mode)
		end)
		search:SetScript("OnEnter", function(self)
			GameTooltip:SetOwner(self, "ANCHOR_BOTTOM")
			GameTooltip:AddLine("在已打开的拍卖行搜索选中物品", 0.85, 0.85, 0.85, true)
			GameTooltip:AddLine("未打开拍卖行时只提示，不自动打开；不打开制作面板。", 0.7, 0.7, 0.7, true)
			GameTooltip:Show()
		end)
		search:SetScript("OnLeave", function() GameTooltip:Hide() end)
		bar.search = search
		local recipe = CreateFrame("Button", nil, bar, "UIPanelButtonTemplate")
		recipe:SetSize(62, 20)
		recipe:SetPoint("TOPLEFT", bar, "TOPLEFT", 198, -1)
		recipe:SetText("看配方")
		if recipe.Disable then recipe:Disable() end
		recipe:SetScript("OnClick", function()
			OpenPickRecipeSelection()
		end)
		recipe:SetScript("OnEnter", function(self)
			GameTooltip:SetOwner(self, "ANCHOR_BOTTOM")
			GameTooltip:AddLine("打开制作面板并选中选中行配方", 0.85, 0.85, 0.85, true)
			GameTooltip:AddLine("已学配方才会打开；未学/缺配方 ID 只提示。", 0.7, 0.7, 0.7, true)
			GameTooltip:Show()
		end)
		recipe:SetScript("OnLeave", function() GameTooltip:Hide() end)
		bar.recipe = recipe
		bar:Hide()
		w.pickActionBar = bar
		w.pickSelectionLabel = label
		w.pickSearchButton = search
		w.pickRecipeButton = recipe
	end

	-- 翻页
	if not w.prev then
		local prev = CreateFrame("Button", nil, w, "UIPanelButtonTemplate")
		prev:SetSize(70, 22)
		prev:SetPoint("BOTTOMLEFT", w, "BOTTOMLEFT", 14, 14)
		prev:SetText("上一页")
		prev:SetScript("OnClick", function()
			local view = (ns.mode == "vendor" and ns.vendorView)
				or (ns.mode == "inventory" and ns.inventoryView)
				or (ns.mode == "business" and ns.businessView) or ns.view
			if view.page > 1 then
				if ns.ClearPickSelection then ns.ClearPickSelection(ns.mode) end
				view.page = view.page - 1
				ns.Render()
			end
		end)
		w.prev = prev
	end
	if not w.next then
		local nextb = CreateFrame("Button", nil, w, "UIPanelButtonTemplate")
		nextb:SetSize(70, 22)
		nextb:SetPoint("BOTTOMRIGHT", w, "BOTTOMRIGHT", -14, 14)
		nextb:SetText("下一页")
		nextb:SetScript("OnClick", function()
			local view = (ns.mode == "vendor" and ns.vendorView)
				or (ns.mode == "inventory" and ns.inventoryView)
				or (ns.mode == "business" and ns.businessView) or ns.view
			if view.page < (view.pages or 1) then
				if ns.ClearPickSelection then ns.ClearPickSelection(ns.mode) end
				view.page = view.page + 1
				ns.Render()
			end
		end)
		w.next = nextb
	end
	if not w.pageText then
		local pt = w:CreateFontString(nil, "ARTWORK", "GameFontHighlightSmall")
		pt:SetPoint("BOTTOM", w, "BOTTOM", 0, 20)
		pt:SetText("")
		w.pageText = pt
	end
	if not w.note then
		local note = w:CreateFontString(nil, "ARTWORK", "GameFontNormalSmall")
		note:SetPoint("BOTTOMLEFT", w, "BOTTOMLEFT", 14, 44)
		note:SetPoint("BOTTOMRIGHT", w, "BOTTOMRIGHT", -14, 44)
		note:SetJustifyH("LEFT")
		note:SetTextColor(0.7, 0.7, 0.7)
		note:SetText("")
		w.note = note
	end

w:EnableMouseWheel(true)
	w:SetScript("OnMouseWheel", function(_, delta)
		if delta > 0 then
			if w.prev then w.prev:Click() end
		else
			if w.next then w.next:Click() end
		end
	end)

	w:Hide()
	ns.SetMode(ns.mode)
	return w
end
function ns.RenderAHSelector()
	local w = ns.window
	if not w then return end
	local selected = GetSelectedAH()
	if w.title then
		w.title:SetText(FitText(w.title, "无限千金 · " .. AH_LABEL[selected] .. "拍卖行", 190))
	end
	for ah, button in pairs(w.ahButtons or {}) do
		local fs = button:GetFontString()
		if fs then
			if ah == selected then fs:SetTextColor(1, 0.82, 0) else fs:SetTextColor(1, 1, 1) end
		end
	end
	if w.ahHint then
		local info = ns.auctionHouse or ns.DetectAuctionHouse()
		local hint = ""
		if info and info.source == "fallback" then
			hint = info.ah and ("位置未知·回退" .. AH_LABEL[info.ah]) or "位置未知·无阵营"
		elseif not info or info.source == "unknown" or not info.ah then
			hint = "注意：拍卖行未识别"
		end
		if hint ~= "" then
			FitText(w.ahHint, hint, 160)
			w.ahHint:Show()
		else
			w.ahHint:SetText("")
			w.ahHint:Hide()
		end
	end
end

function ns.RenderHeaders()
	local w = ns.window
	if not w then return end
	for key, h in pairs(w.headers) do
		local fs = h and h.fs
		if fs then
			if ns.view.sort == key then fs:SetTextColor(1, 0.82, 0)
			elseif h.hover then fs:SetTextColor(1, 1, 1)
			else fs:SetTextColor(0.8, 0.8, 0.8) end
		end
	end
end

-- 实时价覆盖统计：只有本拍卖行搜索/扫描算实时；Auctionator 本地库不再计入任何来源。
local function LiveSummary(pm)
	local tracked = cache.trackedList or {}
	local liveN, scanN, ahN, absentN = 0, 0, 0, 0
	for _, id in ipairs(tracked) do
		local rec = pm[id]
		if rec then
			if rec.src == "ah" then liveN = liveN + 1; ahN = ahN + 1
			elseif rec.src == "scan" then liveN = liveN + 1; scanN = scanN + 1
			elseif rec.src == "scan0" then absentN = absentN + 1 end
		end
	end
	return liveN, #tracked, scanN, ahN, absentN
end

local function SyncCount(db, ah)
	local n = 0
	local bucket = type(db.hist) == "table" and db.hist[ah] or nil
	for _, h in pairs(bucket or {}) do
		if type(h) == "table" and #h > n then n = #h end
	end
	return n
end

function VendorMoney(v)
	if not v then return "—" end
	if math.abs(v) < 100 then return ("%.2f铜"):format(v) end
	return MoneyStr(v)
end

local function FillVendorRow(row, e)
	local function put(col, text, color, compact, ultra)
		local fs = row.fs[VENDOR_FIELDS[col]]
		color = color or GREY
		fs:ClearAllPoints()
		fs:SetPoint("LEFT", row, "LEFT", VENDOR_COL[col] - 8, 0)
		fs:SetWidth(VENDOR_W[col])
		if col == "name" then
			FitText(fs, text, VENDOR_W[col])
		else
			FitCellText(fs, VENDOR_W[col], text, compact, ultra)
		end
		fs:SetTextColor(color[1], color[2], color[3])
		fs:Show()
	end
	local function pair(a, b, prefix)
		local p = prefix or ""
		return VendorMoney(a) .. "/" .. p .. VendorMoney(b),
			TightMoney(a) .. "/" .. p .. TightMoney(b),
			TightMoney(a, true) .. "/" .. p .. TightMoney(b, true)
	end
	local cr, cg, cb = QualityColor(e.q or 1)
	local stockMark = e.source ~= "measured" and "种子待实测·估算" or (e.limited and "实测·限量" or "实测·不限量")
	local pq = e.priceQuality
	if pq and pq.state == "stale" then stockMark = stockMark .. "·旧价" .. tostring(pq.shortAge or "?")
	elseif pq and pq.state == "outlier" then stockMark = stockMark .. "·异常" .. tostring(pq.shortAge or "?")
	elseif pq and pq.state == "fresh" then
		stockMark = stockMark .. "·" .. tostring(pq.sourceName or "?") .. tostring(pq.shortAge or "?")
	elseif pq and pq.state == "missing" then stockMark = stockMark .. "·缺价" end
	row.nameFull = e.name or ""
	local fullNameText = ("%s(%d) %s"):format(e.name, e.stack, stockMark)
	put("name", fullNameText, { cr, cg, cb })
	row.nameTruncated = row.fs.name.GetText(row.fs.name) ~= fullNameText
	local cf, cc, cu = pair(e.cost, e.original, "原")
	put("cost", cf, nil, cc, cu)
	if e.price > 0 then
		local pf, pc, pu = pair(e.price, e.edge)
		put("price", pf, GREY, pc, pu)
	else
		put("price", "—/—", GREY)
	end
	local profitCol = e.profit and e.profit > 0 and GREEN or RED
	local roiFull = e.roi and ("%.1f%%"):format(e.roi) or "—"
	local roiTight = e.roi and (math.abs(e.roi) >= 1e4 and ("%.1f万%%"):format(e.roi / 1e4) or roiFull) or "—"
	put("profit", VendorMoney(e.profit) .. "/" .. roiFull, profitCol,
		TightMoney(e.profit) .. "/" .. roiTight, TightMoney(e.profit, true) .. "/" .. roiTight)
	local padSign = e.padding ~= nil and (e.padding >= 0 and "+" or "") or ""
	local padFull = e.padding ~= nil and (padSign .. VendorMoney(e.padding)) or "—"
	local padCompact = e.padding ~= nil and (padSign .. TightMoney(e.padding)) or "—"
	local padBare = e.padding ~= nil and (padSign .. TightMoney(e.padding, true)) or "—"
	local pctFull = e.paddingPct and ("(%.1f%%)"):format(e.paddingPct) or ""
	local pctTight = e.paddingPct and ("(" .. TightPct(e.paddingPct) .. ")") or ""
	put("padding", VendorMoney(e.breakEven) .. "/" .. padFull .. pctFull, profitCol,
		TightMoney(e.breakEven) .. "/" .. padCompact .. pctFull,
		TightMoney(e.breakEven, true) .. "/" .. padBare .. pctTight)
	put("units", (e.units and ShortQty(e.units) or "—") .. "/" .. ShortQty(e.qty))
	if e.trusted ~= false and not e.lowConfidence and e.daily and e.daily > 0 then
		put("consDaily", ShortMoney(e.daily), GREEN)
	else
		put("consDaily", "数据不足", e.lowConfidence and RED or GREY)
	end
	local riskCol, riskName = RED, "红"
	if e.risk == "yellow" then riskCol, riskName = ORANGE, "黄" elseif e.risk == "green" then riskCol, riskName = GREEN, "绿" end
	put("batch", e.trialGroups .. "组·" .. riskName, riskCol)
end

local function RenderVendor(w)
	local ah = GetSelectedAH()
	local pm = GetPriceMap(ah)
	ns._pm = pm
	local settings = ns.GetVendorSettings()
	w.vendorSettings.capital:SetText(tostring(settings.capital / 10000))
	w.vendorSettings.discount:SetText(tostring(settings.discount))
	w.vendorSettings.minMargin:SetText(tostring(settings.minMargin))
	for key, cb in pairs(w.vendorFilters) do cb:SetChecked(ns.vendorView[key] == true) end
	local eval = ns.GetVendorEval(pm, settings, ah)
	local sum = eval.summary
	local vmeta = type(pm) == "table" and type(pm.meta) == "table" and pm.meta or {}
	local vSnapText = tostring(vmeta.snapshotText or "时间未知")
	local vSnapAge = tostring(vmeta.snapshotAgeText or "时间未知")
	local vSnapFresh = vmeta.snapshotFresh == true
	FitText(w.sub, "选品 · 商人套利 · 快照" .. vSnapAge, 270)
	if ns.SetPageSummary then
		ns.SetPageSummary(("可做 %d/%d · 保守日利 %s · 首批占用 %s"):format(
				sum.doable, sum.total, sum.doable > 0 and ShortMoney(sum.daily) or "数据不足", ShortMoney(sum.occupied)), {
			title = "商人套利摘要",
			lines = {
				("可信容量 %s · 日操作 %.1f组 · 距1000G %s"):format(
					ShortMoney(sum.capacity), sum.dailyGroups or 0, ShortMoney(sum.gap)),
				("行情快照 %s（%s）· %s"):format(vSnapText, vSnapAge,
					vSnapFresh and "新鲜" or "较旧；先开拍卖行刷新行情/更新数据"),
				("实测 %d/%d（其余为种子估算）· 旧价/异常价不做机会；首批仅验证成交，不自动购买。"):format(
					sum.measured or 0, sum.total),
				"首批只验证成交，不是满仓、复利或承诺收益；押金/上架费/撤单损耗未计。",
				IdentityText(),
			},
		})
	end
	for key, h in pairs(w.vendorHeaders) do
		if h.fs then
			if ns.vendorView.sort == key then h.fs:SetTextColor(1, 0.82, 0) else h.fs:SetTextColor(0.80, 0.80, 0.80) end
		end
	end
	local rows = ns.FilteredVendors()
	local view = ns.vendorView
	view.pages = math.max(1, math.ceil(#rows / ROWS_PER_PAGE))
	view.page = math.max(1, math.min(view.pages, view.page or 1))
	local first = (view.page - 1) * ROWS_PER_PAGE
	local selKey = ns.pickSelection and ns.pickSelection.vendor
	local visible = {}
	local selectedEval = nil
	for i = 1, ROWS_PER_PAGE do
		local row = w.rows[i]
		local e = rows[first + i]
		row.eval, row.vendor = e, e and true or nil
		row.pickKey = e and PickKey("vendor", e) or nil
		row.selected = false
		row:Show()
		for _, fs in pairs(row.fs) do
			fs:Hide()
			fs:SetText("")
		end
		if row.consBar then row.consBar:Hide() end
		if not e then
			row.eval, row.vendor, row.pickKey = nil, nil, nil
			if row.selBg then row.selBg:Hide() end
			row:Hide()
		else
			FillVendorRow(row, e)
			if selKey and row.pickKey == selKey then
				row.selected = true
				selectedEval = e
				if row.selBg then row.selBg:Show() else row.selBg = nil end
			elseif row.selBg then row.selBg:Hide() end
			visible[row.pickKey] = true
		end
	end
	if selKey and not visible[selKey] then
		ns.pickSelection.vendor = nil
		w.pickSelectedEval = nil
	elseif selectedEval then
		w.pickSelectedEval = selectedEval
	end
	if ns.UpdatePickActionBar then ns.UpdatePickActionBar() end
	local latestMeasured
	for _, row in ipairs(eval.rows or {}) do
		local at = tonumber(row.observedAt)
		if row.source == "measured" and at and (not latestMeasured or at > latestMeasured) then latestMeasured = at end
	end
	local source = sum.measured > 0
		and (("实测 %d/%d"):format(sum.measured, sum.total)
			.. (latestMeasured and (" · 最近实测 " .. PriceAgeText(math.max(0, time() - latestMeasured))) or ""))
		or "种子待实测（估算）"
	local vStale = vSnapFresh and "" or " · 旧价·先开拍卖行刷新行情"
	FitText(w.note, ("行情快照 %s（%s）%s · 商人 %d 种（%s）· 首批仅验证成交，不自动购买；选中行后点「拍卖行搜索」"):format(
		vSnapText, vSnapAge, vStale, sum.total, source), 990)
	w.pageText:SetText(("第 %d / %d 页 · 显示 %d 种"):format(view.page, view.pages, #rows))
end

function ns.Render(force)
	local w = ns.window
	if not w or (not force and not w:IsShown()) then return end
	-- 报告只在本次刷新内共享；离开 Render 后即失效，不跨事件缓存业务或库存快照。
	local reports = {}
	if ns.HideRowCard then ns.HideRowCard() end
	if ns.RenderAHSelector then ns.RenderAHSelector() end
	if ns.mode == "today" or ns.mode == "produce" or ns.mode == "review" then
		if ns.RenderWorkflow then ns.RenderWorkflow(w, reports) end
		return
	end
	local d = EnsureData()
	if not d then
		w.sub:SetText("没有数据：在电脑上运行 skills/wuxian-craft/build_craft.py 生成 WuxianCraft_Data.lua 后重载")
		if ns.SetPageSummary then ns.SetPageSummary(nil) end
		return
	end
	if ns.mode == "inventory" then
		if ns.RenderInventory then ns.RenderInventory(w, reports) end
		return
	end
	if ns.mode == "business" then
		if ns.RenderBusiness then ns.RenderBusiness(w, reports) end
		return
	end
	if ns.mode == "vendor" then
		RenderVendor(w)
		return
	end
	w.MakeTabs()
	w.filter:SetChecked(ns.view.onlyProfit == true)
	if w.filterActive then w.filterActive:SetChecked(ns.view.onlyActive == true) end
	if w.filterTrial then w.filterTrial:SetChecked(ns.view.onlyTrial == true) end
	if w.filterMine then w.filterMine:SetChecked(ns.view.onlyMine == true) end
	if w.filterAllProf then w.filterAllProf:SetChecked(ns.view.prof == "_all") end

	local ah = GetSelectedAH()
	local pm = GetPriceMap(ah)
	RecordHistory(pm, ah)
	ns._pm = pm
	local ev = GetEval(pm)
	local rows, all = Filtered(ev)
	local view = ns.view
	local now = time()
	if view.sort == "trend" or view.sort == "src" then view.sort, view.desc = "profit", true end

	local profName = view.prof == "_all" and "全部职业" or tostring(view.prof or "")
	if view.prof ~= "_all" then
		for _, p in ipairs(cache.profs or {}) do
			if p.sk == view.prof then profName = p.name end
		end
	end
	local total = #all
	local profitCount = 0
	for _, e in ipairs(all) do
		if (e.profit or -1) > 0 then profitCount = profitCount + 1 end
	end
	local liveN, trackedN, scanN, ahN = LiveSummary(pm)
	local meta = pm.meta or {}
	local parts = {}
	if scanN > 0 and meta.scanT then parts[#parts + 1] = "扫描 " .. TimeHM(meta.scanT) end
	if ahN > 0 and meta.ownT then parts[#parts + 1] = "搜索 " .. TimeHM(meta.ownT) end
	local srcInfo = #parts > 0 and table.concat(parts, " · ") or ("咕咕 " .. tostring(pm.observed or "未抓"))
	local histN = SyncCount(GetDB(), pm.ah)
	local craftSummary = ns.Dashboard and ns.Dashboard.CraftSummary and ns.Dashboard.CraftSummary(all) or { maxDaily = 0 }
	local bestText, summaryText = "", "暂无实时机会"
	if craftSummary.profitBest then
		local best = craftSummary.profitBest
		local dailyText = best.consDaily and best.consDaily > 0 and ShortMoney(best.consDaily) or "数据不足"
		bestText = ("最赚 %s · 单件利 %s · 保守日利 %s · 利润率 %s · 可试 %s件 ｜ ")
			:format(best.r and best.r.name or "—", MoneyStr(best.profit),
				dailyText, ShortPct(best.roi), tostring(best.trialItems or "—"))
		summaryText = ("最赚 %s · 保守日利 %s · 可试 %s件"):format(
			best.r and best.r.name or "—", dailyText, tostring(best.trialItems or "—"))
	else
		bestText = "暂无实时机会（需新鲜非异常价 + 可信保守日利）｜ "
	end
	local snapText = meta.snapshotText and ("快照 " .. tostring(meta.snapshotText)
		.. "（" .. tostring(meta.snapshotAgeText or "时间未知") .. "）") or "快照时间未知"
	local craftMeta = (IdentityText() .. " · %s · 实时 %d/%d 种（%s）· 同步记录 %d/%d 次 · 手续费 %d%% · 盈利 %d/%d 条 · %s"):format(
		profName, liveN, trackedN, srcInfo, histN, HIST_MAX, math.floor((d.feeRate or 0.05) * 100 + 0.5), profitCount, total, snapText)
	FitText(w.sub, "选品 · 制造配方 · " .. profName, 270)
	if ns.SetPageSummary then
		ns.SetPageSummary(summaryText, {
			title = "选品摘要",
			lines = {
				bestText .. craftMeta,
				("行情%s · 旧价/异常价只作参考，不生成目标/可买/最赚信号；旧价先开拍卖行刷新行情。"):format(
					meta.snapshotFresh and "新鲜" or "较旧"),
				"当前表 8 列：物品|成本|售价|利润|利润率|在售|活跃|保守日利；库存可做/最近FIFO成本/最近销售/7日参考见悬停卡。",
				"点击行只选中并高亮，再用操作条「拍卖行搜索」或「看配方」；不自动搜索/打开制作面板。",
				("保守日利为可信估算；可试单最多%d件。"):format(TRIAL_MAX),
			},
		})
	end

	for _, t in ipairs(w.tabs) do
		local f = t and t:GetFontString()
		if f then
			if t.sk == view.prof then
				f:SetTextColor(1, 0.82, 0)
			else
				f:SetTextColor(1, 1, 1)
			end
		end
	end

	local pages = math.max(1, math.ceil(#rows / ROWS_PER_PAGE))
	if view.page > pages then view.page = pages end
	if view.page < 1 then view.page = 1 end
	view.pages = pages

	local first = (view.page - 1) * ROWS_PER_PAGE
	local selKey = ns.pickSelection and ns.pickSelection.craft
	local visible = {}
	local selectedEval = nil
	for i = 1, ROWS_PER_PAGE do
		local row = w.rows[i]
		local e = rows[first + i]
		row.eval, row.vendor = e, nil
		row.pickKey = e and PickKey("craft", e) or nil
		row.selected = false
		local fs = row.fs
		if not e then
			row:Hide()
			if row.consBar then row.consBar:Hide() end
			if row.selBg then row.selBg:Hide() end
			for _, cell in pairs(fs) do cell:SetText("") end
		else
			row:Show()
			for key, cell in pairs(fs) do
				if CRAFT_FIELD[key] then cell:Show() else cell:Hide() end
			end
			local r = e.r
			local cr, cg, cb = QualityColor(r.q or 1)
			local fullName = r.name or ""
			local shownName = FitText(fs.name, fullName, COL_W.name)
			row.nameFull, row.nameTruncated = fullName, shownName ~= fullName
			fs.name:SetTextColor(cr, cg, cb)
			if e.bad then
				fs.cost:SetText("?"); fs.cost:SetTextColor(0.85, 0.85, 0.85)
				fs.price:SetText("?"); fs.price:SetTextColor(1, 1, 1)
				fs.profit:SetText("?"); fs.profit:SetTextColor(RED[1], RED[2], RED[3])
				fs.roi:SetText("?"); fs.roi:SetTextColor(RED[1], RED[2], RED[3])
				fs.qty:SetText("?"); fs.qty:SetTextColor(0.85, 0.85, 0.85)
			else
				FitCellText(fs.cost, COL_W.cost, MoneyStr(e.cost), TightMoney(e.cost))
				fs.cost:SetTextColor(0.85, 0.85, 0.85)
				local priceText, priceCol = MoneyStr(e.price), { 1, 1, 1 }
				local priceCompact, priceUltra = TightMoney(e.price), TightMoney(e.price, true)
				local pq = e.priceQuality
				if pq and pq.state == "stale" then
					local marker = "旧价" .. tostring(pq.shortAge or "?")
					priceText, priceCompact, priceUltra = marker .. " " .. priceText, marker .. TightMoney(e.price), "旧价" .. TightMoney(e.price, true)
					priceCol = ORANGE
				elseif pq and pq.state == "outlier" then
					local marker = "异常" .. tostring(pq.shortAge or "?")
					priceText, priceCompact, priceUltra = marker .. " " .. priceText, marker .. TightMoney(e.price), "异常" .. TightMoney(e.price, true)
					priceCol = ORANGE
				elseif pq and pq.state == "missing" then
					priceText, priceCompact, priceUltra = "缺价", "缺价", "缺价"
					priceCol = RED
				elseif pq and pq.state == "fresh" then
					local marker = tostring(pq.sourceName or "") .. tostring(pq.shortAge or "")
					priceText = marker .. " " .. priceText
					priceCompact = marker .. TightMoney(e.price)
					priceUltra = tostring(pq.sourceName or "") .. TightMoney(e.price, true)
				end
				FitCellText(fs.price, COL_W.price, priceText, priceCompact, priceUltra)
				fs.price:SetTextColor(priceCol[1], priceCol[2], priceCol[3])
				local pr = e.profit or 0
				local pc = pr > 0 and GREEN or RED
				FitCellText(fs.profit, COL_W.profit, MoneyStr(pr), TightMoney(pr))
				fs.profit:SetTextColor(pc[1], pc[2], pc[3])
				local roiText = ShortPct(e.roi or 0)
				FitCellText(fs.roi, COL_W.roi, roiText, roiText)
				fs.roi:SetTextColor(pc[1], pc[2], pc[3])
				FitCellText(fs.qty, COL_W.qty, tostring(e.qty or 0), TightQty(e.qty or 0))
				fs.qty:SetTextColor(0.85, 0.85, 0.85)
			end
			if e.active and e.active > 0 then
				local atxt = "成" .. ShortQty(e.active)
				if e.actDays then atxt = atxt .. " 库" .. DaysStr(e.actDays) end
				fs.active:SetText(atxt)
				local ac = GREY
				if e.actDays then
					if e.actDays <= 1 then ac = GREEN elseif e.actDays <= 3 then ac = SOFT end
				end
				fs.active:SetTextColor(ac[1], ac[2], ac[3])
			elseif e.tv == 0 then
				fs.active:SetText("无成交")
				fs.active:SetTextColor(0.85, 0.5, 0.5)
			else
				fs.active:SetText("—")
				fs.active:SetTextColor(GREY[1], GREY[2], GREY[3])
			end
			local consTxt, consCol
			if not e.lowConfidence and e.trusted ~= false and e.consDaily and e.consDaily > 0 then
				consTxt, consCol = ConservativeCellText(e.consDaily, e.trial), GREEN
			else
				consTxt, consCol = "数据不足", e.lowConfidence and RED or GREY
			end
			fs.consDaily:SetText(consTxt)
			fs.consDaily:SetTextColor(consCol[1], consCol[2], consCol[3])
			visible[row.pickKey] = true
			if selKey and row.pickKey == selKey then
				row.selected = true
				selectedEval = e
				if row.selBg then row.selBg:Show() end
			elseif row.selBg then row.selBg:Hide() end
		end
		if row.consBar then
			local ratio = e and (craftSummary.maxDaily or 0) > 0 and (tonumber(e.consDaily) or 0) / craftSummary.maxDaily or 0
			row.consBar:SetWidth(COL_W.consDaily * math.max(0, math.min(1, ratio)))
			if e and ratio > 0 then row.consBar:Show() else row.consBar:Hide() end
		end
		if row.bg then row.bg:Hide() end
	end
	if selKey and not visible[selKey] then
		ns.pickSelection.craft = nil
		w.pickSelectedEval = nil
	elseif selectedEval then
		w.pickSelectedEval = selectedEval
	end
	if ns.UpdatePickActionBar then ns.UpdatePickActionBar() end

	w.pageText:SetText(("第 %d / %d 页"):format(view.page, pages))
	local craftSnapAge = tostring(meta.snapshotAgeText or "时间未知")
	local craftStale = meta.snapshotFresh == true and "" or "·旧价·先开拍卖行刷新行情"
	FitText(w.note, ("排序：%s %s · 显示 %d/%d · 旧价/异常价仅参考 · 保守日利仅可信 · 快照%s%s · 悬停看详情"):format(
		SORT_LABELS[view.sort] or tostring(view.sort), SortDirText(view.sort, view.desc), #rows, total,
		craftSnapAge, craftStale), 990)
	ns.RenderHeaders()
end

local function ToggleWindow(show)
	local w = ns.window
	if not w then return end
	if show == nil then show = not w:IsShown() end
	if show then
		w:Show()
		ns.Render()
	else
		GameTooltip:Hide()
		if ns.HideRowCard then ns.HideRowCard() end
		if ns.ClearPickSelection then ns.ClearPickSelection() end
		if ns.CloseInventoryTransient then ns.CloseInventoryTransient() end
		w:Hide()
	end
end
ns.ToggleWindow = ToggleWindow

-- ============================ 拍卖行标题栏按钮（开关窗口） ============================
-- 窗口不会自己弹出：拍卖行标题栏有「无限千金」按钮，点一下开、再点一下关；关窗口也可以点窗口右上角 X。
local function PositionAHButton(btn)
	local ah = rawget(_G, "AuctionHouseFrame")
	if type(ah) ~= "table" or not btn then return end
	local dfBtn = rawget(_G, "DFProfAHScanButton")
	btn:ClearAllPoints()
	if type(dfBtn) == "table" and type(dfBtn.GetPoint) == "function" then
		btn:SetPoint("RIGHT", dfBtn, "LEFT", -6, 0)
	else
		local cb = ah.CloseButton
		if type(cb) == "table" then
			btn:SetPoint("RIGHT", cb, "LEFT", -8, 0)
		else
			btn:SetPoint("TOPRIGHT", ah, "TOPRIGHT", -40, -4)
		end
	end
	if btn.SetFrameLevel and ah.GetFrameLevel then
		local lv = (ah:GetFrameLevel() or 1) + 12
		local cb = ah.CloseButton
		if type(cb) == "table" and cb.GetFrameLevel then lv = math.max(lv, cb:GetFrameLevel() or 0) end
		if type(dfBtn) == "table" and dfBtn.GetFrameLevel then lv = math.max(lv, dfBtn:GetFrameLevel() or 0) end
		pcall(btn.SetFrameLevel, btn, lv)
	end
end

function ns.EnsureAHButton()
	local ah = rawget(_G, "AuctionHouseFrame")
	if type(ah) ~= "table" or type(_G.CreateFrame) ~= "function" then return nil end
	local btn = ns.ahButton
	if btn and btn:GetParent() ~= ah then btn = nil end
	if not btn then
		local ok, b = pcall(_G.CreateFrame, "Button", "WuxianCraftAHButton", ah, "UIPanelButtonTemplate")
		if not ok or type(b) ~= "table" then return nil end
		btn = b
		ns.ahButton = btn
		btn:SetSize(92, 24)
		btn:SetText("无限千金")
		if type(btn.SetMotionScriptsWhileDisabled) == "function" then pcall(btn.SetMotionScriptsWhileDisabled, btn, true) end
		btn:SetScript("OnClick", function()
			if ns.window then ToggleWindow() end
		end)
		btn:SetScript("OnEnter", function(self)
			GameTooltip:SetOwner(self, "ANCHOR_BOTTOM")
			GameTooltip:AddLine("无限千金")
			GameTooltip:AddLine("已学专业制造配方的实时利润表\n点击打开 / 关闭窗口", 0.85, 0.85, 0.85, true)
			GameTooltip:Show()
		end)
		btn:SetScript("OnLeave", function() GameTooltip:Hide() end)
	end
	PositionAHButton(btn)
	btn:Show()
	return btn
end

local function RefreshAHButton()
	ns.EnsureAHButton()
	if C_Timer and C_Timer.After then
		-- 无限副本手册的扫描按钮可能晚一点才建好：再摆一次到它左边
		C_Timer.After(0.6, function() pcall(ns.EnsureAHButton) end)
	end
end

-- 小地图圆环按钮（圈圈样式参照无限工坊 WoWBridge/Minimap.lua）：不打开拍卖行也能开/关窗口。
-- 左键开/关；按住左键拖动可绕小地图移动，角度存 WuxianCraftDB.minimapAngle。
local LAUNCHER_DEFAULT_ANGLE = 180
local LAUNCHER_ICON = "Interface\\Icons\\INV_Misc_Coin_01"
local launcherAtan2 = math.atan2 or math.atan

local function LauncherAngle()
	local db = rawget(_G, "WuxianCraftDB")
	if type(db) ~= "table" then db = ns.db end
	local a = type(db) == "table" and tonumber(db.minimapAngle) or nil
	if not a or a ~= a or a == math.huge or a == -math.huge then return LAUNCHER_DEFAULT_ANGLE end
	return a % 360
end

local function PlaceLauncher(btn, angleDeg)
	local mm = rawget(_G, "Minimap")
	if type(mm) ~= "table" or type(btn) ~= "table" then return end
	local angle = math.rad(angleDeg or LauncherAngle())
	local radius = mm:GetWidth() / 2 + 5
	btn:ClearAllPoints()
	btn:SetPoint("CENTER", mm, "CENTER", math.cos(angle) * radius, math.sin(angle) * radius)
end

local function LauncherDragging(btn)
	local mm = rawget(_G, "Minimap")
	if type(mm) ~= "table" or not mm.GetCenter or not mm.GetEffectiveScale then return end
	local mx, my = mm:GetCenter()
	local px, py = GetCursorPosition()
	local scale = mm:GetEffectiveScale()
	if not (mx and my and px and py and scale and scale > 0) then return end
	local angle = math.deg(launcherAtan2(py / scale - my, px / scale - mx)) % 360
	local db = GetDB()
	db.minimapAngle = math.floor(angle + 0.5)
	PlaceLauncher(btn, db.minimapAngle)
end

function ns.EnsureLauncher()
	local mm = rawget(_G, "Minimap")
	if type(mm) ~= "table" then return nil end
	-- 旧版红色「利」按钮（0.9.4 及以前，父级 UIParent）热加载时就地隐藏
	local old = rawget(_G, "WuxianCraftLauncher")
	if type(old) == "table" and old.Hide and old.GetParent and old:GetParent() == UIParent then
		pcall(old.Hide, old)
	end
	local btn = ns.launcher
	if btn and btn.GetParent and (btn:GetParent() ~= mm or not btn.back) then
		if btn.Hide then pcall(btn.Hide, btn) end
		btn = nil
		ns.launcher = nil
	end
	if not btn then
		local ex = rawget(_G, "WuxianCraftMinimapButton")
		if type(ex) == "table" and ex.GetParent and ex:GetParent() == mm and ex.back then
			btn = ex
			ns.launcher = btn
		end
	end
	if not btn then
		local ok, b = pcall(_G.CreateFrame, "Button", "WuxianCraftMinimapButton", mm)
		if not ok or type(b) ~= "table" then return nil end
		btn = b
		ns.launcher = btn
		btn:SetSize(31, 31)
		btn:SetFrameStrata("MEDIUM")
		btn:SetFrameLevel(8)
		btn:RegisterForClicks("LeftButtonUp")
		btn:RegisterForDrag("LeftButton")
		btn:SetHighlightTexture("Interface\\Minimap\\UI-Minimap-ZoomButton-Highlight")
		local back = btn:CreateTexture(nil, "BACKGROUND")
		back:SetSize(20, 20)
		back:SetTexture("Interface\\Minimap\\UI-Minimap-Background")
		back:SetPoint("TOPLEFT", btn, "TOPLEFT", 7, -5)
		local icon = btn:CreateTexture(nil, "ARTWORK")
		icon:SetSize(20, 20)
		icon:SetTexture(LAUNCHER_ICON)
		icon:SetPoint("CENTER", back, "CENTER")
		local border = btn:CreateTexture(nil, "OVERLAY")
		border:SetSize(53, 53)
		border:SetTexture("Interface\\Minimap\\MiniMap-TrackingBorder")
		border:SetPoint("TOPLEFT", btn, "TOPLEFT")
		btn.back = back
		btn.icon = icon
		btn.border = border
		btn:SetScript("OnClick", function()
			if ns.window then ToggleWindow() end
		end)
		btn:SetScript("OnEnter", function(self)
			GameTooltip:SetOwner(self, "ANCHOR_LEFT")
			GameTooltip:AddLine("无限千金")
			GameTooltip:AddLine("已学专业制造配方的实时利润表\n点击打开 / 关闭窗口（也可 /zzlr）\n按住拖动可绕小地图移动", 0.85, 0.85, 0.85, true)
			GameTooltip:Show()
		end)
		btn:SetScript("OnLeave", function() GameTooltip:Hide() end)
		btn:SetScript("OnDragStart", function(self)
			GameTooltip:Hide()
			self:SetScript("OnUpdate", LauncherDragging)
		end)
		btn:SetScript("OnDragStop", function(self)
			self:SetScript("OnUpdate", nil)
		end)
	end
	PlaceLauncher(btn, LauncherAngle())
	btn:Show()
	return btn
end

-- ============================ 自动同步（整服扫描） ============================
local function StopAutoTicker()
	if ns._autoTicker then
		ns._autoTicker:Cancel()
		ns._autoTicker = nil
	end
end

local function LatestTaggedSnapshot(ah)
	local best
	for _, tag in pairs(GetDB().scanTags) do
		if type(tag) == "table" and tag.ah == ah then
			local t = tonumber(tag.t) or 0
			if not best or t > best then best = t end
		end
	end
	return best
end
ns.LatestTaggedSnapshot = LatestTaggedSnapshot

local function SetSyncStatus(ah, ok, reason)
	local status = GetDB().syncStatus
	status[ah] = { ok = ok and true or false, reason = reason or "", at = time() }
end

local function ReadScanStatus()
	local S = GetScanner()
	if not S or type(S.FullScanStatus) ~= "function" then return nil end
	local ok, status = pcall(S.FullScanStatus)
	return ok and type(status) == "table" and status or nil
end

local function ClearScanPending(reason)
	local pending = ns.scanPending
	if not pending then return false end
	ns.scanPending = nil
	SetSyncStatus(pending.ah, false, reason or "cancelled")
	return true
end
ns.ClearScanPending = ClearScanPending

-- startedAt 只采用扫描器的代次时间；AutoSync 的本地请求时间另存 requestedAt。
-- 同一 pending 首次收到 scanning 时补记 startedAt；代次改变则放弃旧上下文并按当前位置重建。
local function RememberScanContext(origin, startedAt)
	startedAt = tonumber(startedAt)
	local pending = ns.scanPending
	if pending then
		if not startedAt or pending.startedAt == startedAt then return pending end
		if not pending.startedAt then
			pending.startedAt = startedAt
			return pending
		end
		ns.scanPending = nil
	end
	local info = ns.RefreshAuctionHouseIdentity(false)
	if not info.ah then return nil end
	ns.scanPending = { ah = info.ah, origin = origin or "external", startedAt = startedAt,
		requestedAt = time(), source = info.source, detail = info.detail }
	return ns.scanPending
end
ns.RememberScanContext = RememberScanContext

local function TagPendingScanIfComplete(status)
	local pending = ns.scanPending
	if not pending then return false end
	status = status or ReadScanStatus()
	if type(status) ~= "table" or status.status ~= "complete" then return false end
	local observedAt = tonumber(status.observedAt)
	if not observedAt then
		-- 完成却没有可归属的快照时间：本次上下文作废并记录原因，绝不猜测。
		ClearScanPending("missing_observed_at")
		return false
	end
	-- complete 不带代次时间：快照早于本次扫描的起点就说明它是旧完成，不是本次扫描的结果。
	-- 保留 pending 等真正的完成通知，绝不给旧 observedAt 打标签。
	local floor = tonumber(pending.startedAt) or tonumber(pending.requestedAt)
	if floor and observedAt < floor then return false end
	-- 先清 pending：一次完成通知只结算一次，之后重复的 complete 一律忽略。
	ns.scanPending = nil
	local tagged = ns.TagScanSnapshot(observedAt, pending.ah, pending.origin)
	SetSyncStatus(pending.ah, tagged, tagged and "complete" or "tag_conflict")
	return tagged
end
ns.TagPendingScanIfComplete = TagPendingScanIfComplete

function ns.AutoSyncNow(manual)
	local S = GetScanner()
	if not S or type(S.StartScan) ~= "function" then return false, "no_scanner" end
	-- 拍卖行没开就不触发（ReplicateItems 要拍卖行开着才有回包；否则白白占掉无限副本手册的冷却）
	local ah = rawget(_G, "AuctionHouseFrame")
	if not (type(ah) == "table" and type(ah.IsShown) == "function" and ah:IsShown()) then
		return false, "ah_closed"
	end
	local info = ns.RefreshAuctionHouseIdentity(false)
	local physical = NormalizeAH(info.ah)
	if not physical then return false, "unverified" end
	if type(S.CanStartScan) == "function" then
		local ok, why, left = S.CanStartScan()
		if not ok then
			SetSyncStatus(physical, false, why or "cannot")
			return false, why or "cannot"
		end
	end
	if not manual then
		local obsT = LatestTaggedSnapshot(physical)
		if obsT and (time() - obsT) < AUTO_SYNC_AGE then
			SetSyncStatus(physical, true, "fresh")
			return false, "fresh"
		end
	end
	-- 在调用前建立上下文：扫描器可能同步通知状态变化；失败/拒绝则立即撤回。
	local pending = { ah = physical, origin = manual and "manual" or "auto", requestedAt = time(),
		source = info.source, detail = info.detail }
	ns.scanPending = pending
	local ok, res = pcall(S.StartScan)
	if ok and res ~= false then
		SetSyncStatus(physical, true, "started")
		Print(manual and ("开始同步" .. AH_LABEL[physical] .. "拍卖行最新行情（整服扫描）…")
			or ("拍卖行已开：自动同步" .. AH_LABEL[physical] .. "拍卖行最新行情（整服扫描）…"))
		return true
	end
	if ns.scanPending == pending then ns.scanPending = nil end
	local why = ok and tostring(res) or "error"
	SetSyncStatus(physical, false, why)
	return false, why
end

local function CancelAutoSync()
	if ns._autoSyncTimer then
		ns._autoSyncTimer:Cancel()
		ns._autoSyncTimer = nil
	end
end

-- 自动同步不是开框必需动作：等拍卖行界面稳定后再发整服扫描请求；手动同步仍立即执行。
local function ScheduleAutoSync()
	CancelAutoSync()
	ns._autoSyncTimer = C_Timer.After(AUTO_OPEN_DELAY, function()
		ns._autoSyncTimer = nil
		local ah = rawget(_G, "AuctionHouseFrame")
		if type(ah) == "table" and type(ah.IsShown) == "function" and ah:IsShown() then
			ns.AutoSyncNow(false)
		end
	end)
end

local function StartAutoTicker()
	if ns._autoTicker then return end
	ns._autoTicker = C_Timer.NewTicker(AUTO_TICK, function()
		local ah = rawget(_G, "AuctionHouseFrame")
		if not (type(ah) == "table" and type(ah.IsShown) == "function" and ah:IsShown()) then
			StopAutoTicker()
			return
		end
		ns.AutoSyncNow(false)
	end)
end

-- 扫描快照变化 / 打开时：记录历史（窗口没开也记），开着就重画
function ns.OnScanData(pm)
	local d = EnsureData()
	if not d then return end
	TagPendingScanIfComplete()
	pm = pm or GetPriceMap()
	cache.priceMap = pm
	cache.priceMapAH = pm.ah
	cache.evalMap = nil
	cache.eval = nil
	cache.chain = nil
	cache.chainMap = nil
	cache.chainAH = nil
	cache.chainData = nil
	RecordHistory(pm, pm.ah)
	ns._pm = pm
	if ns.window and ns.window:IsShown() then ns.ScheduleRender(0.4) end
end

-- 扫描器可能在同一轮连续通知多次：合并成一次延后的价格重算/记历史。
function ns.ScheduleScanData(delay)
	if ns._scanDataTimer then ns._scanDataTimer:Cancel() end
	ns._scanDataTimer = C_Timer.After(delay or SCAN_DATA_DELAY, function()
		ns._scanDataTimer = nil
		InvalidatePrices()
		ns.OnScanData()
	end)
end

function ns.OnScannerChanged(id, reason)
	local status = ReadScanStatus()
	if type(status) == "table" then
		local name = status.status
		if name == "scanning" or name == "processing" then
			-- 只有扫描器确实在进行中才建立上下文；代次（startedAt）变了就按当前位置重建，
			-- 否则残留的旧 pending 会把下一次扫描记到上一家拍卖行。
			RememberScanContext("external", status.startedAt)
		elseif name == "complete" then
			TagPendingScanIfComplete(status)
		else
			-- failed / cancelled / noresponse / unavailable / incomplete / unverified / ready：
			-- 本次扫描已终结，撤回上下文并记录原因，等下一次扫描重新识别拍卖行。
			ClearScanPending(tostring(name or "unknown"))
		end
	end
	ns.ScheduleScanData()
end

local function HookScanner()
	EnsureData()
	local S = GetScanner()
	if S and type(S.OnChanged) == "function" and not ns._dfHooked then
		local ok = pcall(S.OnChanged, function(id, reason) ns.OnScannerChanged(id, reason) end)
		if ok then ns._dfHooked = true end
	end
end

-- 仅响应玩家已打开的商人。整次读取成功后才提交，绝不购买、拾取或确认。
function ns.CollectMerchant()
	local frame = rawget(_G, "MerchantFrame")
	if type(frame) ~= "table" or type(frame.IsShown) ~= "function" or not frame:IsShown() then
		ns.vendorCollectStatus = { ok = false, reason = "merchant_closed", at = time() }
		return { ok = false, reason = "merchant_closed" }
	end
	local cf = rawget(_G, "C_MerchantFrame")
	local infoFn = cf and cf.GetItemInfo
	local linkFn = rawget(_G, "GetMerchantItemLink")
	local itemAPI = rawget(_G, "C_Item")
	local idFn = itemAPI and itemAPI.GetItemInfoInstant
	local infoItemFn = itemAPI and itemAPI.GetItemInfo
	if type(infoFn) ~= "function" or type(linkFn) ~= "function"
		or type(idFn) ~= "function" or type(infoItemFn) ~= "function" then
		ns.vendorCollectStatus = { ok = false, reason = "api_unavailable", at = time() }
		return { ok = false, reason = "api_unavailable" }
	end
	local npc = rawget(_G, "UnitName")
	local okNPC, merchantName = false, nil
	if type(npc) == "function" then
		okNPC, merchantName = pcall(npc, "npc")
	end
	merchantName = okNPC and merchantName or "商人"
	local items = {}
	-- 当前客户端没有公开数量 API：只读当前页空位为止，最多 100 次，不翻页/购买。
	for i = 1, 100 do
		local okLink, link = pcall(linkFn, i)
		if not okLink or type(link) ~= "string" or link == "" then break end
		local ok, info = pcall(infoFn, i)
		if not ok or type(info) ~= "table" then
			ns.vendorCollectStatus = { ok = false, reason = "read_failed", at = time() }
			return { ok = false, reason = "read_failed" }
		end
		local rawPrice = tonumber(info.price)
		local buyStack = tonumber(info.stackCount)
		local available = tonumber(info.numAvailable)
		if not rawPrice or rawPrice <= 0 or not buyStack or buyStack <= 0 then
			ns.vendorCollectStatus = { ok = false, reason = "non_copper_or_invalid", at = time() }
			return { ok = false, reason = "non_copper_or_invalid" }
		end
		local okID, id = pcall(idFn, link)
		id = tonumber(id)
		if not okID or not id or id <= 0 then
			ns.vendorCollectStatus = { ok = false, reason = "read_failed", at = time() }
			return { ok = false, reason = "read_failed" }
		end
		local okItem, _, _, quality, _, _, _, _, maxStack, _, _, sellPrice = pcall(infoItemFn, link)
		local stack = math.max(1, math.floor(okItem and tonumber(maxStack) or buyStack))
		local sell = okItem and tonumber(sellPrice) or 0
		if not available then available = -1 end
		available = math.floor(available)
		items[id] = {
			item = id, name = tostring(info.name or ("物品#" .. id)), q = tonumber(quality) or 1,
			icon = tonumber(info.texture) or 0, stack = stack, sell = sell, original = sell * 4,
			price = rawPrice / buyStack, rawPrice = rawPrice, buyStack = buyStack,
			available = available, limited = available >= 0, vendor = merchantName,
			observedAt = time(), source = "measured",
		}
	end
	local db = GetDB()
	db.vendors = type(db.vendors) == "table" and db.vendors or {}
	db.vendors.items = type(db.vendors.items) == "table" and db.vendors.items or {}
	for id, record in pairs(items) do db.vendors.items[id] = record end
	local collected = 0
	for _ in pairs(items) do collected = collected + 1 end
	db.vendors.lastStatus = { ok = collected > 0, reason = collected > 0 and "ok" or "no_valid_items",
		count = collected, at = time(), vendor = merchantName }
	ns.vendorCollectStatus = db.vendors.lastStatus
	ns.vendorRevision = (ns.vendorRevision or 0) + 1
	EnsureData()
	InvalidatePrices()
	if ns.window and ns.window:IsShown() then ns.ScheduleRender(0.1) end
	return { ok = collected > 0, count = collected, reason = collected > 0 and "ok" or "no_valid_items" }
end

-- ============================ 斜杠命令 ============================
SLASH_WUXIANCRAFT1 = "/wuxiancraft"
SLASH_WUXIANCRAFT2 = "/zzlr"
SlashCmdList["WUXIANCRAFT"] = function(msg)
	msg = string.match(msg or "", "^%s*(.-)%s*$")
	local cmd = string.lower(msg or "")
	if cmd == "商人" or cmd == "vendor" then
		ns.SetMode("vendor")
		ToggleWindow(true)
	elseif cmd == "销售" or cmd == "经营" or cmd == "business" or cmd == "sales" then
		ns.SetMode("business")
		ToggleWindow(true)
	elseif cmd == "库存" or cmd == "inventory" or cmd == "备料" or cmd == "stock" then
		ns.SetMode("inventory")
		ToggleWindow(true)
	elseif cmd == "制造" or cmd == "craft" then
		ns.SetMode("craft")
		ToggleWindow(true)
	elseif cmd == "选品" or cmd == "pick" then
		ns.SetMode(ns.pickTab or "craft")
		ToggleWindow(true)
	elseif cmd == "今日" or cmd == "home" or cmd == "today" then
		ns.SetMode("today")
		ToggleWindow(true)
	elseif cmd == "生产" or cmd == "produce" then
		ns.SetMode("produce")
		ToggleWindow(true)
	elseif cmd == "复盘" or cmd == "review" then
		ns.SetMode("review")
		ToggleWindow(true)
	elseif cmd == "" or cmd == "show" then
		ToggleWindow()
	elseif cmd == "status" or cmd == "数据" then
		local d = EnsureData()
		if d then
			local ah = GetSelectedAH()
			local pm = GetPriceMap(ah)
			RecordHistory(pm, ah)
			local liveN, trackedN, scanN, ahN, absentN = LiveSummary(pm)
			local ev = GetEval(pm)
			local pos = 0
			for _, e in ipairs(ev) do
				if (e.profit or -1) > 0 then pos = pos + 1 end
			end
			local meta = pm.meta or {}
			Print(IdentityText())
			Print(("关注物品 %d 种 · 实时价 %d（本拍卖行扫描 %d / 本拍卖行搜索 %d）· 无挂单 %d · 剩咕咕 %d"):format(
				trackedN, liveN, scanN, ahN, absentN, trackedN - liveN - absentN))
			Print(("整服扫描 %s · 你搜索记录 %s · 咕咕快照（%s）%s · 同步记录 %d/%d 次 · 配方 %d 条（盈利 %d）"):format(
				meta.scanT and AgeStr(meta.scanT) or "无", meta.ownT and AgeStr(meta.ownT) or "无",
				AH_LABEL[ah], tostring(MarketObserved(ah) or "无"), SyncCount(GetDB(), ah), HIST_MAX, #ev, pos))
			local sync = GetDB().syncStatus[ah]
			if sync then
				Print(("本拍卖行同步状态：%s · %s"):format(sync.ok and "已触发" or "无新数据", tostring(sync.reason or "")))
			end
			local rej = GetDB().scanRejections
			local last = rej and rej[#rej]
			if last then
				Print(("最近一次丢弃的扫描快照：%s（期望 %s，实际 %s）"):format(
					tostring(last.reason), tostring(last.expected), tostring(last.actual or "未打标签")))
			end
			local tvN, tvZero, actN = 0, 0, 0
			for _, id in ipairs(cache.trackedList or {}) do
				local it = MarketItem(id, ah)
				if it then
					if it.tv ~= nil then tvN = tvN + 1 end
					if it.tv == 0 then tvZero = tvZero + 1 end
					if (it.tr or 0) >= ACTIVE_RANK then actN = actN + 1 end
				end
			end
			Print(("咕咕活跃：排名≥%d 的 %d/%d 种 · 已抓成交额 %d 种（无成交 %d）· 表头「活跃」按外部日成交排序，「保守日利」按可信保守估算排序"):format(
				ACTIVE_RANK, actN, #(cache.trackedList or {}), tvN, tvZero))
			local kp, kstr = {}, {}
			for _, e in ipairs(ev) do
				local sk = e.r.sk
				local b = kp[sk] or { 0, 0 }
				b[2] = b[2] + 1
				if e.known then b[1] = b[1] + 1 end
				kp[sk] = b
			end
			for _, p in ipairs(cache.profs or {}) do
				local b = kp[p.sk]
				if b then kstr[#kstr + 1] = ("%s %d/%d"):format(p.name, b[1], b[2]) end
			end
			local vev = ns.GetVendorEval(pm, nil, ah)
			local s = vev.summary
			local status = ns.vendorCollectStatus or (GetDB().vendors and GetDB().vendors.lastStatus)
			local statusText = status and ((status.reason or "?") .. " · " .. AgeStr(status.at)) or "未采集"
			Print(("商人（%s 拍卖行价）%d 种 · 实测 %d · 可做 %d · 保守日利 %s · 首批占用 %s · 距1000G %s · 最近采集 %s"):format(
				AH_LABEL[ah], s.total, s.measured, s.doable, ShortMoney(s.daily), ShortMoney(s.occupied), ShortMoney(s.gap), statusText))
			Print(("只看我会做的：已学配方 %s 条（按配方法术 IsPlayerSpell 判定；勾顶部「只看我会做」）"):format(table.concat(kstr, " · ")))
		else
			Print("没有数据：先在电脑上运行 skills/wuxian-craft/build_craft.py")
		end
	elseif cmd == "sync" or cmd == "同步" then
		local ok, why = ns.AutoSyncNow(true)
		if not ok then
			local reasons = { cooldown = "冷却中（无限副本手册限 15 分钟一次）", inProgress = "正在扫描中",
				no_scanner = "没有无限副本手册扫描器", fresh = "已经是最新", unavailable = "扫描接口不可用",
				ah_closed = "拍卖行要先打开（开着拍卖行才能扫描）", buffer = "拍卖行缓存还没好",
				unverified = "当前拍卖行未识别（位置与阵营都未知）" }
			-- 拒绝时不借用其他拍卖行的数据，只说明本拍卖行没有新数据。
			Print("本拍卖行无新数据：" .. (reasons[why] or tostring(why)))
		end
	else
		Print("用法：/zzlr 开关 · /zzlr 今日 / 选品 / 制造 / 商人 / 备料 / 生产 / 销售 / 复盘 · /zzlr 数据 看行情统计 · /zzlr 同步 扫描（拍卖行要开着）")
	end
end

-- ============================ 给 Agent 的入口 ============================
WB:Expose("toggle", function()
	ToggleWindow()
	return { shown = ns.window:IsShown() }
end, "开关无限千金窗口，返回现在开着没有")

WB:Expose("report", function(args)
	local d = EnsureData()
	if not d then return { data = false } end
	local ah = NormalizeAH(type(args) == "table" and args.ah) or GetSelectedAH()
	local pm = GetPriceMap(ah)
	RecordHistory(pm, ah)
	local ev = GetEval(pm)
	local rows = Filtered(ev)
	local out = { data = true, ah = ah, market = AH_MARKET_KEY[ah], observed = MarketObserved(ah),
		identity = IdentityText(), total = #rows, prof = ns.view.prof, sort = ns.view.sort,
		hist = SyncCount(GetDB(), ah), top = {} }
	for i, e in ipairs(rows) do
		if i > 10 then break end
		local r = e.r
		local sl = RowSource(e, time())
		out.top[i] = { item = r.item, name = r.name, cost = e.cost, price = e.price, profit = e.profit,
			roi = e.roi, qty = e.qty, spec = r.spec, src = sl,
			live = e.live, absent = e.absent, gg = e.gg, total = e.total,
			rank = e.rank, tv = e.tv, du = e.du, actDays = e.actDays, pot = e.pot, sp = e.sp, known = e.known,
			priceChg = e.tr and e.tr.priceChg or nil, qtyChg = e.tr and e.tr.qtyChg or nil,
			conservativePrice = e.consPrice, conservativePriceSource = e.consPriceSource,
			conservativeProfit = e.consProfit, conservativeUnits = e.consUnits,
			conservativeDaily = e.consDaily, trial = e.trial, trialItems = e.trialItems,
			lowConfidence = e.lowConfidence,
			conservativeReason = e.consReason }
	end
	return out
end, "无限千金摘要（按拍卖行）：当前专业/排序下的前 10 条（该拍卖行实时价重算后的成本/售价/净利润/利润率/价源/趋势）；args: {ah='horde'|'alliance'|'neutral'}，默认当前选中/识别拍卖行")

WB:Expose("live", function(args)
	local d = EnsureData()
	if not d then return { data = false } end
	local ah = NormalizeAH(type(args) == "table" and args.ah) or GetSelectedAH()
	local pm = GetPriceMap(ah)
	RecordHistory(pm, ah)
	local liveN, trackedN, scanN, ahN, absentN = LiveSummary(pm)
	local meta = pm.meta or {}
	local S = GetScanner()
	local db = GetDB()
	local histBucket = db.hist[ah] or {}
	local ownBucket = db.live[ah] or {}
	local histItems, histMax = 0, 0
	for id, h in pairs(histBucket) do
		if ns.tracked and ns.tracked[id] then
			histItems = histItems + 1
			if #h > histMax then histMax = #h end
		end
	end
	local actRank, tvKnown, tvZero = 0, 0, 0
	for id in pairs(ns.tracked or {}) do
		local it = MarketItem(id, ah)
		if it then
			if (it.tr or 0) >= ACTIVE_RANK then actRank = actRank + 1 end
			if it.tv ~= nil then tvKnown = tvKnown + 1 end
			if it.tv == 0 then tvZero = tvZero + 1 end
		end
	end
	local knownN, totalN = 0, 0
	for _, r in ipairs(d.rows or {}) do
		totalN = totalN + 1
		local sp = tonumber(r.sp) or 0
		if sp == 0 or IsPlayerSpell(sp) then knownN = knownN + 1 end
	end
	local conservativeN, trialN, lowN = 0, 0, 0
	for _, e in ipairs(EvalAll(pm, ah)) do
		if e.consDaily and e.consDaily > 0 then conservativeN = conservativeN + 1 end
		if (e.trial or 0) > 0 then trialN = trialN + 1 end
		if e.lowConfidence then lowN = lowN + 1 end
	end
	local ownCount = 0
	for _ in pairs(ownBucket) do ownCount = ownCount + 1 end
	return {
		data = true, ah = ah, market = AH_MARKET_KEY[ah], identity = IdentityText(),
		tracked = trackedN, live = liveN, scan = scanN, search = ahN, absent = absentN,
		gg = trackedN - liveN - absentN,
		scanT = meta.scanT, ownT = meta.ownT, observed = MarketObserved(ah),
		marketMissing = MarketMissing(ah),
		scanner = S ~= nil,
		ownCount = ownCount,
		histItems = histItems, histMax = histMax, histMaxAllowed = HIST_MAX,
		activeRank = actRank, activeRankMin = ACTIVE_RANK, tvKnown = tvKnown, tvZero = tvZero,
		conservativeKnown = conservativeN, trialReady = trialN, conservativeLowConfidence = lowN,
		conservative = { undercut = CONSERVATIVE_UNDERCUT, demandShare = CONSERVATIVE_DEMAND_SHARE,
			stockShare = CONSERVATIVE_STOCK_SHARE, minStockDays = MIN_TRUST_STOCK_DAYS, trialMax = TRIAL_MAX },
		mineKnown = knownN, mineTotal = totalN,
	}
end, "指定拍卖行的实时价覆盖：关注物品数、本拍卖行扫描/搜索/无挂单/咕咕数量、同步历史次数与时间、咕咕活跃数据覆盖；args: {ah}，默认当前选中/识别拍卖行。Auctionator 本地价不作为任何来源")

WB:Expose("sync", function(args)
	local ah = NormalizeAH(type(args) == "table" and args.ah)
	local ok, why = ns.AutoSyncNow(true)
	return { started = ok, reason = why or "", now = time(), ah = ah or GetSelectedAH() }
end, "立即开始一次整服行情扫描（无限副本手册；限冷却，拍卖行需要开着）；只同步当前物理拍卖行并按其打标签")

WB:Expose("trend", function(args)
	local id = type(args) == "table" and tonumber(args.item) or nil
	if not id then return { ok = false, why = "need args.item (item id)" } end
	local ah = NormalizeAH(type(args) == "table" and args.ah) or GetSelectedAH()
	local h = HistoryOf(id, ah) or {}
	local out = { ok = true, item = id, ah = ah, market = AH_MARKET_KEY[ah], name = ItemName(id), count = #h, hist = {} }
	for i = 1, #h do
		out.hist[i] = { t = h[i].t, p = h[i].p, q = h[i].q }
	end
	local tr = TrendOf(id, ah)
	if tr then
		out.trend = { n = tr.n, priceChg = tr.priceChg, qtyChg = tr.qtyChg, priceVsAvg = tr.priceVsAvg,
			qtyVsAvg = tr.qtyVsAvg, avgP = tr.avgP, avgQ = tr.avgQ, pmin = tr.pmin, pmax = tr.pmax,
			ups = tr.ups, downs = tr.downs, windowDays = tr.windowDays, windowStart = tr.windowStart,
			windowCount = tr.windowCount, scanCount = tr.scanCount, samples = {} }
		for i, sample in ipairs(tr.samples or {}) do
			out.trend.samples[i] = { t = sample.t, p = sample.p, q = sample.q }
		end
	end
	return out
end, "某个物品在指定拍卖行的同步历史（最近最多 11 次：时间/最低价/在售量）与趋势；args: {item, ah}")

WB:Expose("active", function(args)
	local d = EnsureData()
	if not d then return { data = false } end
	local ah = NormalizeAH(type(args) == "table" and args.ah) or GetSelectedAH()
	local pm = GetPriceMap(ah)
	RecordHistory(pm, ah)
	local ev = GetEval(pm)
	local minRank = type(args) == "table" and tonumber(args.minRank) or 0
	local prof = type(args) == "table" and tonumber(args.prof) or nil
	local mine = type(args) == "table" and args.mine and true or false
	local limit = type(args) == "table" and tonumber(args.limit) or 15
	local sortKey = type(args) == "table" and args.sort == "conservative" and "conservativeDaily" or "potential"
	local list = {}
	for _, e in ipairs(ev) do
		if (e.profit or -1) > 0 and (e.rank or 0) >= minRank and (not prof or e.r.sk == prof)
			and ((not mine) or e.known) then
			list[#list + 1] = e
		end
	end
	table.sort(list, function(a, b)
		local av, bv = a[sortKey] or -1e15, b[sortKey] or -1e15
		if av == bv then return (a.profit or 0) > (b.profit or 0) end
		return av > bv
	end)
	local out = { data = true, ah = ah, market = AH_MARKET_KEY[ah], total = #list, minRank = minRank,
		sort = sortKey, top = {} }
	for i, e in ipairs(list) do
		if i > limit then break end
		out.top[i] = EvalResult(e)
	end
	return out
end, "按乐观日利潜（默认，向后兼容）或保守日利排序的活跃盈利配方（指定拍卖行）；args: {minRank, prof, mine, limit, sort='conservative', ah}")

WB:Expose("conservative", function(args)
	local d = EnsureData()
	if not d then return { data = false } end
	local ah = NormalizeAH(type(args) == "table" and args.ah) or GetSelectedAH()
	local pm = BuildPriceMap(ah)
	UpdateHistory(pm, ah)
	local prof = type(args) == "table" and tonumber(args.prof) or nil
	local mine = type(args) == "table" and args.mine and true or false
	local limit = type(args) == "table" and tonumber(args.limit) or 15
	local list = {}
	for _, e in ipairs(EvalAll(pm, ah)) do
		if e.consDaily and e.consDaily > 0 and (e.trial or 0) > 0
			and (not prof or e.r.sk == prof) and ((not mine) or e.known) then
			list[#list + 1] = e
		end
	end
	table.sort(list, function(a, b)
		if a.consDaily == b.consDaily then return (a.trialItems or 0) < (b.trialItems or 0) end
		return a.consDaily > b.consDaily
	end)
	local out = { data = true, ah = ah, market = AH_MARKET_KEY[ah], total = #list, config = { undercut = CONSERVATIVE_UNDERCUT,
		demandShare = CONSERVATIVE_DEMAND_SHARE, stockShare = CONSERVATIVE_STOCK_SHARE,
		minStockDays = MIN_TRUST_STOCK_DAYS, trialMax = TRIAL_MAX }, top = {} }
	for i, e in ipairs(list) do
		if i > limit then break end
		out.top[i] = EvalResult(e)
	end
	return out
end, "按保守日利从高到低返回可信且可试单的配方（指定拍卖行）；args: {prof, mine, limit, ah}")

WB:Expose("vendor", function(args)
	local d = EnsureData()
	if not d then return { data = false, top = {} } end
	args = type(args) == "table" and args or {}
	local ah = NormalizeAH(args.ah) or GetSelectedAH()
	local item = tonumber(args.item)
	local limit = math.max(1, math.min(100, math.floor(tonumber(args.limit) or 50)))
	local key = ({ consDaily = "daily", profit = "profit", roi = "roi", padding = "padding",
		units = "units", cost = "cost", price = "price" })[args.sort] or "daily"
	local desc = args.desc ~= false
	local ev = ns.GetVendorEval(GetPriceMap(ah), nil, ah)
	local list = {}
	for _, e in ipairs(ev.rows) do
		if not item or e.item == item then list[#list + 1] = e end
	end
	table.sort(list, function(a, b)
		local av, bv = tonumber(a[key]) or -1e15, tonumber(b[key]) or -1e15
		if av == bv then return a.item < b.item end
		return desc and av > bv or av < bv
	end)
	local out = { data = true, ah = ah, market = AH_MARKET_KEY[ah], total = #list, sort = key, desc = desc,
		settings = { capital = ns.GetVendorSettings().capital, discount = ns.GetVendorSettings().discount,
			fee = ns.GetVendorSettings().fee, minMargin = ns.GetVendorSettings().minMargin },
		summary = {}, collection = ns.vendorCollectStatus or (GetDB().vendors and GetDB().vendors.lastStatus), top = {} }
	for k, v in pairs(ev.summary) do out.summary[k] = v end
	for i, e in ipairs(list) do
		if i > limit then break end
		out.top[i] = { item = e.item, name = e.name, stack = e.stack, source = e.source,
			measured = e.measured, limited = e.limited, available = e.available, vendor = e.vendor,
			observedAt = e.observedAt, rawPrice = e.rawPrice, buyStack = e.buyStack,
			original = e.original, cost = e.cost, discount = e.discount,
			price = e.price, priceSource = e.priceSource, secondPrice = e.secondPrice, edge = e.edge,
			profit = e.profit, roi = e.roi, breakEven = e.breakEven, padding = e.padding,
			paddingPct = e.paddingPct, minMargin = e.minMargin, fee = e.fee, qty = e.qty,
			tv = e.tv, guguPrice = e.guguPrice, rank = e.rank, du = e.du,
			stockDays = e.stockDays, trusted = e.trusted, units = e.units,
			daily = e.daily, conservativeDaily = e.daily, capacity = e.capacity,
			dailyGroups = e.dailyGroups, trialGroups = e.trialGroups, trialCost = e.trialCost,
			trialItems = e.trialItems, risk = e.risk, lowConfidence = e.lowConfidence, reason = e.reason }
	end
	return out
end, "商人套利（指定拍卖行）：估算/实测成本、该拍卖行 AH 价、净利/ROI、安全垫、保守日利/首批/风险与汇总；args: {item, limit=1..100, sort='consDaily'|'profit'|'roi'|'padding'|'units'|'cost'|'price', desc, ah}")

-- ============================ 渲染调度 ============================
function ns.ScheduleRender(delay)
	if ns._renderPend then return end
	ns._renderPend = true
	C_Timer.After(delay or 0.3, function()
		ns._renderPend = nil
		local w = ns.window
		if w and w:IsShown() then ns.Render() end
	end)
end

-- ============================ 事件与热加载 ============================
local events = ns.events or CreateFrame("Frame")
ns.events = events
events:UnregisterAllEvents()
events:RegisterEvent("ADDON_LOADED")
events:RegisterEvent("PLAYER_LOGIN")
events:RegisterEvent("AUCTION_HOUSE_SHOW")
events:RegisterEvent("AUCTION_HOUSE_CLOSED")
events:RegisterEvent("COMMODITY_SEARCH_RESULTS_UPDATED")
events:RegisterEvent("COMMODITY_SEARCH_RESULTS_ADDED")
events:RegisterEvent("ITEM_SEARCH_RESULTS_UPDATED")
events:RegisterEvent("ITEM_SEARCH_RESULTS_ADDED")
events:RegisterEvent("REPLICATE_ITEM_LIST_UPDATE")
events:RegisterEvent("MERCHANT_SHOW")
events:RegisterEvent("ZONE_CHANGED")
events:RegisterEvent("ZONE_CHANGED_INDOORS")
events:RegisterEvent("ZONE_CHANGED_NEW_AREA")
events:SetScript("OnEvent", function(_, event, arg1)
	if event == "ADDON_LOADED" then
		if arg1 == addonName then
			local db = GetDB() -- 顺带完成旧扁平 live/hist 的备份迁移
			-- 清理超过 7 天的搜索记录（逐拍卖行桶内清理）
			local now = time()
			for _, ah in ipairs(AH_ORDER) do
				local bucket = db.live[ah]
				if type(bucket) == "table" then
					for id, o in pairs(bucket) do
						if type(o) ~= "table" or not o.t or (now - o.t) > 7 * 86400 then bucket[id] = nil end
					end
				end
			end
			ns.RefreshAuctionHouseIdentity(false)
			-- 文件加载末尾的首次摆放早于 SavedVariables；数据库就绪后按保存角度重摆。
			ns.EnsureLauncher()
		end
		HookScanner()
		ns.OnScanData()
	elseif event == "PLAYER_LOGIN" then
		ns.EnsureLauncher()
		HookScanner()
		local d = EnsureData()
		ns.RefreshAuctionHouseIdentity(false)
		if d then
			ns.OnScanData()
			local ah = rawget(_G, "AuctionHouseFrame")
			if type(ah) == "table" and type(ah.IsShown) == "function" and ah:IsShown() then
				RefreshAHButton()
				StartAutoTicker()
				ScheduleAutoSync()
			end
			Print(("已加载 · %d 条配方 · %s · 实时价只取本拍卖行搜索/扫描，咕咕快照兜底（%s），打开拍卖行自动识别并同步。输入 /zzlr 或点拍卖行标题栏「无限千金」按钮开窗口"):format(
				#d.rows, IdentityText(), tostring(MarketObserved(GetSelectedAH()) or "无")))
			WB:Emit("login", { rows = #d.rows, ah = GetSelectedAH() })
		else
			Print("已加载：没有数据文件 WuxianCraft_Data.lua，先运行 skills/wuxian-craft/build_craft.py")
		end
	elseif event == "AUCTION_HOUSE_SHOW" then
		-- 打开拍卖行即按所在城市识别并切换到该拍卖行；玩家仍可手动切到另外两家查看。
		ns.RefreshAuctionHouseIdentity(true)
		RefreshAHButton()
		StartAutoTicker()
		ScheduleAutoSync()
		ns.ScheduleRender(0.5)
	elseif event == "ZONE_CHANGED" or event == "ZONE_CHANGED_INDOORS" or event == "ZONE_CHANGED_NEW_AREA" then
		local ah = rawget(_G, "AuctionHouseFrame")
		local shown = type(ah) == "table" and type(ah.IsShown) == "function" and ah:IsShown()
		ns.RefreshAuctionHouseIdentity(shown and true or false)
		if ns.window and ns.window:IsShown() then ns.ScheduleRender(0.2) end
	elseif event == "AUCTION_HOUSE_CLOSED" then
		GameTooltip:Hide()
		StopAutoTicker()
		CancelAutoSync()
		-- 防御性撤回：拍卖行关了，本次扫描上下文不再可信，别留给下一次扫描。
		ClearScanPending("ah_closed")
		ns.ScheduleRender(0.5)
	elseif event == "COMMODITY_SEARCH_RESULTS_UPDATED" or event == "COMMODITY_SEARCH_RESULTS_ADDED" then
		if type(arg1) == "number" and ns.tracked and ns.tracked[arg1] then
			CaptureCommodity(arg1)
			ns.ScheduleRender(0.3)
		end
	elseif event == "ITEM_SEARCH_RESULTS_UPDATED" or event == "ITEM_SEARCH_RESULTS_ADDED" then
		if type(arg1) == "table" and ns.tracked and ns.tracked[tonumber(arg1.itemID) or -1] then
			CaptureItemKey(arg1)
			ns.ScheduleRender(0.3)
		end
	elseif event == "MERCHANT_SHOW" then
		-- 只响应玩家已经打开的商人；不主动开面板或调用购买接口。
		local ok, result = pcall(ns.CollectMerchant)
		if not ok then
			ns.vendorCollectStatus = { ok = false, reason = "read_failed", at = time() }
		elseif result and not result.ok and result.reason ~= "no_valid_items" then
			Print("商人只读采集未完成：" .. tostring(result.reason))
		end
	elseif event == "REPLICATE_ITEM_LIST_UPDATE" then
		-- 只有扫描器确实处于 scanning/processing 时才记下当时的物理拍卖行；
		-- 迟到的复制事件（状态仍是旧 complete/ready/终态）绝不新 armed pending，
		-- 否则随后的旧 complete 通知会把旧 observedAt 当成本次完成重新打标签。
		local status = ReadScanStatus()
		local name = type(status) == "table" and status.status or nil
		if name == "scanning" or name == "processing" then
			RememberScanContext("replicate", status.startedAt)
		end
		InvalidatePrices()
		ns.ScheduleRender(2.0)
	end
end)

ns.window = MakeWindow()
ns.EnsureLauncher()

function ns.OnUnload()
	StopAutoTicker()
	CancelAutoSync()
	if ns._scanDataTimer then
		ns._scanDataTimer:Cancel()
		ns._scanDataTimer = nil
	end
	if ns._browseDataTimer then
		ns._browseDataTimer:Cancel()
		ns._browseDataTimer = nil
	end
	if ns.window then ns.window:Hide() end
	return { view = ns.view, db = ns.db }
end

function ns.OnReload(state)
	if type(WuxianCraftDB) ~= "table" then
		WuxianCraftDB = (state and type(state.db) == "table") and state.db or {}
	end
	-- 走 GetDB：保持 live/hist 的拍卖行分桶（并备份任何旧扁平数据），不把它们摊平。
	GetDB()
	if state and state.view then ns.view = state.view end
	cache.data = nil
	InvalidatePrices()
	ns._dfHooked = nil
	ns.EnsureLauncher()
	HookScanner()
	ns.RefreshAuctionHouseIdentity(false)
	pcall(ns.OnScanData)
	local ah = rawget(_G, "AuctionHouseFrame")
	if type(ah) == "table" and type(ah.IsShown) == "function" and ah:IsShown() then
		RefreshAHButton()
		StartAutoTicker()
		-- 热加载只是开发动作，不主动占用扫描冷却；正常开拍卖行/登录与 60 秒 ticker 仍会自动同步。
	end
	Print("已热加载")
end
