-- 无限千金（WuxianCraft）0.20.0：自动同步摘要、销售主表与按需右侧「记成交」抽屉
-- 自动同步只更新状态并调度已有渲染；不搜索、不制作、不买卖、不挂单、不发送邮件。
local addonName, ns = ...
local Inventory = ns.Inventory
local UI_VER = "0.20.0"
local BUSINESS_ROWS = 12
local TABLE_WIDTH = 994
local COMPACT_WIDTH = 690
local BUSINESS_COL = {
	{ key = "time", title = "时间", x = 14, w = 62 },
	{ key = "name", title = "物品", x = 82, w = 130 },
	{ key = "quantity", title = "数量", x = 218, w = 44, align = "RIGHT" },
	{ key = "net", title = "净回款", x = 268, w = 78, align = "RIGHT" },
	{ key = "cogs", title = "已匹配成本", x = 352, w = 90, align = "RIGHT" },
	{ key = "profit", title = "实现利润", x = 448, w = 82, align = "RIGHT" },
	{ key = "coverage", title = "成本覆盖", x = 536, w = 74, align = "RIGHT" },
	{ key = "ah", title = "AH", x = 616, w = 50, compactHide = true },
	{ key = "source", title = "来源", x = 672, w = 52, compactHide = true },
	{ key = "operation", title = "操作ID", x = 730, w = 126, compactHide = true },
	{ key = "note", title = "备注", x = 862, w = 128, compactHide = true },
}
local AH_LABEL = { horde = "部落", alliance = "联盟", neutral = "中立" }

