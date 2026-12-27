-- 无限千金（WuxianCraft）0.17.2：第四模式「经营账本」界面
-- 仅响应玩家显式按钮/行点击；不搜索、不制作、不买卖、不挂单、不发送邮件。
local addonName, ns = ...
local Inventory = ns.Inventory
local UI_VER = "0.17.2"
local BUSINESS_ROWS = 8
local BUSINESS_COL = {
	{ key = "time", title = "时间", x = 14, w = 66 },
	{ key = "name", title = "物品", x = 86, w = 160 },
	{ key = "quantity", title = "数量", x = 252, w = 54, align = "RIGHT" },
	{ key = "net", title = "净回款", x = 312, w = 92, align = "RIGHT" },
	{ key = "cogs", title = "已匹配成本", x = 410, w = 92, align = "RIGHT" },
	{ key = "profit", title = "实现利润", x = 508, w = 92, align = "RIGHT" },
	{ key = "coverage", title = "成本覆盖", x = 606, w = 72, align = "RIGHT" },
	{ key = "ah", title = "AH/来源", x = 684, w = 96 },
	{ key = "operation", title = "操作ID/备注", x = 786, w = 210 },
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
	w.businessStatus:SetText(Fit(w.businessStatus, text or "", 982))
	local c = color or { 0.82, 0.82, 0.82 }
	w.businessStatus:SetTextColor(c[1], c[2], c[3])
end

local function SummaryText(summary)
	if summary.count == 0 then return "暂无成交" end
	local profit = summary.costComplete and ("利润 " .. Money(summary.profit))
		or ("已知利润 " .. Money(summary.knownProfit) .. " · 成本未完整")
	return ("数量 %d · 净回款 %s · %s"):format(summary.quantity, Money(summary.net), profit)
end

local function FillSaleRow(row, sale)
	local function put(key, text, color)
		local column
		for _, spec in ipairs(BUSINESS_COL) do if spec.key == key then column = spec end end
		local fs = row.fs[key]
		fs:ClearAllPoints()
		fs:SetPoint("LEFT", row, "LEFT", column.x - 8, 0)
		fs:SetWidth(column.w)
		fs:SetText(Fit(fs, text, column.w))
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
	put("ah", (AH_LABEL[sale.ah] or sale.ah) .. "·" .. (sale.source == "journalator" and "导入" or "手工"))
	put("operation", sale.operationID .. (sale.note ~= "" and (" · " .. sale.note) or ""))
end

ns.businessView = ns.businessView or { page = 1, pages = 1, selected = nil }

function ns.MakeBusinessUI(w)
	if not w then return end
	if w.businessFrame and w._businessVer == UI_VER then return end
	if w.businessFrame and w.businessFrame.Hide then w.businessFrame.Hide(w.businessFrame) end
	local f = CreateFrame("Frame", nil, w)
	f:SetAllPoints(w)
	f:Hide()
	w.businessFrame, w._businessVer = f, UI_VER
	w.businessInputs, f.rows, f.review = {}, {}, {}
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
	local function Label(text, x, y, width)
		local fs = f:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
		fs:SetPoint("TOPLEFT", f, "TOPLEFT", x, y)
		fs:SetWidth(width)
		fs:SetJustifyH("LEFT")
		fs:SetTextColor(0.82, 0.82, 0.82)
		fs:SetText(Fit(fs, text, width))
		return fs
	end
	local function Input(key, x, y, width)
		local box = CreateFrame("EditBox", nil, f, "InputBoxTemplate")
		box:SetSize(width, 20)
		box:SetPoint("TOPLEFT", f, "TOPLEFT", x, y)
		box:SetAutoFocus(false)
		box:SetJustifyH("LEFT")
		if box.SetMaxLetters then box:SetMaxLetters(240) end
		box:SetScript("OnEnterPressed", function(self) self:ClearFocus() end)
		box:SetScript("OnEscapePressed", function(self) self:ClearFocus() end)
		w.businessInputs[key] = box
		return box
	end
	local function Button(text, x, y, width, onClick, tooltip)
		local b = CreateFrame("Button", nil, f, "UIPanelButtonTemplate")
		b:SetSize(width, 20)
		b:SetPoint("TOPLEFT", f, "TOPLEFT", x, y)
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
	for index, x in ipairs({ 14, 342, 670 }) do
		local tile = f:CreateTexture(nil, "BACKGROUND")
		tile:SetPoint("TOPLEFT", f, "TOPLEFT", x, -50)
		tile:SetSize(326, 52)
		tile:SetColorTexture(1, 1, 1, 0.035)
		f["summaryTitle" .. index] = Label(index == 1 and "今日真实回款" or index == 2 and "近 7 日真实回款" or "累计真实回款", x + 6, -55, 314)
		f["summaryValue" .. index] = Label("—", x + 6, -76, 314)
		f["summaryValue" .. index]:SetTextColor(0.95, 0.9, 0.7)
	end
	for _, y in ipairs({ -108, -134 }) do
		local band = f:CreateTexture(nil, "BACKGROUND")
		band:SetPoint("TOPLEFT", f, "TOPLEFT", 8, y)
		band:SetSize(994, 27)
		band:SetColorTexture(1, 1, 1, 0.025)
	end
	-- 标签按实机 GameFontNormalSmall 字宽留余量；保留原 4/8px 控件间距与按钮位置。
	f.inputLabels = {}
	local inputSpecs = {
		{ key = "item", text = "物品ID", labelX = 14, labelWidth = 60, inputX = 78, inputWidth = 70 },
		{ key = "quantity", text = "数量", labelX = 152, labelWidth = 38, inputX = 194, inputWidth = 46 },
		{ key = "total", text = "总价", labelX = 248, labelWidth = 38, inputX = 290, inputWidth = 72 },
		{ key = "unit", text = "单价", labelX = 370, labelWidth = 38, inputX = 412, inputWidth = 64 },
		{ key = "ah", text = "AH", labelX = 484, labelWidth = 24, inputX = 512, inputWidth = 52 },
		{ key = "fee", text = "实际费", labelX = 572, labelWidth = 56, inputX = 632, inputWidth = 66 },
		{ key = "note", text = "备注", labelX = 706, labelWidth = 38, inputX = 748, inputWidth = 102 },
	}
	for _, spec in ipairs(inputSpecs) do
		f.inputLabels[spec.key] = Label(spec.text, spec.labelX, -117, spec.labelWidth)
		Input(spec.key, spec.inputX, -111, spec.inputWidth)
	end
	f.recordButton = Button("记成交", 858, -111, 138, function()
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
		else
			SetStatus("未写库：" .. (result.reason == "duplicate_operation" and "重复操作ID，未重复记账" or tostring(result.reason)),
				result.reason == "duplicate_operation" and { 1, 0.75, 0.3 } or { 0.95, 0.4, 0.4 })
		end
		ns.Render()
	end, "总价/单价二选一；实际费留空按 WuxianCraftData.feeRate 估算；操作ID用于防双击重复记账")
	f.operationLabel = Label("操作ID", 14, -143, 58)
	Input("operation", 76, -137, 190)
	f.importButton = Button("导入卖家成交", 274, -137, 130, function()
		local result = ns.ImportJournalatorSales()
		if not result.ok then SetStatus("导入未完成：" .. tostring(result.reason), { 1, 0.75, 0.3 })
		else SetStatus(("Journalator 卖家：扫描 %d · 新增 %d · 重复 %d · 忽略 %d · 跳过 %d")
			:format(result.scanned, result.added, result.duplicates, result.ignored, result.skipped), { 0.3, 0.95, 0.45 }) end
		ns.Render()
	end, "只读 Journalator 已加载的 seller 发票；按当前角色/realm 域过滤，成交归属取 source.faction，与当前查看 AH 无关")
	f.fillButton = Button("带入库存选中", 412, -137, 110, function()
		local id = Inventory.ParseItemID(ns.inventoryView and ns.inventoryView.selected)
		if not id then SetStatus("库存页没有可带入的选中物品", { 1, 0.75, 0.3 })
		else w.businessInputs.item:SetText(tostring(id)); SetStatus("已带入库存选中物品 #" .. id, nil) end
	end, "只读取库存页当前选中行，不搜索、不制作、不交易")
	f.feeNote = Label("默认手续费按数据费率计算；押金/上架费未计", 530, -143, 466)
	w.businessStatus = f:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
	w.businessStatus:SetPoint("TOPLEFT", f, "TOPLEFT", 14, -167)
	w.businessStatus:SetWidth(982)
	w.businessStatus:SetJustifyH("LEFT")
	SetStatus("手工记成交与 Journalator 导入均只由按钮触发")
	for _, spec in ipairs(BUSINESS_COL) do
		local header = f:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
		header:SetPoint("TOPLEFT", f, "TOPLEFT", spec.x, -190)
		header:SetWidth(spec.w)
		header:SetJustifyH(spec.align or "LEFT")
		header:SetTextColor(0.8, 0.8, 0.8)
		header:SetText(Fit(header, spec.title, spec.w))
	end
	for index = 1, BUSINESS_ROWS do
		local row = CreateFrame("Button", nil, f)
		row:SetPoint("TOPLEFT", f, "TOPLEFT", 8, -208 - (index - 1) * 20)
		row:SetSize(994, 18)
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
			if self.report then
				ns.businessView.selected = self.report.itemID
				w.businessInputs.item:SetText(tostring(self.report.itemID))
				SetStatus("已选成交流水物品 #" .. tostring(self.report.itemID) .. "；未触发搜索或任何交易", nil)
			end
		end)
		row:SetScript("OnEnter", function(self) self.bg:Show() end)
		row:SetScript("OnLeave", function(self) self.bg:Hide() end)
		f.rows[index] = row
	end
	for index = 1, 5 do
		f.review[index] = Label("—", 14, -382 - (index - 1) * 17, 982)
		f.review[index]:SetTextColor(index == 1 and 0.95 or 0.78, index == 1 and 0.9 or 0.78, index == 1 and 0.7 or 0.78)
	end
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

