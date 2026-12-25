-- 物价雷达：打开拍卖行时自动逐个查询关注清单商品，记录最低单价历史，标红低价扫货机会
-- 用无限工坊开发：AGENTS.md 写了 Agent 怎么热加载、看报错、截图。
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
	print("|cffd8a85a物价雷达|r", ...)
end
ns.Print = Print

-- 金钱格式：铜 → "4.9银" / "1金23银"
local function MoneyStr(copper)
	if not copper or copper <= 0 then return "-" end
	if copper >= 10000 then return ("%.2f金"):format(copper / 10000) end
	if copper >= 100 then return ("%.1f银"):format(copper / 100) end
	return ("%d铜"):format(copper)
end
ns.MoneyStr = MoneyStr

local DEFAULT_NAMES = { "火鳍鲷鱼", "石鳞鱼油", "石鳞鳗鱼", "黑口鱼", "冬鱿鱼", "魔暴龙皮", "石盾药水", "黑莲花" }

-- SavedVariables 可能尚未加载，热加载也可能留下空命名空间；只在缺表时补齐，不重建已有数据。
local function EnsureDB()
	if type(GoldRadarDB) ~= "table" then GoldRadarDB = {} end
	local db = GoldRadarDB
	ns.db = db
	if type(db.names) ~= "table" then db.names = DEFAULT_NAMES end
	if type(db.ids) ~= "table" then db.ids = {} end
	if type(db.history) ~= "table" then db.history = {} end
	return db
end
EnsureDB()

-- 事件：热加载会把文件再跑一遍，所以事件框体只建一次，留在 ns 里
local events = ns.events or CreateFrame("Frame")
ns.events = events
events:UnregisterAllEvents()

-- 窗口：热加载前 OnUnload 把旧的藏起来，再跑一遍文件时按新代码重建
local ROWS = 12
local function MakeWindow()
	local w = ns.window or CreateFrame("Frame", nil, UIParent, "BasicFrameTemplateWithInset")
	w:SetSize(420, 320)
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
	title:SetText("物价雷达")
	local status = w.status or w:CreateFontString(nil, "ARTWORK", "GameFontNormal")
	status:ClearAllPoints()
	status:SetPoint("TOPLEFT", w, "TOPLEFT", 12, -26)
	status:SetJustifyH("LEFT")
	status:SetText("待机：打开拍卖行自动扫描")
	w.status = status
	-- 数据行
	w.rows = w.rows or {}
	for i = 1, ROWS do
		local row = w.rows[i] or w:CreateFontString(nil, "ARTWORK", "GameFontNormal")
		row:ClearAllPoints()
		if i == 1 then
			row:SetPoint("TOPLEFT", w, "TOPLEFT", 12, -46)
		else
			row:SetPoint("TOPLEFT", w.rows[i-1], "BOTTOMLEFT", 0, -2)
		end
		row:SetJustifyH("LEFT")
		row:SetHeight(16)
		row:SetText("")
		w.rows[i] = row
	end
	w:Hide()
	return w
end
ns.window = MakeWindow()

-- ============================ 扫描状态机 ============================
-- 每个拍卖行窗口开着的时间段跑一轮：
--   阶段A：清单里没有 ID 的名字 → 浏览查询反查 ID（本客户端 ID 空间和经典旧世对不上，必须反查）
--   阶段B：逐个发单品查询，事件到达的瞬间当场读结果（结果数据随时会被界面冲掉，不能事后读）
-- 服务器查询延迟 30~60 秒，整场快照每会话限一次（会卡客户端），所以用逐个查询。
local scan = ns.scan or { state = "idle" }
ns.scan = scan

local function CancelTimer()
	if scan.watchdog then
		scan.watchdog:Cancel()
		scan.watchdog = nil
	end
end

local function SetStatus(text)
	scan.status = text
	if ns.window and ns.window.status then ns.window.status:SetText(text) end
end

