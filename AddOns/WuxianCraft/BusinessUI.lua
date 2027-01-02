-- 无限千金（WuxianCraft）0.25.0：销售紧凑流水表、悬停卡与按需右侧「记成交」抽屉（近7自然日/同步与成本覆盖可观测）
-- 自动同步只更新状态并调度已有渲染；不搜索、不制作、不买卖、不挂单、不发送邮件。
local addonName, ns = ...
local Inventory = ns.Inventory
local UI_VER = "0.25.0"
local BUSINESS_ROWS = 12
local TABLE_WIDTH = 994
local COMPACT_WIDTH = 690
local BUSINESS_COL = {
	{ key = "time", title = "时间", x = 14, w = 128 },
	{ key = "name", title = "物品", x = 150, w = 104 },
	{ key = "quantity", title = "数量", x = 262, w = 40, align = "RIGHT" },
	{ key = "net", title = "净回款", x = 310, w = 88, align = "RIGHT" },
	{ key = "cogs", title = "已匹配成本", x = 406, w = 92, align = "RIGHT" },
	{ key = "profit", title = "实现利润", x = 506, w = 96, align = "RIGHT" },
	{ key = "coverage", title = "成本覆盖", x = 610, w = 72, align = "RIGHT" },
	{ key = "ah", title = "AH", x = 690, w = 42, compactHide = true },
	{ key = "source", title = "来源", x = 740, w = 56, compactHide = true },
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

local function TightMoney(value)
	if value == nil then return "—" end
	local c = tonumber(value) or 0
	local sign = c < 0 and "-" or ""
	local av = math.abs(c)
	local gold = av / 10000
	if gold >= 1e8 then return ("%s%.1f亿金"):format(sign, gold / 1e8) end
	if gold >= 1e4 then return ("%s%.1f万金"):format(sign, gold / 1e4) end
	if gold >= 100 then return ("%s%d金"):format(sign, math.floor(gold + 0.5)) end
	if gold >= 1 then return ("%s%.1f金"):format(sign, gold) end
	if av >= 100 then return ("%s%.1f银"):format(sign, av / 100) end
	return ("%s%d铜"):format(sign, math.floor(av + 0.5))
end

local function TightQty(value)
	local n = tonumber(value) or 0
	local sign = n < 0 and "-" or ""
	local av = math.abs(n)
	if av >= 1e8 then return ("%s%.1f亿"):format(sign, av / 1e8) end
	if av >= 1e7 then return ("%s%.1f亿"):format(sign, av / 1e8) end
	if av >= 1e4 then return ("%s%d万"):format(sign, math.floor(av / 1e4 + 0.5)) end
	return tostring(n)
end

local function Percent(value)
	return value == nil and "—" or ("%.1f%%"):format(value)
end

local function Stamp(at)
	local ok, value = pcall(date, "%Y-%m-%d %H:%M", at)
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
	local function put(key, text, color, tight)
		local column
		for _, spec in ipairs(BUSINESS_COL) do if spec.key == key then column = spec end end
		local fs = row.fs[key]
		fs:ClearAllPoints()
		fs:SetPoint("LEFT", row, "LEFT", column.x - 8, 0)
		fs:SetWidth(column.w)
		if key == "name" then
			local full = tostring(text or "")
			local shown = Fit(fs, full, column.w)
			row.nameFull, row.nameTruncated = full, shown ~= full
		else
			-- 时间/数量/金额/覆盖等关键字段绝不截断省略；列宽不足时只缩短大数格式。
			fs:SetText(tostring(text or ""))
			if tight and (fs.GetStringWidth and fs:GetStringWidth(fs) or 0) > column.w then
				fs:SetText(tostring(tight))
			end
		end
		if compact and column.compactHide then fs:Hide() else fs:Show() end
		local c = color or { 0.86, 0.86, 0.86 }
		fs:SetTextColor(c[1], c[2], c[3])
	end
	local complete = sale.costComplete == true
	local coverage = sale.quantity > 0 and ((sale.quantity - sale.unknownQuantity) / sale.quantity * 100) or nil
	local item = nil
	if ns.GetInventoryItem then
		local ok, value = pcall(ns.GetInventoryItem, sale.itemID)
		if ok and type(value) == "table" then item = value end
	end
	local itemName = (item and item.name) or ("物品#" .. tostring(sale.itemID or "?"))
	put("time", Stamp(sale.time))
	put("name", itemName)
	put("quantity", tostring(sale.quantity), nil, TightQty(sale.quantity))
	put("net", Money(sale.net), nil, TightMoney(sale.net))
	local unknownCogs = "未知 " .. tostring(sale.unknownQuantity) .. " 件"
	put("cogs", complete and Money(sale.knownCOGS) or unknownCogs,
		complete and nil or { 1, 0.75, 0.3 },
		complete and TightMoney(sale.knownCOGS) or ("未知" .. TightQty(sale.unknownQuantity) .. "件"))
	put("profit", complete and Money(sale.profit) or "—（成本未知）",
		complete and (sale.profit >= 0 and { 0.3, 0.95, 0.45 } or { 0.95, 0.4, 0.4 }) or { 1, 0.75, 0.3 },
		complete and TightMoney(sale.profit) or "—成本未知")
	put("coverage", Percent(coverage))
	put("ah", AH_LABEL[sale.ah] or sale.ah)
	put("source", sale.source == "journalator" and "导入" or sale.source == "tsm" and "TSM*" or "手工")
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
	f.toolbar:SetPoint("TOPLEFT", f, "TOPLEFT", 8, -42)
	f.toolbar:SetSize(994, 28)
	f.toolbar:SetColorTexture(1, 1, 1, 0.03)
	f.openSaleButton = Button(f, "记成交", 14, -45, 100, function()
		if f.moreMenu then f.moreMenu:Hide() end
		ns.OpenSaleDrawer()
	end, "打开右侧抽屉填写成交；抽屉关闭时不显示任何输入框")
	f.openSaleButton:SetFrameLevel(2)
	f.importButton = Button(f, "导入卖家成交", 122, -45, 132, function()
		if f.moreMenu then f.moreMenu:Hide() end
		local result = ns.ImportJournalatorSales()
		if not result.ok then SetStatus("导入未完成：" .. tostring(result.reason), { 1, 0.75, 0.3 })
		else SetStatus(("Journalator 卖家：扫描 %d · 新增 %d · 重复 %d · 忽略 %d · 跳过 %d")
			:format(result.scanned, result.added, result.duplicates, result.ignored, result.skipped), { 0.3, 0.95, 0.45 }) end
		ns.Render()
	end, "手动再同步 Journalator seller 发票；与事件后的自动同步共用同一映射、提交和去重实现")
	f.importButton:SetFrameLevel(2)
	f.moreButton = Button(f, "更多 ▼", 262, -45, 84, function()
		if not f.moreMenu then return end
		if f.moreMenu:IsShown() then f.moreMenu:Hide() else f.moreMenu:Show() end
	end, "自动同步状态、多周期摘要与费用/AH 推导口径（只读）")
	f.moreButton:SetFrameLevel(2)
	w.businessStatus = f:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
	w.businessStatus:SetPoint("TOPLEFT", f, "TOPLEFT", 14, -70)
	w.businessStatus:SetWidth(982)
	w.businessStatus:SetJustifyH("LEFT")
	w.businessStatus:SetWordWrap(false)
	SetStatus("自动同步已启用：事件后先 Journalator 再 TSM；手工记成交与导入按钮保留")

	-- 「更多」只读信息面板：自动同步最新状态、多周期摘要与 TSM/手续费口径；无写操作。
	f.moreMenu = CreateFrame("Frame", nil, f)
	f.moreMenu:SetPoint("TOPLEFT", f, "TOPLEFT", 262, -68)
	f.moreMenu:SetSize(560, 96)
	f.moreMenu:SetFrameLevel(28)
	f.moreMenu.bg = f.moreMenu:CreateTexture(nil, "BACKGROUND")
	f.moreMenu.bg:SetAllPoints()
	f.moreMenu.bg:SetColorTexture(0.03, 0.04, 0.06, 0.96)
	f.moreMenu.close = Button(f.moreMenu, "关闭", 494, -4, 56, function() f.moreMenu:Hide() end)
	f.moreSyncLabel = Label(f.moreMenu, "自动同步：—", 10, -8, 478)
	f.moreSummaryLabel = Label(f.moreMenu, "今日/7日/累计：—", 10, -30, 540)
	f.moreFeeLabel = Label(f.moreMenu, "TSM*=手续费与AH按费率/角色阵营推断；不自动挂单、买卖、交易、制作或发邮件。", 10, -52, 540)
	f.moreNoteLabel = Label(f.moreMenu, "点击流水行：选中物品并打开右侧抽屉；不触发搜索或任何交易。", 10, -74, 540)
	f.moreMenu:Hide()

	for _, spec in ipairs(BUSINESS_COL) do
		local header = f:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
		header:SetPoint("TOPLEFT", f, "TOPLEFT", spec.x, -94)
		header:SetWidth(spec.w)
		header:SetJustifyH(spec.align or "LEFT")
		header:SetWordWrap(false)
		header:SetTextColor(0.8, 0.8, 0.8)
		header:SetText(spec.title)
		f.headers[spec.key] = header
	end
	for index = 1, BUSINESS_ROWS do
		local row = CreateFrame("Button", nil, f)
		row:SetPoint("TOPLEFT", f, "TOPLEFT", 8, -116 - (index - 1) * 22)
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
			if f.moreMenu then f.moreMenu:Hide() end
			GameTooltip:Hide()
			if ns.HideRowCard then ns.HideRowCard() end
			ns.businessView.selected = self.report.itemID
			w.businessInputs.item:SetText(tostring(self.report.itemID))
			ns.OpenSaleDrawer()
			SetStatus("已选成交流水物品 #" .. tostring(self.report.itemID) .. "；未触发搜索或任何交易")
		end)
		row:SetScript("OnEnter", function(self)
			if not self.report then return end
			self.bg:Show()
			if ns.ShowRowTooltip then ns.ShowRowTooltip(self, { sale = self.report }, nil) end
			if self.nameTruncated and self.nameFull and self.nameFull ~= "" then
				GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
				GameTooltip:AddLine(self.nameFull, 0.95, 0.9, 0.7, true)
				GameTooltip:Show()
			end
		end)
		row:SetScript("OnLeave", function(self)
			self.bg:Hide()
			GameTooltip:Hide()
			if ns.HideRowCard then ns.HideRowCard() end
		end)
		f.rows[index] = row
	end
	f.empty = Label(f, "暂无成交流水；点「记成交」打开抽屉，或显式点击「导入卖家成交」。", 14, -120, 978)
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
	if w.businessFrame.moreMenu then w.businessFrame.moreMenu:Hide() end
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
	if not shown and w.businessFrame then
		ns.CloseSaleDrawer()
		if w.businessFrame.moreMenu then w.businessFrame.moreMenu:Hide() end
	end