local function Fit(fs, text, width)
	text = tostring(text or "")
	if width <= 0 then return "" end
	fs:SetText(text)
	if (fs:GetStringWidth() or 0) <= width then return text end
	local bounds, index = {}, 1
	while index <= #text do
		bounds[#bounds + 1] = index
		local byte = string.byte(text, index)
		index = index + (byte >= 240 and 4 or byte >= 224 and 3 or byte >= 192 and 2 or 1)
	end
	local low, high, best = 1, #bounds, 0
	while low <= high do
		local mid = math.floor((low + high) / 2)
		fs:SetText(string.sub(text, 1, bounds[mid] - 1) .. "…")
		if (fs:GetStringWidth() or 0) <= width then best, low = mid, mid + 1 else high = mid - 1 end
	end
	local result = best <= 0 and "…" or string.sub(text, 1, bounds[best] - 1) .. "…"
	fs:SetText(result)
	return result
end

local function Money(value)
	if value == nil then return "—" end
	return ns.MoneyStr and ns.MoneyStr(value) or tostring(value)
end

local function Percent(value)
	return value == nil and "—" or ("%.1f%%"):format(value)
end

local function Stamp(at)
	local ok, value = pcall(date, "%m-%d %H:%M", at)
	return ok and value or "—"
end

local function SetStatus(text, color)
	ns.businessStatus = text
	local w = ns.window
	if not w or not w.businessStatus then return end
	Fit(w.businessStatus, text or "", 982)
	local c = color or { 0.82, 0.82, 0.82 }
	w.businessStatus:SetTextColor(c[1], c[2], c[3])
end
ns.SetBusinessStatus = SetStatus

local function SummaryText(summary)
	summary = type(summary) == "table" and summary or {}
	if (tonumber(summary.count) or 0) == 0 then return "暂无成交" end
	local profit = summary.costComplete and ("利润 " .. Money(summary.profit))
		or ("已知利润 " .. Money(summary.knownProfit) .. " · 成本未完整")
	return ("数量 %d · 净回款 %s · %s"):format(summary.quantity or 0, Money(summary.net), profit)
end

local function FillSaleRow(row, sale, compact)
	local function put(key, text, color)
		local column
		for _, spec in ipairs(BUSINESS_COL) do if spec.key == key then column = spec end end
		local fs = row.fs[key]
		fs:ClearAllPoints()
		fs:SetPoint("LEFT", row, "LEFT", column.x - 8, 0)
		fs:SetWidth(column.w)
		Fit(fs, text, column.w)
		if compact and column.compactHide then fs:Hide() else fs:Show() end
		local c = color or { 0.86, 0.86, 0.86 }
		fs:SetTextColor(c[1], c[2], c[3])
	end
	local complete = sale.costComplete == true
	local coverage = sale.quantity > 0 and ((sale.quantity - sale.unknownQuantity) / sale.quantity * 100) or nil
	put("time", Stamp(sale.time))
	put("name", ns.GetInventoryItem(sale.itemID).name)
	put("quantity", tostring(sale.quantity))
	put("net", Money(sale.net))
	put("cogs", complete and Money(sale.knownCOGS) or ("未知 " .. tostring(sale.unknownQuantity) .. " 件"),
		complete and nil or { 1, 0.75, 0.3 })
	put("profit", complete and Money(sale.profit) or "—（成本未知）",
		complete and (sale.profit >= 0 and { 0.3, 0.95, 0.45 } or { 0.95, 0.4, 0.4 }) or { 1, 0.75, 0.3 })
	put("coverage", Percent(coverage))
	put("ah", AH_LABEL[sale.ah] or sale.ah)
	put("source", sale.source == "journalator" and "导入" or sale.source == "tsm" and "TSM*" or "手工")
	put("operation", sale.operationID)
	put("note", sale.note or "")
end

ns.businessView = ns.businessView or { page = 1, pages = 1, selected = nil }

function ns.MakeBusinessUI(w)
	if not w then return end
	if w.businessFrame and w._businessVer == UI_VER then return end
	if w.businessFrame and w.businessFrame.Hide then w.businessFrame:Hide() end
	local f = CreateFrame("Frame", nil, w)
	f:SetAllPoints(w)
	f:Hide()
	w.businessFrame, w._businessVer = f, UI_VER
	w.businessInputs, f.rows, f.headers = {}, {}, {}
	f.compact = false
	local automaticOperationID, operationNeedsRenewal
	local operationSecond, operationSerial
	local function NewAutomaticOperation()
		local ok, stamp = pcall(time)
		local second = ok and math.floor(tonumber(stamp) or 0) or 0
		if operationSecond ~= second then operationSecond, operationSerial = second, 0 end
		local imported = ns.GetBusinessChar().imported
		repeat
			operationSerial = operationSerial + 1
			automaticOperationID = ("manual-%d-%d"):format(second, operationSerial)
		until not imported[automaticOperationID]
		operationNeedsRenewal = false
		w.businessInputs.operation:SetText(automaticOperationID)
	end
	local function Label(parent, text, x, y, width)
		local fs = parent:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
		fs:SetPoint("TOPLEFT", parent, "TOPLEFT", x, y)
		fs:SetWidth(width)
		fs:SetJustifyH("LEFT")
		fs:SetTextColor(0.82, 0.82, 0.82)
		Fit(fs, text, width)
		return fs
	end
	local function Input(key, x, y, width)
		local box = CreateFrame("EditBox", nil, f.saleDrawer, "InputBoxTemplate")
		box:SetSize(width, 20)
		box:SetPoint("TOPLEFT", f.saleDrawer, "TOPLEFT", x, y)
		box:SetAutoFocus(false)
		box:SetJustifyH("LEFT")
		if box.SetMaxLetters then box:SetMaxLetters(240) end
		box:SetScript("OnEnterPressed", function(self) self:ClearFocus() end)
		box:SetScript("OnEscapePressed", function(self) self:ClearFocus() end)
		w.businessInputs[key] = box
		return box
	end
	local function Button(parent, text, x, y, width, onClick, tooltip)
		local b = CreateFrame("Button", nil, parent, "UIPanelButtonTemplate")
		b:SetSize(width, 22)
		b:SetPoint("TOPLEFT", parent, "TOPLEFT", x, y)
		b:SetText(text)
		b:SetScript("OnClick", onClick)
		if tooltip then
			b:SetScript("OnEnter", function(self)
				GameTooltip:SetOwner(self, "ANCHOR_BOTTOM")
				GameTooltip:AddLine(tooltip, 0.85, 0.85, 0.85, true)
				GameTooltip:Show()
			end)
			b:SetScript("OnLeave", function() GameTooltip:Hide() end)
		end
		return b
	end

	f.toolbar = f:CreateTexture(nil, "BACKGROUND")
	f.toolbar:SetPoint("TOPLEFT", f, "TOPLEFT", 8, -56)
	f.toolbar:SetSize(994, 47)
	f.toolbar:SetColorTexture(1, 1, 1, 0.025)
	f.openSaleButton = Button(f, "记成交", 14, -59, 100, function() ns.OpenSaleDrawer() end,
		"打开右侧抽屉填写成交；抽屉关闭时不显示任何输入框")
	f.importButton = Button(f, "导入卖家成交", 122, -59, 132, function()
		local result = ns.ImportJournalatorSales()
		if not result.ok then SetStatus("导入未完成：" .. tostring(result.reason), { 1, 0.75, 0.3 })
		else SetStatus(("Journalator 卖家：扫描 %d · 新增 %d · 重复 %d · 忽略 %d · 跳过 %d")
			:format(result.scanned, result.added, result.duplicates, result.ignored, result.skipped), { 0.3, 0.95, 0.45 }) end
		ns.Render()
	end, "手动再同步 Journalator seller 发票；与事件后的自动同步共用同一映射、提交和去重实现")
	f.summary = Label(f, "—", 270, -57, 526)
	f.summary:SetTextColor(0.95, 0.9, 0.7)
	w.businessStatus = f:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
	w.businessStatus:SetPoint("TOPLEFT", f, "TOPLEFT", 14, -82)
	w.businessStatus:SetWidth(982)
	w.businessStatus:SetJustifyH("LEFT")
	SetStatus("自动同步已启用：事件后先 Journalator 再 TSM；手工记成交与导入按钮保留")
	if ns.DashboardUI then
		f.daily = ns.DashboardUI.MiniDaily(f, 806, -57, 190, 42)
		f.goal = ns.DashboardUI.CompactProgress(f, 270, -98, 526)
	end

	for _, spec in ipairs(BUSINESS_COL) do
		local header = f:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
		header:SetPoint("TOPLEFT", f, "TOPLEFT", spec.x, -110)
		header:SetWidth(spec.w)
		header:SetJustifyH(spec.align or "LEFT")
		header:SetTextColor(0.8, 0.8, 0.8)
		Fit(header, spec.title, spec.w)
		f.headers[spec.key] = header
	end
	for index = 1, BUSINESS_ROWS do
		local row = CreateFrame("Button", nil, f)
		row:SetPoint("TOPLEFT", f, "TOPLEFT", 8, -134 - (index - 1) * 22)
		row:SetSize(TABLE_WIDTH, 20)
		row.bg = row:CreateTexture(nil, "BACKGROUND")
		row.bg:SetAllPoints()
		row.bg:SetColorTexture(1, 1, 1, 0.08)
		row.bg:Hide()
		row.fs = {}
		for _, spec in ipairs(BUSINESS_COL) do
			local fs = row:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
			fs:SetPoint("LEFT", row, "LEFT", spec.x - 8, 0)
			fs:SetWidth(spec.w)
			fs:SetJustifyH(spec.align or "LEFT")
			fs:SetWordWrap(false)
			fs:SetText("")
			row.fs[spec.key] = fs
		end
		row:SetScript("OnClick", function(self)
			if not self.report then return end
			ns.businessView.selected = self.report.itemID
			w.businessInputs.item:SetText(tostring(self.report.itemID))
			ns.OpenSaleDrawer()
			SetStatus("已选成交流水物品 #" .. tostring(self.report.itemID) .. "；未触发搜索或任何交易")
		end)
		row:SetScript("OnEnter", function(self) self.bg:Show() end)
		row:SetScript("OnLeave", function(self) self.bg:Hide() end)
		f.rows[index] = row
	end
	f.empty = Label(f, "暂无成交流水；点「记成交」打开抽屉，或显式点击「导入卖家成交」。", 14, -138, 978)
	f.empty:SetTextColor(1, 0.75, 0.3)

	-- 右侧抽屉：打开时主表缩到 690px，并隐藏被让出的 AH/来源/操作ID/备注列。
	f.saleDrawer = CreateFrame("Frame", nil, f)
	f.saleDrawer:SetPoint("TOPLEFT", f, "TOPLEFT", 700, -100)
	f.saleDrawer:SetSize(296, 346)
	f.saleDrawer:SetFrameLevel(20)
	f.saleDrawer.bg = f.saleDrawer:CreateTexture(nil, "BACKGROUND")
	f.saleDrawer.bg:SetAllPoints()
	f.saleDrawer.bg:SetColorTexture(0.02, 0.02, 0.03, 0.94)
	f.saleDrawer:Hide()
	f.drawerTitle = Label(f.saleDrawer, "记成交", 12, -10, 204)
	f.drawerTitle:SetTextColor(0.98, 0.9, 0.65)
	f.closeButton = Button(f.saleDrawer, "关闭", 222, -8, 62, function() ns.CloseSaleDrawer() end)
	f.inputLabels = {}
	local inputSpecs = {
		{ key = "item", text = "物品ID", labelWidth = 60, inputWidth = 206 },
		{ key = "quantity", text = "数量", labelWidth = 38, inputWidth = 206 },
		{ key = "total", text = "总价", labelWidth = 38, inputWidth = 206 },
		{ key = "unit", text = "单价", labelWidth = 38, inputWidth = 206 },
		{ key = "ah", text = "AH", labelWidth = 24, inputWidth = 206 },
		{ key = "fee", text = "实际费", labelWidth = 56, inputWidth = 206 },
		{ key = "note", text = "备注", labelWidth = 38, inputWidth = 206 },
		{ key = "operation", text = "操作ID", labelWidth = 58, inputWidth = 206 },
	}
	for index, spec in ipairs(inputSpecs) do
		local y = -44 - (index - 1) * 24
		f.inputLabels[spec.key] = Label(f.saleDrawer, spec.text, 12, y - 4, spec.labelWidth)
		Input(spec.key, 76, y, spec.inputWidth)
	end
	f.recordButton = Button(f.saleDrawer, "记成交", 12, -238, 120, function()
		local input = w.businessInputs
		local result = ns.RecordManualSale({ itemID = input.item:GetText(), quantity = input.quantity:GetText(),
			total = input.total:GetText() ~= "" and input.total:GetText() or nil,
			unitPrice = input.unit:GetText() ~= "" and input.unit:GetText() or nil,
			ah = input.ah:GetText(), fee = input.fee:GetText() ~= "" and input.fee:GetText() or nil,
			note = input.note:GetText(), operationID = input.operation:GetText() })
		if result.ok then
			operationNeedsRenewal = true -- 字段不变时保留原 ID，双击仍由核心去重。
			SetStatus(("已记成交：#%d × %d · 净回款 %s · 手续费%s；操作ID %s")
				:format(result.sale.itemID, result.sale.quantity, Money(result.sale.net),
					result.sale.feeSource == "actual" and "为实际值" or "按费率计算", result.sale.operationID),
				{ 0.3, 0.95, 0.45 })
			ns.CloseSaleDrawer()
		else
			SetStatus("未写库：" .. (result.reason == "duplicate_operation" and "重复操作ID，未重复记账" or tostring(result.reason)),
				result.reason == "duplicate_operation" and { 1, 0.75, 0.3 } or { 0.95, 0.4, 0.4 })
		end
		ns.Render()
	end, "总价/单价二选一；实际费留空按数据费率估算；操作ID防止双击重复记账")
	f.fillButton = Button(f.saleDrawer, "带入库存选中", 140, -238, 144, function()
		local id = Inventory.ParseItemID(ns.inventoryView and ns.inventoryView.selected)
		if not id then SetStatus("库存页没有可带入的选中物品", { 1, 0.75, 0.3 })
		else w.businessInputs.item:SetText(tostring(id)); SetStatus("已带入库存选中物品 #" .. id) end
	end, "只读取库存页当前选中行，不搜索、不制作、不交易")
	f.feeNote = Label(f.saleDrawer, "默认手续费按数据费率计算", 12, -270, 272)
	f.feeNote2 = Label(f.saleDrawer, "押金/上架费未计", 12, -288, 272)
	f.drawerStatus = Label(f.saleDrawer, "总价/单价二选一；实际费可留空。", 12, -314, 272)
	for _, key in ipairs({ "item", "quantity", "total", "unit", "ah", "fee", "note" }) do
		w.businessInputs[key]:SetScript("OnTextChanged", function()
			if operationNeedsRenewal and w.businessInputs.operation:GetText() == automaticOperationID then
				NewAutomaticOperation()
			end
		end)
	end
	NewAutomaticOperation()
	w.businessInputs.ah:SetText(AH_LABEL[ns.GetSelectedAH()] or "中立")
end

local function SetCompact(f, compact)
	compact = compact == true
	f.compact = compact
	for _, spec in ipairs(BUSINESS_COL) do
		local header = f.headers[spec.key]
		if header then
			if compact and spec.compactHide then header:Hide() else header:Show() end
		end
	end
	for _, row in ipairs(f.rows) do
		row:SetWidth(compact and COMPACT_WIDTH or TABLE_WIDTH)
		for _, spec in ipairs(BUSINESS_COL) do
			local fs = row.fs[spec.key]
			if compact and spec.compactHide then fs:Hide() else fs:Show() end
		end
	end
	f.empty:SetWidth(compact and 680 or 978)
	Fit(f.empty, f.empty:GetText(), compact and 680 or 978)
end

function ns.OpenSaleDrawer()
	local w = ns.window
	if not w or not w.businessFrame or w._businessVer ~= UI_VER then return false end
	w.businessFrame.saleDrawer:Show()
	SetCompact(w.businessFrame, true)
	return true
end

function ns.CloseSaleDrawer()
	local w = ns.window
	if not w or not w.businessFrame or w._businessVer ~= UI_VER then return false end
	w.businessFrame.saleDrawer:Hide()
	SetCompact(w.businessFrame, false)
	return true
end

function ns.ApplyBusinessMode(w, shown)
	if not w then return end
	if not w.businessFrame or w._businessVer ~= UI_VER then ns.MakeBusinessUI(w) end
	if w.businessFrame then
		if shown then w.businessFrame:Show() else w.businessFrame:Hide() end
	end
	if not shown and w.businessFrame then ns.CloseSaleDrawer() end
end

function ns.RenderBusiness(w, reports)
	if not w.businessFrame or w._businessVer ~= UI_VER then ns.MakeBusinessUI(w) end
	local report = reports and reports.business or ns.GetBusinessReport()
	local summaries = { report.today, report.week, report.all }
	local progress = ns.Business.GoalProgress(
		summaries[1] and summaries[1].net or 0, ns.Dashboard and ns.Dashboard.TARGET_COPPER)
	local calendar = ns.Business.CalendarReport(report.sales, report.generatedAt, 7)
	if ns.DashboardUI then
		if not w.businessFrame.daily then w.businessFrame.daily = ns.DashboardUI.MiniDaily(w.businessFrame, 806, -57, 190, 42) end
		if not w.businessFrame.goal then w.businessFrame.goal = ns.DashboardUI.CompactProgress(w.businessFrame, 270, -98, 526) end
		w.businessFrame.daily:Render(calendar)
		w.businessFrame.goal:Render(progress)
	end
	local compact = ("今日 %s（%s）· 已知利润 %s ｜ 滚动7日 %s ｜ 累计 %s")
		:format(Money(summaries[1] and summaries[1].net), progress.pct and ("%.1f%%"):format(progress.pct) or "—",
			Money(summaries[1] and summaries[1].knownProfit), Money(summaries[2] and summaries[2].net), Money(summaries[3] and summaries[3].net))
	Fit(w.businessFrame.summary, compact, 526)
	local sales = {}
	for _, sale in ipairs(report.sales) do sales[#sales + 1] = sale end
	table.sort(sales, function(a, b) return (a.time or 0) > (b.time or 0) end)
	local view = ns.businessView
	view.pages = math.max(1, math.ceil(#sales / BUSINESS_ROWS))
	view.page = math.max(1, math.min(view.pages, view.page or 1))
	local first = (view.page - 1) * BUSINESS_ROWS
	for index = 1, BUSINESS_ROWS do
		local row, sale = w.businessFrame.rows[index], sales[first + index]
		row.report = sale
		if sale then row:Show(); FillSaleRow(row, sale, w.businessFrame.compact) else row:Hide(); row.report = nil end
	end
	if #sales > 0 then w.businessFrame.empty:Hide() else w.businessFrame.empty:Show() end
	Fit(w.sub, "", 982)
	if w.note then Fit(w.note, "TSM*=手续费与AH按费率/角色阵营推断；不自动挂单、买卖、交易、制作或发邮件。SKU/库龄见复盘。", 990) end
	if w.pageText then w.pageText:SetText(("第 %d / %d 页 · 成交 %d 笔"):format(view.page, view.pages, #sales)) end
end