local function HistoryOf(itemID)
	local db = EnsureDB()
	db.history[itemID] = db.history[itemID] or {}
	return db.history[itemID]
end

-- 把一条结果写进历史并刷新窗口
local function RecordResult(itemID, low, qty, listings)
	local h = HistoryOf(itemID)
	table.insert(h, { t = GetServerTime(), low = low, qty = qty, n = listings })
	if #h > 200 then table.remove(h, 1) end
	WB:Emit("scan_result", { itemID = itemID, low = low, qty = qty, listings = listings })
	ns.RefreshWindow()
end

-- 阶段B：读单品查询结果（事件处理器里当场调用）
local function CaptureSearch(itemID, key)
	local lows, qty, n = nil, 0, 0
	local isCommodity = C_AuctionHouse.GetItemKeyInfo(key)
		isCommodity = isCommodity and isCommodity.isCommodity
	if isCommodity then
		n = C_AuctionHouse.GetNumCommoditySearchResults(itemID)
		for i = 1, n do
			local r = C_AuctionHouse.GetCommoditySearchResultInfo(itemID, i)
			if r and r.unitPrice and r.unitPrice > 0 then
				if not lows or r.unitPrice < lows then lows = r.unitPrice end
				qty = qty + (r.quantity or 0)
			end
		end
	else
		n = C_AuctionHouse.GetNumItemSearchResults(key)
		for i = 1, n do
			local r = C_AuctionHouse.GetItemSearchResultInfo(key, i)
			if r and r.buyoutAmount and r.buyoutAmount > 0 and (r.quantity or 1) > 0 then
				local unit = math.floor(r.buyoutAmount / math.max(1, r.quantity))
				if not lows or unit < lows then lows = unit end
				qty = qty + (r.quantity or 1)
			end
		end
	end
	return lows, qty, n
end