end

local function SyncLine(report)
	local sync = type(report) == "table" and type(report.salesSync) == "table" and report.salesSync or nil
	if sync and sync.available then
		return ("自动同步 %s · %s · 来源 %s · 新增 %d%s"):format(
			tostring(sync.timeText or "时间未知"), sync.ok == true and "成功" or "失败/部分失败",
			tostring(sync.source or "—"), tonumber(sync.added) or 0,
			(tonumber(sync.failed) or 0) > 0 and (" · 失败 " .. tostring(sync.failed)) or "")
	end
	return "最近自动同步：本次会话尚未同步（事件后先 Journalator 再 TSM）"
end

local function CoverageLine(report)
	local coverage = type(report) == "table" and type(report.costCoverage) == "table" and report.costCoverage or nil
	local pct, known, unknown = nil, 0, 0
	if coverage then
		pct, known, unknown = tonumber(coverage.pct), tonumber(coverage.knownQuantity) or 0, tonumber(coverage.unknownQuantity) or 0
	else
		local all = type(report) == "table" and type(report.all) == "table" and report.all or {}
		local qty, unk = tonumber(all.quantity) or 0, tonumber(all.unknownQuantity) or 0
		known, unknown = math.max(0, qty - unk), unk
		pct = qty > 0 and known / qty * 100 or nil
	end
	local head = pct and ("成本覆盖 %.1f%%（已知 %d / 未知 %d 件）"):format(pct, known, unknown) or "成本覆盖 —（暂无成交）"
	local skus = type(report) == "table" and type(report.unknownCostSkus) == "table" and report.unknownCostSkus or {}
	local count = type(report) == "table" and tonumber(report.unknownCostSkuCount) or #skus
	if count and count > 0 then
		local parts = {}
		for index = 1, math.min(3, #skus) do
			local sku = skus[index]
			parts[#parts + 1] = ("%s(净额 %s，成本未知)"):format(
				tostring(sku.name or ("物品#" .. tostring(sku.itemID or "?"))), Money(sku.net))
		end
		head = head .. (" · 未知成本SKU %d 个%s"):format(count,
			#parts > 0 and (" Top：" .. table.concat(parts, "、")) or "")
	elseif pct and pct >= 100 - 1e-9 then
		head = head .. " · 无未知成本SKU"
	end
	return head
end

function ns.RenderBusiness(w, reports)
	if not w.businessFrame or w._businessVer ~= UI_VER then ns.MakeBusinessUI(w) end
	local report = reports and reports.business or ns.GetBusinessReport()
	local summaries = { report.today, report.week, report.all }
	local today, week, all = summaries[1] or {}, summaries[2] or {}, summaries[3] or {}
	local target = ns.GetTodayTarget and ns.GetTodayTarget()
		or (ns.Dashboard and ns.Dashboard.TARGET_COPPER) or ns.DEFAULT_TODAY_TARGET
	local progress = ns.Business.GoalProgress(today.net or 0, target)
	local periods = ("今日 %s（目标%s · %s）· 已知利润 %s ｜ 近7自然日 %s ｜ 累计 %s")
		:format(Money(today.net), Money(target), progress.pct and ("%.1f%%"):format(progress.pct) or "—",
			Money(today.knownProfit), Money(week.net), Money(all.net))
	local autoSyncLine = SyncLine(report)
	local coverageLine = CoverageLine(report)
	if w.businessFrame.moreSyncLabel then Fit(w.businessFrame.moreSyncLabel, autoSyncLine, 478) end
	if w.businessFrame.moreSummaryLabel then Fit(w.businessFrame.moreSummaryLabel, periods, 540) end
	if w.businessFrame.moreFeeLabel then Fit(w.businessFrame.moreFeeLabel, coverageLine, 540) end
	if w.businessFrame.moreNoteLabel then
		Fit(w.businessFrame.moreNoteLabel, "TSM*=手续费/AH按费率推断；近7自然日含今日；点行开抽屉不搜索。", 540)
	end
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
		if sale then
			row:Show()
			FillSaleRow(row, sale, w.businessFrame.compact)
		else
			row:Hide()
			row.report = nil
			row.nameFull, row.nameTruncated = nil, nil
		end
	end
	if #sales > 0 then w.businessFrame.empty:Hide() else w.businessFrame.empty:Show() end
	Fit(w.sub, "销售 · 成交流水", 270)
	if ns.SetPageSummary then
		ns.SetPageSummary(("成交 %d 笔 · 净回款 %s"):format(#sales, Money(all.net)), {
			title = "销售摘要",
			lines = {
				periods,
				autoSyncLine,
				coverageLine,
				"今日=本地自然日；近7自然日=含今日7个自然日；TSM*=手续费与AH按费率/角色阵营推断。",
				"点击行选中物品并打开右侧抽屉，不触发搜索或任何交易；完整字段见悬停卡。",
			},
		})
	end
	if w.note then
		Fit(w.note, ("今日 %s · 近7自然日 %s · 累计 %s · %s · %s")
			:format(Money(today.net), Money(week.net), Money(all.net), coverageLine,
				autoSyncLine:sub(1, 24) .. " · 详细口径见「更多」"), 990)
	end
	if w.pageText then w.pageText:SetText(("第 %d / %d 页 · 成交 %d 笔"):format(view.page, view.pages, #sales)) end
end
