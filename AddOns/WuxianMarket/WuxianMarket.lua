-- 无限行情（WuxianMarket）
-- 行情数据：WuxianMarket_Data.lua（由 skills/wuxian-market/sync_market.py 生成）
--   来源：咕咕交易所 行情台 guguah.com · 千岛 魔兽世界:无限拍卖行 qiandao.com
-- 用无限工坊开发：AGENTS.md 写了 Agent 怎么热加载、看报错、截图。
local addonName, ns = ...
WoWBridgeNS = WoWBridgeNS or {}                -- 让无限工坊热加载时把这个插件自己的命名空间交给文件
WoWBridgeNS[addonName] = ns
-- 和 Agent 对话（无限工坊）：WB:Emit 发事件，WB:Expose 公开函数；没装无限工坊时是空壳
local WB = WoWBridge and WoWBridge.Bind and WoWBridge.Bind(addonName) or {
	Emit = function() return false, "unavailable" end,
	Listening = function() return false end,
	Expose = function() end,
	Request = function(_, _, _, callback) C_Timer.After(0, function() callback(nil, "unavailable") end) end,
}
ns.WB = WB

local function Print(...)
	print("|cffd8a85a无限行情|r", ...)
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
	c = c or 0
	if c >= 10000 then
		return ("%.2f金"):format(c / 10000)
	elseif c >= 100 then
		return ("%.2f银"):format(c / 100)
	end
	return ("%d铜"):format(c)
end
ns.MoneyStr = MoneyStr

local function PctStr(v)
	if v > 0 then return ("+%.1f%%"):format(v) end
	return ("%.1f%%"):format(v)
end

local function MarketLabel(d)
	local m = string.lower(tostring(d.market or ""))
	local realm = "PvE"
	if m:find("rp-pvp", 1, true) then
		realm = "RP-PvP"
	elseif m:find("pvp", 1, true) then
		realm = "PvP"
	elseif m:find("rp", 1, true) then
		realm = "RP"
	end
	local side = "中立"
	if m:find("horde", 1, true) then
		side = "部落"
	elseif m:find("alliance", 1, true) then
		side = "联盟"
	end
	return realm .. " · " .. side
end

-- ============================ 数据与榜单 ============================
-- WuxianMarketData.items 每项: {
--   [1] 物品ID, [2] 名称, [3] 品质(0-5), [4] 现价, [5] 当前P25, [6] 当前中位价,
--   [7] 在售库存, [8] 24h涨跌%, [9] 7日参考中位价, [10] 日成交额, [11] 需求等级, [12] 类型, [13] 子类 }
local cache = ns.cache or {}
ns.cache = cache

local DEAL_DISCOUNT = 0.10       -- 低于 7 日参考中位价 10% 以上 = 捡漏
local MOVER_MIN_QTY = 20         -- 涨跌榜只看在售 >= 20 的（过滤无流动性的噪音）

local function EnsureData()
	local d = WuxianMarketData
	if not d or not d.items then return nil end
	if cache.data ~= d then
		cache.data = d
		local byId = {}
		for _, it in ipairs(d.items) do
			byId[it[1]] = it
		end
		cache.byId = byId
		cache.deals = nil
		cache.gainers = nil
		cache.losers = nil
	end
	return d
end