-- 推进到下一个待办；queue 里每一项 {kind="browse"|"scan", name=, id=, key=}
local function Next()
	CancelTimer()
	scan.current = nil
	scan.i = (scan.i or 0) + 1
	local step = scan.queue and scan.queue[scan.i]
	if not step then
		scan.state = "idle"
		local nOK = 0
		for _, s in ipairs(scan.queue or {}) do
			if s.done then nOK = nOK + 1 end
		end
		SetStatus(("本轮完成 %d/%d"):format(nOK, #scan.queue))
		WB:Emit("cycle_done", { ok = nOK, total = #(scan.queue or {}) })
		ns.RefreshWindow()
		return
	end
	scan.current = step
	SetStatus(("扫描中 %d/%d：%s"):format(scan.i, #scan.queue, step.name))
	if step.kind == "browse" then
		C_AuctionHouse.SendBrowseQuery({
			searchString = step.name,
			sorts = { { sortOrder = 0, reverseSort = false } },
		})
	else
		C_AuctionHouse.SendSearchQuery(step.key, { { sortOrder = 0, reverseSort = false } }, false)
	end
	-- 看门狗：服务器延迟 30~60 秒，90 秒没回音就跳过
	scan.watchdog = C_Timer.After(90, function()
		if scan.current == step and scan.state == "running" then
			Print(("|cffff5555%s|r 90 秒无响应，跳过"):format(step.name))
			step.done = false
			Next()
		end
	end)
end

-- 拍卖行开着没（本客户端只有 AuctionHouseFrame，AuctionFrame 是旧版名字；动态读取兼容按需加载的 UI）
local function AHOpen()
	local current = rawget(_G, "AuctionHouseFrame")
	if current and current:IsShown() then return true end
	local legacy = rawget(_G, "AuctionFrame")
	return legacy and legacy:IsShown() or false
end

local function StartCycle()
	local db = EnsureDB()
	if scan.state == "running" then return end
	if not AHOpen() then
		SetStatus("拍卖行没开着，没法扫描")
		return
	end
	local queue = {}
	for _, name in ipairs(db.names) do
		local id = db.ids[name]
		if id then
			local key = C_AuctionHouse.MakeItemKey(id)
			table.insert(queue, { kind = "scan", name = name, id = id, key = key })
		else
			table.insert(queue, { kind = "browse", name = name })
		end
	end
	if #queue == 0 then
		SetStatus("清单是空的：/goldradar 添加 [物品链接]")
		return
	end
	scan.queue = queue
	scan.i = 0
	scan.state = "running"
	Next()
end
ns.StartCycle = StartCycle

-- 名字反查成功后：browse 这步就算完成，把查价步骤追加到本轮队尾（一轮就出价格）
local function ReplaceInQueueWithScan(step)
	local db = EnsureDB()
	if not scan.queue then return end
	if db.ids[step.name] then
		step.done = true
		table.insert(scan.queue, {
			kind = "scan",
			name = step.name,
			id = db.ids[step.name],
			key = C_AuctionHouse.MakeItemKey(db.ids[step.name]),
		})
	end
	Next()
end

-- 浏览结果只允许取 itemKey；缺 itemKey 的条目不是 ItemKey，绝不能把整条结果回退传进去。
local ITEM_KEY_NUMBER_FIELDS = { "itemLevel", "itemSuffix", "battlePetSpeciesID" }
local function BrowseResultItemInfo(result)
	if type(result) ~= "table" then return nil end
	local key = result.itemKey
	if type(key) ~= "table" then return nil end
	if type(key.itemID) ~= "number" or not (key.itemID > 0) then return nil end
	for _, field in ipairs(ITEM_KEY_NUMBER_FIELDS) do
		if key[field] ~= nil and type(key[field]) ~= "number" then return nil end
	end
	local ok, info = pcall(C_AuctionHouse.GetItemKeyInfo, key)
	if not ok or type(info) ~= "table" then return nil end
	return key, info
end

-- ============================ 事件处理 ============================
events:RegisterEvent("ADDON_LOADED")
events:RegisterEvent("PLAYER_LOGIN")
events:RegisterEvent("AUCTION_HOUSE_SHOW")
events:RegisterEvent("AUCTION_HOUSE_CLOSED")
events:RegisterEvent("AUCTION_HOUSE_BROWSE_RESULTS_UPDATED")
events:RegisterEvent("COMMODITY_SEARCH_RESULTS_UPDATED")
events:RegisterEvent("ITEM_SEARCH_RESULTS_UPDATED")
events:RegisterEvent("ITEM_KEY_ITEM_INFO_RECEIVED")

events:SetScript("OnEvent", function(_, event, arg1)
	local db = EnsureDB()
	if event == "ADDON_LOADED" and arg1 == addonName then
		-- SavedVariables 就绪后再对一次；EnsureDB 只补缺表，不覆盖已有清单/ID/历史。
		EnsureDB()
	elseif event == "PLAYER_LOGIN" then
		Print(("已加载，输入 /goldradar 开窗口。清单 %d 项，已解析 %d 项 ID。"):format(#db.names, (function()
			local c = 0
			for _ in pairs(db.ids) do c = c + 1 end
			return c
		end)()))
		WB:Emit("login", {})
	elseif event == "AUCTION_HOUSE_SHOW" then
		SetStatus("拍卖行开了，5 秒后开始扫描…")
		C_Timer.After(5, function()
			if AHOpen() then StartCycle() end
		end)
	elseif event == "AUCTION_HOUSE_CLOSED" then
		CancelTimer()
		scan.state = "idle"
		scan.current = nil
		SetStatus("拍卖行关了，本轮中止")
		ns.RefreshWindow()
	elseif event == "AUCTION_HOUSE_BROWSE_RESULTS_UPDATED" and scan.state == "running" then
		local step = scan.current
		if not (step and step.kind == "browse") then return end
		-- 在浏览结果里找精确同名物品，记下它的 ID（只接受 result.itemKey）
		local results = C_AuctionHouse.GetBrowseResults()
		for _, result in ipairs(results) do
			local key, info = BrowseResultItemInfo(result)
			if info and info.itemName == step.name then
				db.ids[step.name] = key.itemID
				step.done = true
				Print(("%s → ID %d（已记住，下次直接查）"):format(step.name, key.itemID))
				ReplaceInQueueWithScan(step)
				return
			end
		end
		-- 没匹配到：等 ITEM_KEY_ITEM_INFO_RECEIVED 补数据，最多等看门狗超时
	elseif event == "COMMODITY_SEARCH_RESULTS_UPDATED" and scan.state == "running" then
		local step = scan.current
		if not (step and step.kind == "scan" and step.id == arg1) then return end
		local low, qty, n = CaptureSearch(step.id, step.key)
		if low then
			RecordResult(step.id, low, qty, n)
			Print(("%s：%d 单 / %d 个，最低 %s"):format(step.name, n, qty, MoneyStr(low)))
		else
			Print(("|cffff5555%s|r：AH 上没有挂单"):format(step.name))
		end
		step.done = true
		Next()
	elseif event == "ITEM_SEARCH_RESULTS_UPDATED" and scan.state == "running" then
		local step = scan.current
		if not (step and step.kind == "scan" and step.key and arg1
			and arg1.itemID == step.key.itemID) then return end
		local low, qty, n = CaptureSearch(step.id, step.key)
		if low then
			RecordResult(step.id, low, qty, n)
			Print(("%s：%d 单 / %d 个，最低 %s"):format(step.name, n, qty, MoneyStr(low)))
		else
			Print(("|cffff5555%s|r：AH 上没有挂单"):format(step.name))
		end
		step.done = true
		Next()
	elseif event == "ITEM_KEY_ITEM_INFO_RECEIVED" and scan.state == "running" then
		local step = scan.current
		if not (step and step.kind == "browse") then return end
		-- 物品数据到齐了，重查一遍浏览结果
		local results = C_AuctionHouse.GetBrowseResults()
		for _, result in ipairs(results) do
			local key, info = BrowseResultItemInfo(result)
			if info and info.itemName == step.name then
				db.ids[step.name] = key.itemID
				step.done = true
				Print(("%s → ID %d（已记住）"):format(step.name, key.itemID))
				ReplaceInQueueWithScan(step)
				return
			end
		end
	end
end)

-- ============================ 窗口刷新 ============================
function ns.RefreshWindow()
	local db = EnsureDB()
	if not (ns.window and ns.window:IsShown()) then return end
	local w = ns.window
	if w.status then w.status:SetText(scan.status or "待机") end
	local shown = 0
	for _, name in ipairs(db.names) do
		if shown >= ROWS then break end
		local id = db.ids[name]
		local h = id and db.history[id]
		local line, color
		if not id then
			line = name .. "：ID 未解析，开拍卖行后自动反查"
			color = { 0.6, 0.6, 0.6 }
		elseif not h or #h == 0 then
			line = name .. "：还没数据"
			color = { 0.6, 0.6, 0.6 }
		else
			local cur = h[#h]
			-- 近 10 次均值（不含本次），比均值低 30% 就标红 = 扫货机会
			local sum, cnt = 0, 0
			for i = math.max(1, #h - 10), #h - 1 do
				sum = sum + h[i].low
				cnt = cnt + 1
			end
			local avg = cnt > 0 and sum / cnt or nil
			local trend = "?"
			if #h >= 2 then
				local prev = h[#h - 1].low
				trend = cur.low < prev and "↓" or (cur.low > prev and "↑" or "–")
			end
			line = ("%s：%s ×%d（%d单）%s"):format(name, MoneyStr(cur.low), cur.qty or 0, cur.n or 0, trend)
			if avg and cur.low < avg * 0.7 then
				color = { 1.0, 0.35, 0.35 }
				line = line .. " ← 低于均值30%，可扫"
			else
				color = { 1.0, 0.95, 0.7 }
			end
		end
		local row = w.rows[shown + 1]
		row:SetText(line)
		if color then row:SetTextColor(color[1], color[2], color[3]) end
		shown = shown + 1
	end
	for i = shown + 1, ROWS do
		w.rows[i]:SetText("")
	end
end

-- ============================ 斜杠命令 ============================
SLASH_GOLDRADAR1 = "/goldradar"
SlashCmdList["GOLDRADAR"] = function(msg)
	EnsureDB()
	msg = (msg or ""):gsub("^%s+", ""):gsub("%s+$", "")
	local cmd, rest = msg:match("^(%S*)%s*(.*)$")
	cmd = cmd:lower()
	if cmd == "添加" or cmd == "add" then
		local idStr = rest:match("item:(%d+)")
		local name = rest
		if idStr then
			name = C_Item.GetItemNameByID(tonumber(idStr)) or ("ID" .. idStr)
			local exists = false
			for _, n in ipairs(ns.db.names) do
				if n == name then exists = true end
			end
			if not exists then
				table.insert(ns.db.names, name)
				ns.db.ids[name] = tonumber(idStr)   -- 有链接就有 ID，跳过反查
				Print(("已添加 %s（ID %s）"):format(name, idStr))
			else
				Print(name .. " 已经在清单里了")
			end
		else
			Print("用法：/goldradar 添加 [Shift点物品链接]（直接打名字也行，会自动反查 ID）")
		end
		ns.RefreshWindow()
	elseif cmd == "删除" or cmd == "del" then
		local target = rest
		for i, n in ipairs(ns.db.names) do
			if n == target then
				table.remove(ns.db.names, i)
				Print(("已删除 %s"):format(target))
				return
			end
		end
		Print("清单里没有：" .. target)
	elseif cmd == "清单" or cmd == "list" or cmd == "" then
		Print(("清单 %d 项："):format(#ns.db.names))
		for _, n in ipairs(ns.db.names) do
			local id = ns.db.ids[n]
			print("  " .. n .. (id and ("（ID " .. id .. "）") or "（ID 待反查）"))
		end
		ns.window:SetShown(true)
		ns.RefreshWindow()
	elseif cmd == "扫" or cmd == "scan" then
		StartCycle()
	else
		Print("命令：/goldradar 开关窗口 | /goldradar 添加 [链接] | /goldradar 删除 名字 | /goldradar 清单 | /goldradar 扫")
	end
end

-- 给 Agent 调用的入口（无限工坊的 call：addon GoldRadar）
WB:Expose("toggle", function()
	ns.window:SetShown(not ns.window:IsShown())
	ns.RefreshWindow()
	return { shown = ns.window:IsShown() }
end, "开关窗口，返回现在开着没有")

WB:Expose("scan_now", function()
	StartCycle()
	return { state = scan.state, queue = #(scan.queue or {}) }
end, "立刻开始一轮扫描（拍卖行开着才行）")

WB:Expose("get_report", function()
	EnsureDB()
	local report = {}
	for _, name in ipairs(ns.db.names) do
		local id = ns.db.ids[name]
		local h = id and ns.db.history[id]
		local last = h and h[#h]
		table.insert(report, { name = name, id = id, low = last and last.low, qty = last and last.qty,
			listings = last and last.n, samples = h and #h or 0 })
	end
	return { status = scan.status, state = scan.state, items = report }
end, "当前清单和历史摘要，给 Agent 读")

-- ============================ 热加载 ============================
function ns.OnUnload()
	CancelTimer()
	scan.state = "idle"
	if ns.window then ns.window:Hide() end
	return { db = ns.db }
end

function ns.OnReload(state)
	if type(GoldRadarDB) ~= "table" and state and type(state.db) == "table" then
		GoldRadarDB = state.db
	end
	EnsureDB()
	Print("已热加载")
end