function ns.ApplyBusinessMode(w, shown)
	if not w then return end
	if not w.businessFrame or w._businessVer ~= UI_VER then ns.MakeBusinessUI(w) end
	if w.businessFrame then
		if shown then w.businessFrame:Show() else w.businessFrame:Hide() end
	end
end

function ns.RenderBusiness(w)
	if not w.businessFrame or w._businessVer ~= UI_VER then ns.MakeBusinessUI(w) end
	local report = ns.GetBusinessReport()
	local summaries = { report.today, report.week, report.all }
	for index, summary in ipairs(summaries) do
		w.businessFrame["summaryValue" .. index]:SetText(Fit(w.businessFrame["summaryValue" .. index], SummaryText(summary), 314))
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
		if sale then row:Show(); FillSaleRow(row, sale) else row:Hide(); row.report = nil end
	end
	local skuText = {}
	for index = 1, 3 do
		local sku = report.skus[index]
		skuText[#skuText + 1] = sku and ("#%d %s · 数量%d · 净回款%s · COGS%s · 利润%s · 覆盖%s")
			:format(sku.itemID, sku.name, sku.quantity, Money(sku.net), Money(sku.knownCOGS),
				sku.costComplete and Money(sku.profit) or "—", Percent(sku.costCoveragePct)) or "—"
	end
	w.businessFrame.review[1]:SetText(Fit(w.businessFrame.review[1], "SKU 复盘 · " .. table.concat(skuText, " ｜ "), 982))
	local lots = {}
	for index = 1, 2 do
		local lot = report.inventory[index]
		lots[#lots + 1] = lot and ("#%d %s · 余%d · 库龄%s天 · 占用%s · 日销%s · 周转%s天%s")
			:format(lot.itemID, lot.name, lot.remaining, lot.ageDays == nil and "—" or lot.ageDays,
				Money(lot.knownCost), lot.dailySold == nil and "—" or ("%.2f"):format(lot.dailySold),
				lot.turnoverDays == nil and "—" or ("%.1f"):format(lot.turnoverDays), lot.stale and " · 长期未售" or "") or "—"
	end
	w.businessFrame.review[2]:SetText(Fit(w.businessFrame.review[2], "库龄/周转 · " .. table.concat(lots, " ｜ "), 982))
	w.businessFrame.review[3]:SetText(Fit(w.businessFrame.review[3],
		("口径：实现利润=净回款-已匹配FIFO成本；未知成本数量不按0；≥%d天标长期未售；周转样本不足显示—；估算不是成交承诺。")
			:format(report.staleDays), 982))
	w.businessFrame.review[4]:SetText(Fit(w.businessFrame.review[4],
		"手续费：手工默认按数据费率计算并标注，实际值优先；Journalator 使用 consignment。未计押金/上架费。", 982))
	w.businessFrame.review[5]:SetText(Fit(w.businessFrame.review[5],
		("成交流水 %d 笔 · 已匹配成本 %s · 未知成本 %d 件 · 未计押金/上架费")
			:format(report.all.count, Money(report.all.knownCOGS), report.all.unknownQuantity), 982))
	Fit(w.sub, "", 700)
	if w.note then Fit(w.note, "销售账本只记录回款与成本证据；不替玩家挂单、买卖、交易、制作或发送邮件。", 990) end
	if w.pageText then w.pageText:SetText(("第 %d / %d 页 · 成交 %d 笔"):format(view.page, view.pages, #sales)) end
end