local function Deals()
	local d = EnsureData()
	if not d then return {} end
	if not cache.deals then
		local list = {}
		for _, it in ipairs(d.items) do
			local price, ref, qty = it[4], it[9], it[7]
			if price and price > 0 and ref and ref > 0 and qty and qty >= 3 then
				local vs = price / ref - 1
				if vs <= -DEAL_DISCOUNT then
					list[#list + 1] = { it = it, vs = vs }
				end
			end
		end
		table.sort(list, function(a, b) return a.vs < b.vs end)
		cache.deals = list
	end
	return cache.deals
end

local function Movers(up)
	local d = EnsureData()
	if not d then return {} end
	local key = up and "gainers" or "losers"
	if not cache[key] then
		local list = {}
		for _, it in ipairs(d.items) do
			local ch, qty, price = it[8], it[7], it[4]
			if price and price > 0 and qty and qty >= MOVER_MIN_QTY and ch then
				if up and ch > 0 and ch <= 300 then
					list[#list + 1] = it
				elseif (not up) and ch < 0 and ch >= -99 then
					list[#list + 1] = it
				end
			end
		end
		table.sort(list, function(a, b)
			if up then return a[8] > b[8] end
			return a[8] < b[8]
		end)
		if #list > 80 then
			for i = #list, 81, -1 do list[i] = nil end
		end
		cache[key] = list
	end
	return cache[key]
end

local TABS = {
	{ key = "deals",   label = "捡漏" },
	{ key = "gainers", label = "涨幅" },
	{ key = "losers",  label = "跌幅" },
	{ key = "craft",   label = "制造" },
	{ key = "level",   label = "冲级" },
}
local ROWS_PER_PAGE = 12

-- 返回：行数组 { text=, r=, g=, b= } 和说明文字
local function TabRows(tab)
	local out = {}
	local d = EnsureData()
	if not d then
		return out, "没有行情数据：在电脑上运行 skills/wuxian-market/sync_market.py 生成 WuxianMarket_Data.lua 后 /reload"
	end
	if tab == "deals" then
		for _, x in ipairs(Deals()) do
			local it = x.it
			local r, g, b = QualityColor(it[3])
			out[#out + 1] = {
				text = ("%s  %s  较7日参考 %s  在售 %d"):format(it[2], MoneyStr(it[4]), PctStr(x.vs * 100), it[7]),
				r = r, g = g, b = b,
			}
		end
		return out, ("低于 7 日参考中位价 %d%% 以上 · 共 %d 件（按折价排序）"):format(math.floor(DEAL_DISCOUNT * 100 + 0.5), #out)
	elseif tab == "gainers" or tab == "losers" then
		local up = tab == "gainers"
		for _, it in ipairs(Movers(up)) do
			local r, g, b = QualityColor(it[3])
			out[#out + 1] = {
				text = ("%s  %s  %s  在售 %d"):format(it[2], PctStr(it[8]), MoneyStr(it[4]), it[7]),
				r = r, g = g, b = b,
			}
		end
		return out, ("%s · 在售≥%d · 前 %d 件"):format(up and "24 小时涨幅榜" or "24 小时跌幅榜", MOVER_MIN_QTY, #out)
	elseif tab == "craft" then
		for _, c in ipairs(d.crafting or {}) do
			out[#out + 1] = {
				text = ("%s〔%s〕 利润 %s · 售价 %s · %s"):format(c[2], c[3], MoneyStr(c[5]), MoneyStr(c[4]), c[6] or ""),
				r = 1.0, g = 0.82, b = 0.0,
			}
		end
		return out, ("千岛制造利润榜 · %d 条（周度快照）"):format(#out)
	elseif tab == "level" then
		for _, l in ipairs(d.leveling or {}) do
			out[#out + 1] = {
				text = ("%s：%s（%s）"):format(l[1], MoneyStr(l[3]), l[4] or ""),
				r = 1, g = 1, b = 1,
			}
		end
		return out, ("各专业 1-300 冲级参考成本 · %d 条（周度快照）"):format(#out)
	end
	return out, ""
end

-- ============================ 窗口 ============================
ns.view = ns.view or { tab = "deals", page = 1, pages = 1 }

local function MakeWindow()
	local w = ns.window or CreateFrame("Frame", "WuxianMarketFrame", UIParent, "BasicFrameTemplateWithInset")
	w:SetSize(560, 430)
	w:ClearAllPoints()
	w:SetPoint("CENTER")
	w:SetMovable(true)
	w:EnableMouse(true)
	w:RegisterForDrag("LeftButton")
	w:SetScript("OnDragStart", w.StartMoving)
	w:SetScript("OnDragStop", w.StopMovingOrSizing)
	w:SetClampedToScreen(true)

	local title = w.TitleText or w:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
	title:SetPoint("TOP", w, "TOP", 0, -6)
	title:SetText("无限行情")

	local sub = w.sub or w:CreateFontString(nil, "ARTWORK", "GameFontNormalSmall")
	sub:ClearAllPoints()
	sub:SetPoint("TOPLEFT", w, "TOPLEFT", 12, -28)
	sub:SetPoint("TOPRIGHT", w, "TOPRIGHT", -28, -28)
	sub:SetJustifyH("LEFT")
	sub:SetText("")
	w.sub = sub

	w.tabs = w.tabs or {}
	for i, t in ipairs(TABS) do
		local b = w.tabs[i]
		if not b then
			b = CreateFrame("Button", nil, w, "UIPanelButtonTemplate")
			b:SetSize(64, 22)
			b:SetPoint("TOPLEFT", w, "TOPLEFT", 12 + (i - 1) * 68, -48)
			b:SetScript("OnClick", function()
				ns.view.tab = t.key
				ns.view.page = 1
				ns.Render()
			end)
			w.tabs[i] = b
		end
		b:SetText(t.label)
		b:Show()
	end

	local note = w.note or w:CreateFontString(nil, "ARTWORK", "GameFontNormalSmall")
	note:ClearAllPoints()
	note:SetPoint("TOPLEFT", w, "TOPLEFT", 12, -76)
	note:SetPoint("TOPRIGHT", w, "TOPRIGHT", -12, -76)
	note:SetJustifyH("LEFT")
	note:SetTextColor(0.7, 0.7, 0.7)
	note:SetText("")
	w.note = note

	w.rows = w.rows or {}
	for i = 1, ROWS_PER_PAGE do
		local fs = w.rows[i]
		if not fs then
			fs = w:CreateFontString(nil, "ARTWORK", "GameFontHighlightSmall")
			fs:SetPoint("TOPLEFT", w, "TOPLEFT", 14, -96 - (i - 1) * 22)
			fs:SetPoint("TOPRIGHT", w, "TOPRIGHT", -14, -96 - (i - 1) * 22)
			fs:SetJustifyH("LEFT")
			fs:SetHeight(20)
			w.rows[i] = fs
		end
		fs:SetText("")
	end

	if not w.prev then
		local prev = CreateFrame("Button", nil, w, "UIPanelButtonTemplate")
		prev:SetSize(70, 22)
		prev:SetPoint("BOTTOMLEFT", w, "BOTTOMLEFT", 14, 14)
		prev:SetText("上一页")
		prev:SetScript("OnClick", function()
			if ns.view.page > 1 then
				ns.view.page = ns.view.page - 1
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
			if ns.view.page < (ns.view.pages or 1) then
				ns.view.page = ns.view.page + 1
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

	w:EnableMouseWheel(true)
	w:SetScript("OnMouseWheel", function(_, delta)
		if delta > 0 then
			if w.prev then w.prev:Click() end
		else
			if w.next then w.next:Click() end
		end
	end)

	w:Hide()
	return w
end

function ns.Render()
	local w = ns.window
	if not w or not w:IsShown() then return end
	local d = EnsureData()
	if d then
		w.sub:SetText(("%s · %d 件 · 行情 %s%s"):format(MarketLabel(d), #d.items, tostring(d.observedCst or "?"),
			d.complete == false and " · 部分数据" or ""))
	else
		w.sub:SetText("无限行情")
	end

	local rows, note = TabRows(ns.view.tab)
	local pages = math.max(1, math.ceil(#rows / ROWS_PER_PAGE))
	if ns.view.page > pages then ns.view.page = pages end
	if ns.view.page < 1 then ns.view.page = 1 end
	ns.view.pages = pages
	w.note:SetText(note)

	local first = (ns.view.page - 1) * ROWS_PER_PAGE
	for i = 1, ROWS_PER_PAGE do
		local fs = w.rows[i]
		local item = rows[first + i]
		if item then
			fs:SetText(item.text)
			fs:SetTextColor(item.r or 1, item.g or 1, item.b or 1)
		else
			fs:SetText("")
		end
	end
	w.pageText:SetText(("第 %d / %d 页 · 共 %d 条"):format(ns.view.page, pages, #rows))

	for i, t in ipairs(TABS) do
		local b = w.tabs[i]
		local f = b and b:GetFontString()
		if f then
			if t.key == ns.view.tab then
				f:SetTextColor(1, 0.82, 0)
			else
				f:SetTextColor(1, 1, 1)
			end
		end
	end
end

local function ToggleWindow(show)
	local w = ns.window
	if not w then return end
	if show == nil then show = not w:IsShown() end
	w:SetShown(show)
	if show then
		ns.Render()
	else
		w:Hide()
	end
end
ns.ToggleWindow = ToggleWindow

-- ============================ 鼠标提示 ============================
local function AddMarketTooltip(tooltip, itemID)
	local d = EnsureData()
	if not d then return end
	local it = cache.byId and cache.byId[itemID]
	if not it then return end
	local price, med, ref, qty, ch = it[4], it[6], it[9], it[7], it[8]
	local chColor = "|cffffffff"
	if ch and ch > 0 then
		chColor = "|cffff5555"
	elseif ch and ch < 0 then
		chColor = "|cff55ff55"
	end
	tooltip:AddLine(" ")
	tooltip:AddLine(("无限行情  现价 %s  %s%s|r  在售 %d"):format(MoneyStr(price), chColor, PctStr(ch or 0), qty or 0), 0.95, 0.88, 0.55)
	tooltip:AddLine(("7日参考 %s · 当前中位 %s"):format(MoneyStr(ref), MoneyStr(med)), 0.75, 0.75, 0.75, true)
end

local function ResolveItemID(tooltip, data)
	local id = data and (data.id or data.itemID)
	if type(id) == "number" and id > 0 then return id end
	if tooltip and tooltip.GetItem then
		local ok, _, link = pcall(tooltip.GetItem, tooltip)
		if ok and type(link) == "string" then
			local s = string.match(link, "item:(%d+)")
			if s then return tonumber(s) end
		end
	end
	return nil
end

local function OnItemTooltip(tooltip, data)
	local id = ResolveItemID(tooltip, data)
	if not id then return end
	if canaccessvalue and not canaccessvalue(id) then return end
	AddMarketTooltip(tooltip, id)
end
ns.OnItemTooltip = function(tooltip, data)
	pcall(OnItemTooltip, tooltip, data)
end

-- TooltipDataProcessor：正式服的提示数据接口；没有就退回 GameTooltip 的 OnTooltipSetItem
if TooltipDataProcessor and TooltipDataProcessor.AddTooltipPostCall and Enum and Enum.TooltipDataType
	and Enum.TooltipDataType.Item then
	if not ns.tooltipHooked then
		ns.tooltipHooked = true
		TooltipDataProcessor.AddTooltipPostCall(Enum.TooltipDataType.Item, function(tooltip, data)
			if ns.OnItemTooltip then ns.OnItemTooltip(tooltip, data) end
		end)
	end
elseif not ns.tooltipHooked and GameTooltip and GameTooltip.HookScript then
	ns.tooltipHooked = true
	GameTooltip:HookScript("OnTooltipSetItem", function(tooltip)
		if ns.OnItemTooltip then ns.OnItemTooltip(tooltip, nil) end
	end)
end

-- ============================ 斜杠命令 ============================
SLASH_WUXIANMARKET1 = "/wuxianmarket"
SLASH_WUXIANMARKET2 = "/wxhq"
SlashCmdList["WUXIANMARKET"] = function(msg)
	msg = string.match(msg or "", "^%s*(.-)%s*$")
	local cmd = string.lower(msg or "")
	if cmd == "" or cmd == "show" then
		ToggleWindow()
	elseif cmd == "status" or cmd == "数据" then
		local d = EnsureData()
		if d then
			Print(("行情 %s · %d 件 · 生成 %s"):format(tostring(d.observedCst or "?"), #d.items, tostring(d.generatedCst or "?")))
			Print(("捡漏 %d 件 · 制造 %d 条 · 冲级 %d 条"):format(#Deals(), #(d.crafting or {}), #(d.leveling or {})))
		else
			Print("没有行情数据：先在电脑上运行 skills/wuxian-market/sync_market.py")
		end
	else
		Print("用法：/wuxianmarket 开关窗口 · /wuxianmarket 数据")
	end
end

-- ============================ 给 Agent 的入口 ============================
WB:Expose("toggle", function()
	ToggleWindow()
	return { shown = ns.window:IsShown() }
end, "开关无限行情窗口，返回现在开着没有")

WB:Expose("report", function()
	local d = EnsureData()
	if not d then return { data = false } end
	local deals = {}
	for i, x in ipairs(Deals()) do
		if i > 10 then break end
		deals[i] = { id = x.it[1], name = x.it[2], price = x.it[4], ref = x.it[9], qty = x.it[7],
			vsRef = math.floor(x.vs * 1000 + 0.5) / 10 }
	end
	return { data = true, observed = d.observedCst, items = #d.items, complete = d.complete, deals = deals }
end, "行情摘要：数据时间、物品数、前 10 个捡漏")

-- ============================ 事件与热加载 ============================
local events = ns.events or CreateFrame("Frame")
ns.events = events
events:UnregisterAllEvents()
events:RegisterEvent("ADDON_LOADED")
events:RegisterEvent("PLAYER_LOGIN")
events:SetScript("OnEvent", function(_, event, arg1)
	if event == "ADDON_LOADED" and arg1 == addonName then
		WuxianMarketDB = WuxianMarketDB or {}
		ns.db = WuxianMarketDB
	elseif event == "PLAYER_LOGIN" and ns.db then
		local d = EnsureData()
		if d then
			Print(("%s · %d 件 · 行情 %s。输入 /wuxianmarket 开窗口。"):format(MarketLabel(d), #d.items, tostring(d.observedCst or "?")))
		else
			Print("已加载：没有数据文件 WuxianMarket_Data.lua，先运行 skills/wuxian-market/sync_market.py")
		end
		WB:Emit("login", { items = d and #d.items or 0 })
	end
end)

ns.window = MakeWindow()

function ns.OnUnload()
	if ns.window then ns.window:Hide() end
	return { view = ns.view, db = ns.db }
end

function ns.OnReload(state)
	ns.db = (state and state.db) or WuxianMarketDB or {}
	if state and state.view then ns.view = state.view end
	Print("已热加载")
end
