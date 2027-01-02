-- 无限千金（WuxianCraft）0.24.0：统一窗口壳、生产/复盘分页与经营驾驶舱
-- 自动销售同步只写销售/库存流水；流程页仍只读取现有经营/库存报告，不生成生产计划，不触发交易或制作。
local addonName, ns = ...
local UI_VER = "0.24.0"
local TARGET_COPPER = 10000000
local STAGE = {
	today = { "todayFrame", "今日经营 · 从现有账目看下一步" },
	produce = { "produceFrame", "生产 · 已归档制作批次" },
	review = { "reviewFrame", "复盘 · 经营 / 生产" },
}
local REVIEW_TABS = {
	{ "business", "经营", 616 },
	{ "production", "生产", 704 },
}

local function Fit(fs, text, width)
	text = tostring(text or "")
	fs:SetText(text)
	if width <= 0 or (fs:GetStringWidth() or 0) <= width then return text end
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
	local result = best == 0 and "…" or string.sub(text, 1, bounds[best] - 1) .. "…"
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

local function Stamp(value)
	if value == nil then return "—" end
	local ok, text = pcall(date, "%m-%d %H:%M", value)
	return ok and text or "—"
end

local function SummaryText(summary)
	summary = type(summary) == "table" and summary or {}
	if (tonumber(summary.count) or 0) == 0 then return "暂无成交 · 净回款 " .. Money(summary.net) .. " · 利润 —" end
	local profit = summary.costComplete and ("完整利润 " .. Money(summary.profit))
		or ("已知利润 " .. Money(summary.knownProfit) .. " · 成本未完整")
	return ("成交 %d 笔 / %d 件 · 净回款 %s · %s"):format(summary.count, summary.quantity or 0,
		Money(summary.net), profit)
end

-- 共享图表只使用固定容量控件：创建发生在 UI 重建期，Render 只改位置、尺寸、颜色、文字和可见性。
local CHART = {
	net = { 0.224, 0.529, 0.898 }, cost = { 0.224, 0.529, 0.898 }, fee = { 0.851, 0.349, 0.149 },
	profit = { 0.098, 0.620, 0.439 }, good = { 0.047, 0.639, 0.047 }, warning = { 0.980, 0.698, 0.098 },
	serious = { 0.925, 0.514, 0.353 }, critical = { 0.816, 0.231, 0.231 }, text = { 0.92, 0.94, 0.96 },
	muted = { 0.54, 0.53, 0.51 }, axis = { 0.22, 0.22, 0.21 }, surface = { 0.102, 0.102, 0.098 },
}
local DashboardUI = {}
ns.DashboardUI = DashboardUI

local function ShortMoney(value)
	value = tonumber(value) or 0
	local gold = value / 10000
	if math.abs(gold) >= 1e8 then return ("%.1f亿金"):format(gold / 1e8) end
	if math.abs(gold) >= 10000 then return ("%.1f万金"):format(gold / 10000) end
	if math.abs(gold) >= 100 then return ("%d金"):format(math.floor(gold + 0.5)) end
	return Money(value)
end

local function ShortMoneyBare(value)
	value = tonumber(value) or 0
	local sign = value < 0 and "-" or ""
	local gold = math.abs(value) / 10000
	if gold >= 1e8 then return ("%s%.1f亿"):format(sign, gold / 1e8) end
	if gold >= 1e4 then return ("%s%.1f万"):format(sign, gold / 1e4) end
	if gold >= 100 then return ("%s%d金"):format(sign, math.floor(gold + 0.5)) end
	if gold >= 1 then return ("%s%.1f金"):format(sign, gold) end
	return Money(value)
end

local function FitChartText(fs, full, compact, width)
	full = tostring(full or "")
	compact = tostring(compact or full)
	fs:SetText(full)
	local function widthOf() return fs.GetStringWidth and fs:GetStringWidth(fs) or 0 end
	if width and width > 0 and widthOf() > width then fs:SetText(compact) end
	if width and width > 0 and widthOf() > width then Fit(fs, fs:GetText(fs), width) end
	return fs
end

local function ChartLabel(parent, text, x, y, width, color)
	local fs = parent:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
	fs:SetPoint("TOPLEFT", parent, "TOPLEFT", x, y)
	fs:SetWidth(width)
	fs:SetJustifyH("LEFT")
	fs:SetWordWrap(false)
	fs:SetTextColor(color[1], color[2], color[3])
	Fit(fs, text, width)
	return fs
end

local function ChartTexture(parent, color, alpha)
	local texture = parent:CreateTexture(nil, "BACKGROUND")
	texture:SetColorTexture(color[1], color[2], color[3], alpha or 1)
	texture:Hide()
	return texture
end

local function PlaceTexture(texture, parent, x, y, width, height)
	if width <= 0 or height <= 0 then texture:Hide(); return end
	texture:ClearAllPoints()
	texture:SetPoint("TOPLEFT", parent, "TOPLEFT", x, -y)
	texture:SetSize(width, height)
	texture:Show()
end

local function ChartFrame(parent, x, y, width, height)
	local frame = CreateFrame("Frame", nil, parent)
	frame:SetPoint("TOPLEFT", parent, "TOPLEFT", x, y)
	frame:SetSize(width, height)
	frame.totalWidth, frame.plotWidth = width, width
	frame.dashboard = true
	return frame
end

function DashboardUI.DailyBars(parent, x, y, width, height)
	local chart = ChartFrame(parent, x, y, width, height)
	chart.title = ChartLabel(chart, "近7个自然日 · 净回款 / 已知利润", 0, 0, width - 180, CHART.text)
	chart.subtitle = ChartLabel(chart, "—", 0, -16, width - 180, CHART.muted)
	chart.legendNet = ChartTexture(chart, CHART.net)
	chart.legendProfit = ChartTexture(chart, CHART.profit)
	chart.legendNetText = ChartLabel(chart, "净回款", width - 170, 0, 70, CHART.text)
	chart.legendProfitText = ChartLabel(chart, "已知利润", width - 90, 0, 86, CHART.text)
	PlaceTexture(chart.legendNet, chart, width - 178, 4, 6, 8)
	PlaceTexture(chart.legendProfit, chart, width - 98, 4, 6, 8)
	chart.empty = ChartLabel(chart, "暂无已记成交 · 等待自动同步或首单入账", 0, -50, width, CHART.warning)
	chart.axis = ChartTexture(chart, CHART.axis)
	chart.goal = ChartTexture(chart, CHART.warning)
	chart.bars = {}
	for index = 1, 7 do
		local row = { today = ChartTexture(chart, CHART.text, 0.06), net = ChartTexture(chart, CHART.net),
			profit = ChartTexture(chart, CHART.profit), value = ChartLabel(chart, "—", 0, -30, 1, CHART.text),
			date = ChartLabel(chart, "—", 0, -88, 1, CHART.muted) }
		row.hit = CreateFrame("Button", nil, chart)
		row.hit:SetScript("OnEnter", function(self)
			if not self.detail then return end
			GameTooltip:SetOwner(self, "ANCHOR_BOTTOM")
			GameTooltip:AddLine(self.detail, 0.85, 0.85, 0.85, true)
			GameTooltip:Show()
		end)
		row.hit:SetScript("OnLeave", function() GameTooltip:Hide() end)
		chart.bars[index] = row
	end
	function chart:Render(model, options)
		model, options = type(model) == "table" and model or {}, type(options) == "table" and options or {}
		local days, week = type(model.days) == "table" and model.days or {}, type(model.week) == "table" and model.week or {}
		local count, minimum, maximum, highestNet = 0, 0, 0, nil
		for _, day in ipairs(days) do
			count = count + (tonumber(day.count) or 0)
			local net = tonumber(day.net) or 0
			if highestNet == nil or net > highestNet then highestNet = net end
			for _, value in ipairs({ net, tonumber(day.knownProfit) or 0 }) do
				minimum, maximum = math.min(minimum, value), math.max(maximum, value)
			end
		end
		local plotWidth, plotTop, plotHeight = math.max(1, width - 8), 46, math.max(1, height - 106)
		local actual = math.max(math.abs(minimum), math.abs(maximum))
		local target = tonumber(options.target)
		self.goalShown = target ~= nil and target > 0 and actual > 0 and target <= actual * 1.25
		local upper = math.max(maximum, self.goalShown and target or 0)
		local scale = math.max(1, upper - minimum)
		self.totalWidth, self.plotWidth, self.scale = plotWidth, plotWidth, scale
		local zero = plotTop + upper / scale * plotHeight
		PlaceTexture(self.axis, self, 0, zero, plotWidth, 1)
		if self.goalShown then PlaceTexture(self.goal, self, 0, plotTop + (upper - target) / scale * plotHeight, plotWidth, 1)
		else self.goal:Hide() end
		local slot = plotWidth / 7
		for index = 1, 7 do
			local row, day = self.bars[index], days[index]
			if day then
				local net, profit = tonumber(day.net) or 0, tonumber(day.knownProfit) or 0
				local x0 = (index - 1) * slot
				local barWidth = math.max(1, math.floor((slot - 8) / 2))
				PlaceTexture(row.today, self, x0, plotTop, slot - 2, plotHeight)
				if not day.today then row.today:Hide() end
				for _, spec in ipairs({ { row.net, net, x0 + 2 }, { row.profit, profit, x0 + 4 + barWidth } }) do
					local barHeight = math.abs(spec[2]) / scale * plotHeight
					PlaceTexture(spec[1], self, spec[3], spec[2] >= 0 and zero - barHeight or zero, barWidth, barHeight)
				end
				Fit(row.value, ShortMoney(net), slot - 2)
				row.value:Show(); row.date:Show()
				row.value:ClearAllPoints(); row.value:SetPoint("TOPLEFT", self, "TOPLEFT", x0, -32); row.value:SetWidth(slot - 2)
				Fit(row.date, day.label or "—", slot - 2)
				row.date:ClearAllPoints(); row.date:SetPoint("TOPLEFT", self, "TOPLEFT", x0, -90); row.date:SetWidth(slot - 2)
				row.hit:ClearAllPoints(); row.hit:SetPoint("TOPLEFT", self, "TOPLEFT", x0, -plotTop)
				row.hit:SetSize(slot, plotHeight); row.hit:Show()
				row.hit.detail = ("%s · 成交 %d 笔 · 净回款 %s · 已知利润 %s · 成本%s")
					:format(day.label or "—", day.count or 0, Money(net), Money(profit), day.costComplete == false and "未完整" or "完整")
			else
				row.today:Hide(); row.net:Hide(); row.profit:Hide(); row.value:Hide(); row.date:Hide(); row.hit:Hide()
			end
		end
		local average = (tonumber(week.count) or 0) > 0 and (tonumber(week.net) or 0) / #days or 0
		local highest = highestNet or 0
		local note = ("合计 %s · 日均 %s · 最高日 %s"):format(Money(week.net), Money(average), Money(highest))
		if target and target > 0 and not self.goalShown then
			note = note .. " · 目标 " .. Money(target) .. " 高于实际刻度，未压扁柱体"
		elseif self.goalShown then
			note = note .. " · 目标线 " .. Money(target)
		end
		if (tonumber(week.count) or 0) > 0 and week.costComplete == false then note = note .. " · 已知利润" end
		Fit(self.subtitle, note, width)
		if count == 0 then self.empty:Show() else self.empty:Hide() end
	end
	chart:Render({ days = {}, week = {} })
	return chart
end

function DashboardUI.RankBars(parent, x, y, width, height)
	local chart = ChartFrame(parent, x, y, width, height)
	chart.title = ChartLabel(chart, "SKU 已知利润 Top 6 · 正负排行", 0, 0, width, CHART.text)
	chart.subtitle = ChartLabel(chart, "—", 0, -16, width, CHART.muted)
	chart.empty = ChartLabel(chart, "暂无已知利润 SKU · 未知成本保持 —", 0, -46, width, CHART.warning)
	chart.axis = ChartTexture(chart, CHART.axis)
	chart.rows = {}
	for index = 1, 6 do
		local row = { label = ChartLabel(chart, "—", 0, -30, 150, CHART.text), bar = ChartTexture(chart, CHART.profit),
			value = ChartLabel(chart, "—", width - 150, -30, 146, CHART.text), hit = CreateFrame("Button", nil, chart) }
		row.hit:SetScript("OnEnter", function(self)
			if not self.detail then return end
			GameTooltip:SetOwner(self, "ANCHOR_BOTTOM")
			GameTooltip:AddLine(self.detail, 0.85, 0.85, 0.85, true)
			GameTooltip:Show()
		end)
		row.hit:SetScript("OnLeave", function() GameTooltip:Hide() end)
		chart.rows[index] = row
	end
	function chart:Render(model)
		model = type(model) == "table" and model or {}
		local rows = type(model.rows) == "table" and model.rows or {}
		local maximum = 0
		for _, row in ipairs(rows) do maximum = math.max(maximum, math.abs(tonumber(row.value) or 0)) end
		local labelWidth, valueWidth = math.min(170, math.floor(width * 0.36)), 150
		local area = math.max(1, width - labelWidth - valueWidth - 8)
		local center = labelWidth + area / 2
		PlaceTexture(self.axis, self, center, 30, 1, math.max(1, height - 34))
		for index = 1, 6 do
			local slot, row = self.rows[index], rows[index]
			if row and slot then
				local value, rowY = tonumber(row.value) or 0, 32 + (index - 1) * math.max(12, math.floor((height - 34) / 6))
				local length = maximum > 0 and math.abs(value) / maximum * area / 2 or 0
				local color = value >= 0 and CHART.profit or CHART.critical
				slot.bar:SetColorTexture(color[1], color[2], color[3], 1)
				PlaceTexture(slot.bar, self, value >= 0 and center or center - length, rowY + 2, length, 8)
				slot.label:Show(); slot.value:Show()
				Fit(slot.label, row.name or ("#" .. tostring(row.itemID)), labelWidth - 4)
				slot.label:ClearAllPoints(); slot.label:SetPoint("TOPLEFT", self, "TOPLEFT", 0, -rowY); slot.label:SetWidth(labelWidth - 4)
				Fit(slot.value, ("%s · %.0f%%"):format(Money(value), tonumber(row.sharePct) or 0), valueWidth)
				slot.value:ClearAllPoints(); slot.value:SetPoint("TOPLEFT", self, "TOPLEFT", width - valueWidth, -rowY); slot.value:SetWidth(valueWidth)
				slot.hit:ClearAllPoints(); slot.hit:SetPoint("TOPLEFT", self, "TOPLEFT", 0, -rowY)
				slot.hit:SetSize(width, math.max(12, math.floor((height - 34) / 6))); slot.hit:Show()
				slot.hit.detail = ("%s · 已知利润 %s · 绝对值占比 %.1f%%")
					:format(row.name or ("#" .. tostring(row.itemID)), Money(value), tonumber(row.sharePct) or 0)
			else
				slot.label:Hide(); slot.bar:Hide(); slot.value:Hide(); slot.hit:Hide()
			end
		end
		Fit(self.subtitle, ("条长=绝对值占比 · 未知成本 %d 个已排除"):format(tonumber(model.unknownCount) or 0), width)
		if #rows == 0 then self.empty:Show() else self.empty:Hide() end
	end
	chart:Render({ rows = {}, unknownCount = 0 })
	return chart
end

function DashboardUI.Metric(parent, x, y, width, height)
	local metric = ChartFrame(parent, x, y, width, height)
	metric.bg = ChartTexture(metric, CHART.text, 0.035); PlaceTexture(metric.bg, metric, 0, 0, width, height)
	metric.accent = ChartTexture(metric, CHART.net); PlaceTexture(metric.accent, metric, 0, 0, 3, height)
	metric.title = ChartLabel(metric, "—", 10, -5, width - 18, CHART.muted)
	metric.value = metric:CreateFontString(nil, "OVERLAY", "GameFontNormalLarge")
	metric.value:SetPoint("TOPLEFT", metric, "TOPLEFT", 10, -20)
	metric.value:SetWidth(width - 18); metric.value:SetJustifyH("LEFT"); metric.value:SetWordWrap(false)
	metric.sub = ChartLabel(metric, "—", 10, -39, width - 18, CHART.muted)
	metric.track = ChartTexture(metric, CHART.axis); metric.fill = ChartTexture(metric, CHART.net)
	function metric:Render(spec)
		spec = type(spec) == "table" and spec or {}
		local color = CHART[spec.tone or "net"] or CHART.net
		metric.accent:SetColorTexture(color[1], color[2], color[3], 1)
		metric.value:SetTextColor(color[1], color[2], color[3])
		Fit(metric.title, spec.title or "—", width - 18)
		Fit(metric.value, spec.value == nil and "—" or tostring(spec.value), width - 18)
		Fit(metric.sub, spec.sub or "—", width - 18)
		local ratio = tonumber(spec.ratio)
		if ratio then
			ratio = math.max(0, math.min(1, ratio))
			PlaceTexture(metric.track, metric, 10, height - 6, width - 20, 3)
			metric.fill:SetColorTexture(color[1], color[2], color[3], 1)
			PlaceTexture(metric.fill, metric, 10, height - 6, (width - 20) * ratio, 3)
		else metric.track:Hide(); metric.fill:Hide() end
	end
	metric:Render({})
	return metric
end

function DashboardUI.Progress(parent, x, y, width)
	local progress = ChartFrame(parent, x, y, width, 26)
	progress.label = ChartLabel(progress, "—", 0, 0, width, CHART.text)
	progress.track = ChartTexture(progress, CHART.axis)
	progress.fill = ChartTexture(progress, CHART.net)
	function progress:Render(model)
		model = type(model) == "table" and model or {}
		local ratio = math.max(0, math.min(1, tonumber(model.ratio) or 0))
		local color = CHART[model.tone or "net"] or CHART.net
		progress.overrun = (tonumber(model.pct) or 0) > 100
		progress.label:SetTextColor(color[1], color[2], color[3])
		Fit(progress.label, model.text or "—", width)
		PlaceTexture(progress.track, progress, 0, 18, width, 4)
		progress.fill:SetColorTexture(color[1], color[2], color[3], 1)
		PlaceTexture(progress.fill, progress, 0, 18, width * ratio, 4)
	end
	progress:Render({})
	return progress
end

function DashboardUI.CompactProgress(parent, x, y, width)
	local progress = ChartFrame(parent, x, y, width, 4)
	progress.track = ChartTexture(progress, CHART.axis)
	progress.fill = ChartTexture(progress, CHART.net)
	PlaceTexture(progress.track, progress, 0, 0, width, 4)
	function progress:Render(model)
		model = type(model) == "table" and model or {}
		local color = CHART[model.exceeded and "good" or model.met and "good" or "net"] or CHART.net
		progress.overrun = model.exceeded == true
		progress.fill:SetColorTexture(color[1], color[2], color[3], 1)
		PlaceTexture(progress.fill, progress, 0, 0, width * math.max(0, math.min(1, tonumber(model.ratio) or 0)), 4)
	end
	progress:Render({})
	return progress
end

function DashboardUI.Conclusion(parent, x, y, width)
	local conclusion = ChartFrame(parent, x, y, width, 34)
	conclusion.bg = ChartTexture(conclusion, CHART.text, 0.035)
	PlaceTexture(conclusion.bg, conclusion, 0, 0, width, 34)
	conclusion.accent = ChartTexture(conclusion, CHART.net)
	conclusion.title = ChartLabel(conclusion, "—", 12, -3, width - 20, CHART.text)
	conclusion.detail = ChartLabel(conclusion, "—", 12, -18, width - 20, CHART.muted)
	function conclusion:Render(model)
		model = type(model) == "table" and model or {}
		local color = CHART[model.tone or "net"] or CHART.net
		PlaceTexture(conclusion.accent, conclusion, 0, 0, 4, 34)
		conclusion.accent:SetColorTexture(color[1], color[2], color[3], 1)
		Fit(conclusion.title, model.title or "—", width - 20)
		Fit(conclusion.detail, model.detail or "—", width - 20)
	end
	conclusion:Render({})
	return conclusion
end

function DashboardUI.StackedBar(parent, x, y, width)
	local chart = ChartFrame(parent, x, y, width, 62)
	chart.title = ChartLabel(chart, "累计构成 · 仅成本完整成交", 0, 0, width, CHART.text)
	chart.subtitle = ChartLabel(chart, "—", 0, -16, width, CHART.muted)
	chart.empty = ChartLabel(chart, "暂无成本完整成交", 0, -34, width, CHART.warning)
	chart.segments = {}
	local colors = { CHART.cost, CHART.fee, CHART.profit }
	for index = 1, 3 do
		chart.segments[index] = { bar = ChartTexture(chart, colors[index]), swatch = ChartTexture(chart, colors[index]),
			label = ChartLabel(chart, "—", (index - 1) * width / 3 + 9, -46, width / 3 - 13, CHART.text) }
	end
	function chart:Render(model)
		model = type(model) == "table" and model or {}
		local segments = type(model.segments) == "table" and model.segments or {}
		local offset, show = 0, #segments > 0
		for index = 1, 3 do
			local slot, segment = chart.segments[index], segments[index]
			if segment then
				local segmentWidth = width * math.max(0, math.min(100, tonumber(segment.pct) or 0)) / 100
				PlaceTexture(slot.bar, chart, offset, 30, math.max(0, segmentWidth - (index < #segments and 2 or 0)), 10)
				offset = offset + segmentWidth
				PlaceTexture(slot.swatch, chart, (index - 1) * width / 3, 47, 5, 8)
				slot.label:Show()
				Fit(slot.label, ("%s %s · %.1f%%"):format(segment.label, Money(segment.value), segment.pct), width / 3 - 13)
			else slot.bar:Hide(); slot.swatch:Hide(); slot.label:Hide() end
		end
		Fit(chart.subtitle, show and ("总流水 %s · 已知利润 %s · %d 笔完整成交")
			:format(Money(model.gross), Money(model.knownProfit), model.count or 0)
			or (model.hasLoss and ("存在亏损 · 已知利润 %s，不绘制负宽构成"):format(Money(model.knownProfit))
				or "未知成本销售不混入构成；无成本完整成交时保持空态"), width)
		Fit(chart.empty, model.hasLoss and "存在亏损 · 构成条保持空态" or "暂无成本完整成交", width)
		if show then chart.empty:Hide() else chart.empty:Show() end
	end
	chart:Render({})
	return chart
end

function DashboardUI.AgeBars(parent, x, y, width, height)
	local chart = ChartFrame(parent, x, y, width, height)
	chart.title = ChartLabel(chart, "库龄分布 · 已知批次成本", 0, 0, width, CHART.text)
	chart.subtitle = ChartLabel(chart, "—", 0, -16, width, CHART.muted)
	chart.rows = {}
	for index = 1, 4 do
		chart.rows[index] = { label = ChartLabel(chart, "—", 0, -30, 68, CHART.text),
			bar = ChartTexture(chart, CHART.net), value = ChartLabel(chart, "—", width - 155, -30, 150, CHART.text) }
	end
	function chart:Render(model)
		model = type(model) == "table" and model or {}
		local buckets = type(model.buckets) == "table" and model.buckets or {}
		local maximum = 0
		for _, bucket in ipairs(buckets) do maximum = math.max(maximum, tonumber(bucket.cost) or 0) end
		local barWidth = math.max(1, width - 230)
		for index = 1, 4 do
			local slot, bucket = chart.rows[index], buckets[index]
			if bucket then
				local cost, rowY = tonumber(bucket.cost) or 0, 32 + (index - 1) * 16
				slot.label:Show(); slot.value:Show()
				Fit(slot.label, bucket.label or "—", 68)
				slot.label:ClearAllPoints(); slot.label:SetPoint("TOPLEFT", chart, "TOPLEFT", 0, -rowY)
				PlaceTexture(slot.bar, chart, 74, rowY + 2, maximum > 0 and cost / maximum * barWidth or 0, 8)
				local pct = (tonumber(model.knownCost) or 0) > 0 and cost / model.knownCost * 100 or 0
				Fit(slot.value, ("%s · %.1f%% · %d批"):format(Money(cost), pct, bucket.lots or 0), 150)
				slot.value:ClearAllPoints(); slot.value:SetPoint("TOPLEFT", chart, "TOPLEFT", width - 155, -rowY)
			else slot.label:Hide(); slot.bar:Hide(); slot.value:Hide() end
		end
		Fit(chart.subtitle, ("≥%d天 %s · 未知成本 %d批 · 未知年龄 %d批")
			:format(model.staleDays or 30, Money(model.staleCost), model.unknownCostLots or 0, model.unknownAgeLots or 0), width)
	end
	chart:Render({})
	return chart
end

function DashboardUI.MiniDaily(parent, x, y, width, height)
	local chart = ChartFrame(parent, x, y, width, height)
	chart.title = ChartLabel(chart, "近7自然日净回款", 0, 0, width, CHART.text)
	chart.bars = {}
	for index = 1, 7 do chart.bars[index] = ChartTexture(chart, CHART.net) end
	function chart:Render(model)
		model = type(model) == "table" and model or {}
		local days, minimum, maximum = type(model.days) == "table" and model.days or {}, 0, 0
		for _, day in ipairs(days) do
			local value = tonumber(day.net) or 0
			minimum, maximum = math.min(minimum, value), math.max(maximum, value)
		end
		local slot, plotTop, plotHeight = width / 7, 14, height - 16
		local scale = math.max(1, maximum - minimum)
		local zero = plotTop + maximum / scale * plotHeight
		for index = 1, 7 do
			local day = days[index]
			if day then
				local value = tonumber(day.net) or 0
				local barHeight = scale > 0 and math.abs(value) / scale * plotHeight or 0
				PlaceTexture(chart.bars[index], chart, (index - 1) * slot + 1,
					value >= 0 and zero - barHeight or zero, math.max(1, slot - 2), barHeight)
			else chart.bars[index]:Hide() end
		end
	end
	chart:Render({})
	return chart
end

-- 生产页图表与既有 DailyBars/RankBars 一样只创建固定槽位；Render 不新增 frame 或 texture。
function DashboardUI.DailyCostBars(parent, x, y, width, height)
	local chart = ChartFrame(parent, x, y, width, height)
	chart.title = ChartLabel(chart, "近7自然日 · 制作已知成本", 0, 0, width, CHART.text)
	chart.subtitle = ChartLabel(chart, "—", 0, -16, width, CHART.muted)
	chart.empty = ChartLabel(chart, "近7日暂无制作记录", 0, -52, width, CHART.warning)
	chart.axis = ChartTexture(chart, CHART.axis)
	chart.bars = {}
	for index = 1, 7 do
		local row = { bar = ChartTexture(chart, CHART.cost),
			value = ChartLabel(chart, "—", 0, -31, 1, CHART.text),
			date = ChartLabel(chart, "—", 0, -(height - 28), 1, CHART.muted) }
		row.hit = CreateFrame("Button", nil, chart)
		row.hit:SetScript("OnEnter", function(self)
			if not self.detail then return end
			GameTooltip:SetOwner(self, "ANCHOR_BOTTOM")
			GameTooltip:AddLine(self.detail, 0.85, 0.85, 0.85, true)
			GameTooltip:Show()
		end)
		row.hit:SetScript("OnLeave", function() GameTooltip:Hide() end)
		chart.bars[index] = row
	end
	function chart:Render(model)
		model = type(model) == "table" and model or {}
		local days = type(model.days) == "table" and model.days or {}
		local maximum, count = 0, 0
		for _, day in ipairs(days) do
			count = count + (tonumber(day.count) or 0)
			maximum = math.max(maximum, tonumber(day.knownCost) or 0)
		end
		local plotWidth, plotTop, plotHeight = math.max(1, width), 47, math.max(1, height - 82)
		local dateY = height - 28
		local slot = plotWidth / 7
		PlaceTexture(self.axis, self, 0, plotTop + plotHeight, plotWidth, 1)
		for index = 1, 7 do
			local row, day = self.bars[index], days[index]
			if day and count > 0 then
				local x0 = (index - 1) * slot
				local value = tonumber(day.knownCost) or 0
				local color = (tonumber(day.incomplete) or 0) > 0 and CHART.warning or CHART.cost
				row.bar:SetColorTexture(color[1], color[2], color[3], 1)
				PlaceTexture(row.bar, self, x0 + 3, plotTop + plotHeight - (maximum > 0 and value / maximum * plotHeight or 0),
					math.max(1, slot - 6), maximum > 0 and value / maximum * plotHeight or 0)
				row.value:Show(); row.date:Show()
				row.value:ClearAllPoints(); row.value:SetPoint("TOPLEFT", self, "TOPLEFT", x0, -31); row.value:SetWidth(slot - 4)
				FitChartText(row.value, ShortMoney(value), ShortMoneyBare(value), slot - 4)
				row.date:ClearAllPoints(); row.date:SetPoint("TOPLEFT", self, "TOPLEFT", x0, -dateY); row.date:SetWidth(slot - 4)
				Fit(row.date, day.label or "—", slot - 4)
				row.hit:ClearAllPoints(); row.hit:SetPoint("TOPLEFT", self, "TOPLEFT", x0, -plotTop)
				row.hit:SetSize(slot, plotHeight + 25); row.hit:Show()
				row.hit.detail = ("%s · %d 次 · %d 件 · 已知成本 %s · 完整 %d / 未完整 %d")
					:format(day.label or "—", day.count or 0, day.quantity or 0, Money(value), day.complete or 0, day.incomplete or 0)
			else
				row.bar:Hide(); row.value:Hide(); row.date:Hide(); row.hit:Hide()
			end
		end
		local subFull = ("合计%s · 日均%s · 最高%s · 完整%d/未完整%d")
			:format(ShortMoney(model.knownCost), ShortMoney(model.average), ShortMoney(model.highest),
				model.complete or 0, model.incomplete or 0)
		local subCompact = ("合计%s · 日均%s · 最高%s · 完整%d/未完整%d")
			:format(ShortMoneyBare(model.knownCost), ShortMoneyBare(model.average), ShortMoneyBare(model.highest),
				model.complete or 0, model.incomplete or 0)
		FitChartText(self.subtitle, subFull, subCompact, width)
		if count == 0 then self.empty:Show() else self.empty:Hide() end
	end
	chart:Render({})
	return chart
end

function DashboardUI.CostMixBars(parent, x, y, width, height)
	local chart = ChartFrame(parent, x, y, width, height)
	chart.title = ChartLabel(chart, "近7自然日 · 原料成本构成 Top 5", 0, 0, width, CHART.text)
	chart.subtitle = ChartLabel(chart, "—", 0, -16, width, CHART.muted)
	chart.empty = ChartLabel(chart, "近7日暂无投料记录", 0, -52, width, CHART.warning)
	chart.rows = {}
	for index = 1, 6 do
		local row = { label = ChartLabel(chart, "—", 0, -31, 150, CHART.text),
			bar = ChartTexture(chart, CHART.cost), value = ChartLabel(chart, "—", width - 140, -31, 140, CHART.text) }
		row.hit = CreateFrame("Button", nil, chart)
		row.hit:SetScript("OnEnter", function(self)
			if not self.detail then return end
			GameTooltip:SetOwner(self, "ANCHOR_BOTTOM")
			GameTooltip:AddLine(self.detail, 0.85, 0.85, 0.85, true)
			GameTooltip:Show()
		end)
		row.hit:SetScript("OnLeave", function() GameTooltip:Hide() end)
		chart.rows[index] = row
	end
	function chart:Render(model)
		model = type(model) == "table" and model or {}
		local rows = type(model.rows) == "table" and model.rows or {}
		local maximum = 0
		for _, row in ipairs(rows) do maximum = math.max(maximum, tonumber(row.knownCost) or 0) end
		local labelWidth, valueWidth, pitch = 150, 140, 15
		local barWidth = math.max(1, width - labelWidth - valueWidth - 16)
		for index = 1, 6 do
			local slot, row = self.rows[index], rows[index]
			if row then
				local value, rowY = tonumber(row.knownCost) or 0, 31 + (index - 1) * pitch
				slot.label:Show(); slot.value:Show()
				Fit(slot.label, row.name or ("#" .. tostring(row.itemID or "")), labelWidth)
				slot.label:ClearAllPoints(); slot.label:SetPoint("TOPLEFT", self, "TOPLEFT", 0, -rowY); slot.label:SetWidth(labelWidth)
				PlaceTexture(slot.bar, self, labelWidth + 8, rowY + 3, maximum > 0 and value / maximum * barWidth or 0, 7)
				FitChartText(slot.value, ("%s · %s"):format(ShortMoney(value), Percent(row.sharePct)),
					("%s · %s"):format(ShortMoneyBare(value), Percent(row.sharePct)), valueWidth)
				slot.value:ClearAllPoints(); slot.value:SetPoint("TOPLEFT", self, "TOPLEFT", width - valueWidth, -rowY); slot.value:SetWidth(valueWidth)
				slot.hit:ClearAllPoints(); slot.hit:SetPoint("TOPLEFT", self, "TOPLEFT", 0, -rowY)
				slot.hit:SetSize(width, pitch); slot.hit:Show()
				slot.hit.detail = ("%s · 数量 %s · 已知成本 %s · 占比 %s")
					:format(row.name or ("#" .. tostring(row.itemID or "")), tostring(row.quantity or 0), Money(value), Percent(row.sharePct))
			else
				slot.label:Hide(); slot.bar:Hide(); slot.value:Hide(); slot.hit:Hide()
			end
		end
		local mixSubFull = ("近7日已知原料成本 %s · 完整 %d 笔 · 缺成本 %d 笔")
			:format(ShortMoney(model.knownCost), model.completeCount or 0, model.incompleteCount or 0)
		local mixSubCompact = ("近7日已知原料成本 %s · 完整 %d 笔 · 缺成本 %d 笔")
			:format(ShortMoneyBare(model.knownCost), model.completeCount or 0, model.incompleteCount or 0)
		FitChartText(self.subtitle, mixSubFull, mixSubCompact, width)
		if #rows == 0 then self.empty:Show() else self.empty:Hide() end
	end
	chart:Render({})
	return chart
end

local function Label(f, key, text, x, y, width, color)
	local fs = f:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
	fs:SetPoint("TOPLEFT", f, "TOPLEFT", x, y)
	fs:SetWidth(width)
	fs:SetJustifyH("LEFT")
	fs:SetWordWrap(false)
	local c = color or { 0.82, 0.82, 0.82 }
	fs:SetTextColor(c[1], c[2], c[3])
	Fit(fs, text, width)
	if key then f[key] = fs end
	if f.texts then f.texts[#f.texts + 1] = fs end
	return fs
end

local function Button(f, text, x, y, width, onClick)
	local button = CreateFrame("Button", nil, f, "UIPanelButtonTemplate")
	button:SetSize(width, 22)
	button:SetPoint("TOPLEFT", f, "TOPLEFT", x, y)
	button:SetText(text)
	button:SetScript("OnClick", onClick)
	return button
end

local function Page(key)
	local w = ns.window
	local f = CreateFrame("Frame", nil, w)
	f:SetAllPoints(w)
	f:Hide()
	f.texts = {}
	w[key] = f
	return f
end

local function MakeToday()
	local f = Page("todayFrame")
	f.conclusion = DashboardUI.Conclusion(f, 16, -56, 978)
	f.title, f.summary = f.conclusion.title, f.conclusion.detail
	f.kpis = {}
	for index = 1, 4 do f.kpis[index] = DashboardUI.Metric(f, 16 + (index - 1) * 246, -96, 230, 58) end
	f.daily = DashboardUI.DailyBars(f, 16, -162, 978, 136)
	Label(f, nil, "行动清单 · 保留原待办口径 · 点击右侧跳转", 20, -302, 970, { 0.98, 0.9, 0.65 })
	f.todos, f.todoButtons = {}, {}
	local specs = {
		{ "stock", "待备料", "inventory", "实盘未知或账实不一致的关注原料；没有计划缺口就不生成采购数。", "去备料" },
		{ "produce", "待生产", "produce", "当前没有生产计划/MRP 数据；待生产 —，不会伪造生产单。", "去生产" },
		{ "sales", "待记销售", "business", "Journalator/TSM 自动同步已接入；没有可核对的未记成交队列时保持 —，手工入口仍可兜底。", "去记销售" },
		{ "review", "待复盘", "review", "未知成本、无销售数据或周转样本不足时提示复盘。", "去复盘" },
	}
	for index, spec in ipairs(specs) do
		local y = -320 - (index - 1) * 32
		local band = f:CreateTexture(nil, "BACKGROUND")
		band:SetPoint("TOPLEFT", f, "TOPLEFT", 16, y)
		band:SetSize(978, 27)
		band:SetColorTexture(1, 1, 1, 0.025)
		f.todos[index] = Label(f, nil, spec[2] .. " · " .. spec[4], 24, y - 6, 850)
		local mode = spec[3]
		f.todoButtons[mode] = Button(f, spec[5], 882, y - 2, 104, function()
			ns.SetMode(mode)
			if mode == "business" and ns.OpenSaleDrawer then ns.OpenSaleDrawer() end
		end)
	end
	f.todoEmpty = Label(f, "todoEmpty", "—", 20, -448, 970, { 1, 0.75, 0.3 })
	f.empty = f.todoEmpty
	f.status = Label(f, "status", "自然日图表与滚动7日分开；无写操作，未知生产/待记销售数量保持 —。", 20, -472, 970)
	return f
end

local PRODUCTION_COL = {
	time = { key = "time", title = "时间", x = 0, w = 94, sortable = true },
	name = { key = "name", title = "产物", x = 100, w = 170 },
	quantity = { key = "quantity", title = "产出", x = 276, w = 52 },
	unitCost = { key = "unitCost", title = "单件成本", x = 334, w = 155, sortable = true },
	totalCost = { key = "totalCost", title = "总成本", x = 495, w = 180, sortable = true },
	status = { key = "status", title = "状态", x = 681, w = 180 },
	remaining = { key = "remaining", title = "剩余/产出", x = 867, w = 103, sortable = true },
}
local PRODUCTION_COLUMNS = { "time", "name", "quantity", "unitCost", "totalCost", "status", "remaining" }
local PRODUCTION_ROWS = 12

local function ProductionButton(f, text, x, y, width, onClick)
	local button = Button(f, text, x, y, width, onClick)
	button:SetSize(width, 20)
	return button
end

local function SetProductionEnabled(button, enabled)
	if enabled then
		if button.Enable then button:Enable() else button._enabled = true end
	else
		if button.Disable then button:Disable() else button._enabled = false end
	end
	local fs = button:GetFontString()
	if fs then
		if enabled then fs:SetTextColor(1, 1, 1) else fs:SetTextColor(0.42, 0.42, 0.42) end
	end
end

local function MakeProduce()
	local f = Page("produceFrame")
	local state = type(ns.productionView) == "table" and ns.productionView or { filter = "all", sort = "time", desc = true, page = 1 }
	ns.productionView = state
	f.chips = {}
	for _, spec in ipairs({
		{ "all", "全部", 16, 104 }, { "recent", "近7日", 126, 112 },
		{ "incomplete", "未完整", 244, 120 }, { "instock", "在库", 370, 104 },
	}) do
		local key, title, x, width = spec[1], spec[2], spec[3], spec[4]
		local chip = ProductionButton(f, title, x, -44, width, function()
			ns.productionView.filter, ns.productionView.page = key, 1
			if ns.HideRowCard then ns.HideRowCard() end
			ns.Render()
		end)
		chip.title, chip.fitWidth = title, width - 10
		f.chips[key] = chip
	end
	f.sortReset = ProductionButton(f, "回到最新", 486, -44, 92, function()
		ns.productionView.sort, ns.productionView.desc, ns.productionView.page = "time", true, 1
		if ns.HideRowCard then ns.HideRowCard() end
		ns.Render()
	end)
	f.pickButton = ProductionButton(f, "去选品", 590, -44, 100, function() ns.SetMode("craft") end)
	f.prev = ProductionButton(f, "‹ 上一页", 744, -44, 80, function()
		ns.productionView.page = math.max(1, (tonumber(ns.productionView.page) or 1) - 1)
		if ns.HideRowCard then ns.HideRowCard() end
		ns.Render()
	end)
	f.pageText = Label(f, nil, "1/1", 830, -47, 70, { 0.92, 0.94, 0.96 })
	f.pageText:SetJustifyH("CENTER")
	f.next = ProductionButton(f, "下一页 ›", 906, -44, 84, function()
		ns.productionView.page = (tonumber(ns.productionView.page) or 1) + 1
		if ns.HideRowCard then ns.HideRowCard() end
		ns.Render()
	end)

	f.headers = {}
	for _, key in ipairs(PRODUCTION_COLUMNS) do
		local spec = PRODUCTION_COL[key]
		local header = CreateFrame("Button", nil, f)
		header:SetSize(spec.w, 18)
		header:SetPoint("TOPLEFT", f, "TOPLEFT", 16 + spec.x, -68)
		header.spec = spec
		header.fs = header:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
		header.fs:SetPoint("LEFT", header, "LEFT", 0, 0)
		header.fs:SetWidth(spec.w); header.fs:SetJustifyH("LEFT"); header.fs:SetWordWrap(false)
		header.fs:SetTextColor(0.8, 0.8, 0.8)
		Fit(header.fs, spec.title, spec.w)
		header:SetScript("OnClick", function()
			if not spec.sortable then return end
			local view = ns.productionView
			if view.sort == spec.key then view.desc = not (view.desc == true)
			else view.sort, view.desc = spec.key, true end
			view.page = 1
			if ns.HideRowCard then ns.HideRowCard() end
			ns.Render()
		end)
		f.headers[key] = header
	end

	f.rows = {}
	for index = 1, PRODUCTION_ROWS do
		local row = CreateFrame("Button", nil, f)
		row:SetPoint("TOPLEFT", f, "TOPLEFT", 16, -90 - (index - 1) * 28)
		row:SetSize(970, 24)
		row.bg = row:CreateTexture(nil, "BACKGROUND")
		row.bg:SetAllPoints(); row.bg:SetColorTexture(1, 1, 1, 0.08); row.bg:Hide()
		row.fs = {}
		for _, key in ipairs(PRODUCTION_COLUMNS) do
			local spec = PRODUCTION_COL[key]
			local fs = row:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
			fs:SetPoint("LEFT", row, "LEFT", spec.x, 0)
			fs:SetWidth(spec.w); fs:SetJustifyH("LEFT"); fs:SetWordWrap(false); fs:SetText("")
			row.fs[key] = fs
		end
		row:SetScript("OnEnter", function(self)
			if not self.productionRun then return end
			self.bg:Show()
			if ns.ShowRowTooltip then
				ns.ShowRowTooltip(self, { productionRun = self.productionRun,
					previousRun = self.productionRun.previousRun })
			end
		end)
		row:SetScript("OnLeave", function(self)
			self.bg:Hide()
			if ns.HideRowCard then ns.HideRowCard() end
		end)
		row:Hide()
		f.rows[index] = row
	end
	f.empty = Label(f, "empty", "暂无制作记录 · 首次制作完成后自动归档", 24, -94, 940, CHART.warning)
	f.empty:Hide()
	f.note = Label(f, "note", "只读归档 · 制作完成自动入账；成本按消耗批次FIFO；未完整不计单件趋势/不按0；在库仅剩余批次；仅当前角色；0.15.0前无记录。", 20, -462, 970)
	f.status = Label(f, "status", "—", 20, -480, 970)
	f.lines = f.rows
	return f
end

local function MakeReview()
	local f = Page("reviewFrame")
	f.conclusion = DashboardUI.Conclusion(f, 16, -56, 978)
	f.title = f.conclusion.title
	f.kpis = {}
	for index = 1, 4 do f.kpis[index] = DashboardUI.Metric(f, 16 + (index - 1) * 246, -96, 230, 58) end
	f.daily = DashboardUI.DailyBars(f, 16, -164, 470, 126)
	f.composition = DashboardUI.StackedBar(f, 502, -164, 492)
	f.coverage = DashboardUI.Progress(f, 502, -236, 492)
	f.summaries = { Label(f, nil, "今日 / 7日 / 累计 · —", 502, -272, 492) }
	f.ranking = DashboardUI.RankBars(f, 16, -292, 470, 132)
	f.age = DashboardUI.AgeBars(f, 502, -292, 492, 132)
	f.skus, f.lots = {}, {}
	f.quality = Label(f, "quality", "数据质量 · —", 20, -430, 970, { 1, 0.75, 0.3 })
	f.note = Label(f, "note", "SKU / 库龄/周转只读；实现利润=净回款-已匹配FIFO成本；未知成本不按0；押金/上架费未计；TSM 手续费与 AH 为推导值。", 20, -452, 970)
	f.status = Label(f, "status", "近7自然日与滚动7日分开；周转至少需要跨3个自然日样本；未知字段显示 —。", 20, -474, 970)

	local panel = CreateFrame("Frame", nil, f)
	panel:SetAllPoints(f)
	panel.dashboard = true
	panel:Hide()
	f.productionPanel = panel
	f.productionSummary = Label(panel, "productionSummary", "—", 20, -56, 970, { 0.92, 0.88, 0.72 })
	f.productionDaily = DashboardUI.DailyCostBars(panel, 16, -84, 470, 160)
	f.productionMix = DashboardUI.CostMixBars(panel, 502, -84, 492, 160)
	f.productionNote = Label(panel, "productionNote", "只读归档 · 制作完成自动入账；成本按消耗批次FIFO；未完整不计单件趋势/不按0；在库仅剩余批次；仅当前角色；0.15.0前无记录。", 20, -452, 970)
	f.productionStatus = Label(panel, "productionStatus", "—", 20, -474, 970)
	return f
end

local function MakePickTabs(w)
	w.pickTabs = {}
	-- 顶栏空隙：阶段按钮止于 x=604，AH 选择器始于 x=826；两个子签各 82 宽、20 高，不占用子页内容带。
	for _, spec in ipairs({ { "craft", "制造配方", 616 }, { "vendor", "商人套利", 704 } }) do
		local mode, text, x = spec[1], spec[2], spec[3]
		local b = Button(w, text, x, -4, 82, function() ns.SetMode(mode) end)
		b:SetSize(82, 20)
		w.pickTabs[mode] = b
	end
end

local function MakeReviewTabs(w)
	w.reviewTabs = {}
	for _, spec in ipairs(REVIEW_TABS) do
		local key, text, x = spec[1], spec[2], spec[3]
		local b = Button(w, text, x, -4, 82, function() ns.SetReviewTab(key) end)
		b:SetSize(82, 20)
		w.reviewTabs[key] = b
	end
end

function ns.MakeWorkflowUI(w)
	if not w or w._workflowVer == UI_VER then return end
	if w.todayFrame and w.todayFrame.Hide then w.todayFrame:Hide() end
	if w.produceFrame and w.produceFrame.Hide then w.produceFrame:Hide() end
	if w.reviewFrame and w.reviewFrame.Hide then w.reviewFrame:Hide() end
	-- 热加载重建时隐藏旧版状态条与子签，避免新版窗口留下重复控件。
	if w.workflowStatus and w.workflowStatus.Hide then w.workflowStatus:Hide() end
	for _, key in ipairs({ "pickTabs", "reviewTabs" }) do
		if type(w[key]) == "table" then
			for _, button in pairs(w[key]) do
				if button and button.Hide then button:Hide() end
			end
		end
	end
	w._workflowVer = UI_VER
	MakeToday()
	MakeProduce()
	MakeReview()
	MakePickTabs(w)
	MakeReviewTabs(w)
end

local function ReviewTabValue()
	return ns.reviewTab == "production" and "production" or "business"
end

function ns.SetReviewTab(tab)
	local normalized = tab == "production" and "production" or "business"
	if ns.reviewTab == normalized then return end
	ns.reviewTab = normalized
	if ns.HideRowCard then ns.HideRowCard() end
	if ns.window and ns.window.IsShown and ns.window:IsShown() and ns.mode == "review" then ns.Render() end
end

local function ToggleReviewPanel(f, production)
	if production then
		f.conclusion:Hide()
		for _, kpi in ipairs(f.kpis) do kpi:Hide() end
		f.daily:Hide()
		f.composition:Hide()
		f.coverage:Hide()
		for _, label in ipairs(f.summaries) do label:Hide() end
		f.ranking:Hide()
		f.age:Hide()
		f.quality:Hide()
		f.note:Hide()
		f.status:Hide()
		f.productionPanel:Show()
	else
		f.conclusion:Show()
		for _, kpi in ipairs(f.kpis) do kpi:Show() end
		f.daily:Show()
		f.composition:Show()
		f.coverage:Show()
		for _, label in ipairs(f.summaries) do label:Show() end
		f.ranking:Show()
		f.age:Show()
		f.quality:Show()
		f.note:Show()
		f.status:Show()
		f.productionPanel:Hide()
	end
end

function ns.ApplyWorkflowMode(w, mode)
	if not w or w._workflowVer ~= UI_VER then ns.MakeWorkflowUI(w) end
	for key in pairs(STAGE) do
		local frame = w[STAGE[key][1]]
		if mode == key then frame:Show() else frame:Hide() end
	end
	local picking = mode == "craft" or mode == "vendor"
	for key, button in pairs(w.pickTabs or {}) do
		if picking then button:Show() else button:Hide() end
		local fs = button:GetFontString()
		if fs then
			if key == mode then fs:SetTextColor(1, 0.82, 0) else fs:SetTextColor(1, 1, 1) end
		end
	end
	local reviewing = mode == "review"
	local active = ReviewTabValue()
	for key, button in pairs(w.reviewTabs or {}) do
		if reviewing then button:Show() else button:Hide() end
		local fs = button:GetFontString()
		if fs then
			if key == active then fs:SetTextColor(1, 0.82, 0) else fs:SetTextColor(1, 1, 1) end
		end
	end
end

local function GetReports(reports)
	local business = reports and reports.business
	if not business then
		-- 经营页沿用原页面 getter；流程页和其他阶段保持与 WB:Expose 相同的只读 peek 路径。
		business = ns.mode == "business" and ns.GetBusinessReport and ns.GetBusinessReport()
			or ns.GetBusinessReadOnlyReport and ns.GetBusinessReadOnlyReport()
			or (ns.GetBusinessReport and ns.GetBusinessReport()) or {}
		business = type(business) == "table" and business or {}
		if reports then reports.business = business end
	end
	local inventory = reports and reports.inventory
	if not inventory then
		-- 今日/复盘经营/库存首屏只需要成本/实盘/批次字段；产业链留到单行悬停按需补齐。
		inventory = ns.GetInventoryReadOnlyReport and ns.GetInventoryReadOnlyReport({ skipChain = true })
			or (ns.GetInventoryReport and ns.GetInventoryReport()) or { items = {} }
		inventory = type(inventory) == "table" and inventory or { items = {} }
		if reports then reports.inventory = inventory end
	end
	return business, inventory
end

local Dashboard = ns.Dashboard or {}
ns.Dashboard = Dashboard
Dashboard.TARGET_COPPER = TARGET_COPPER

local function InventorySummary(report)
	local out = { knownCost = 0, incomplete = false, stockTodos = 0, conservativeValue = 0,
		valueIncomplete = false, total = 0, completeItems = 0, unknownCostQuantity = 0, ledgerQuantity = 0,
		costCoveragePct = nil }
	for _, row in ipairs(type(report.items) == "table" and report.items or {}) do
		out.total = out.total + 1
		if row.holdingCost ~= nil then out.knownCost = out.knownCost + row.holdingCost
		elseif row.knownCost ~= nil then
			out.knownCost = out.knownCost + row.knownCost
			out.incomplete = true
		else out.incomplete = true end
		if row.costComplete == true and row.holdingCost ~= nil then out.completeItems = out.completeItems + 1 end
		local ledger = tonumber(row.ledger) or 0
		local unknown = tonumber(row.unknownCostQuantity) or 0
		out.ledgerQuantity, out.unknownCostQuantity = out.ledgerQuantity + ledger, out.unknownCostQuantity + unknown
		if row.conservativeValue ~= nil then out.conservativeValue = out.conservativeValue + row.conservativeValue
		else out.valueIncomplete = true end
		if row.physical == nil or row.difference == nil or row.difference ~= 0 then out.stockTodos = out.stockTodos + 1 end
	end
	if out.ledgerQuantity > 0 then
		out.costCoveragePct = math.max(0, out.ledgerQuantity - out.unknownCostQuantity) / out.ledgerQuantity * 100
	end
	return out
end
Dashboard.InventoryHealth = InventorySummary

function Dashboard.ProductionSummary(report)
	local out = { batches = 0, remaining = 0, expected = 0, expectedPriced = false, expectedComplete = true, knownCost = 0, unknownCount = 0 }
	for _, item in ipairs(type(report.items) == "table" and report.items or {}) do
		for _, lot in ipairs(type(item.lots) == "table" and item.lots or {}) do
			local remaining = tonumber(lot.remaining) or 0
			if lot.source == "crafted" and remaining > 0 then
				out.batches, out.remaining = out.batches + 1, out.remaining + remaining
				if item.conservativeNet ~= nil then
					out.expectedPriced = true
					out.expected = out.expected + remaining * item.conservativeNet
				else out.expectedComplete = false end
				if lot.remainingCost ~= nil then out.knownCost = out.knownCost + lot.remainingCost
				else out.unknownCount = out.unknownCount + 1 end
			end
		end
	end
	return out
end

function Dashboard.CraftSummary(evaluations)
	local out = { profitBest = nil, dailyBest = nil, maxDaily = 0 }
	for _, row in ipairs(type(evaluations) == "table" and evaluations or {}) do
		if not row.bad and (not out.profitBest or (tonumber(row.profit) or -math.huge) > (tonumber(out.profitBest.profit) or -math.huge)) then
			out.profitBest = row
		end
		if not row.bad and row.consDaily and (not out.dailyBest or row.consDaily > (tonumber(out.dailyBest.consDaily) or -math.huge)) then out.dailyBest = row end
		out.maxDaily = math.max(out.maxDaily, tonumber(row.consDaily) or 0)
	end
	return out
end

local function QualityCount(business, inventory)
	local count = 0
	for _, period in ipairs({ "today", "week", "all" }) do
		local summary = business[period]
		if summary and summary.count > 0 and summary.costComplete ~= true then count = count + 1; break end
	end
	for _, row in ipairs(type(inventory.items) == "table" and inventory.items or {}) do
		if row.costComplete == false then count = count + 1; break end
	end
	if (business.all and business.all.count or 0) == 0 then count = count + 1 end
	for _, lot in ipairs(type(business.inventory) == "table" and business.inventory or {}) do
		if lot.dailySold == nil or lot.turnoverDays == nil then count = count + 1; break end
	end
	return count
end

-- 0.24.0：全局双行状态条已移除；保留旧入口为兼容空操作，仅隐藏旧版控件，不再构建报告。
function ns.RenderWorkflowStatus(w)
	if not w then return end
	if w._workflowVer ~= UI_VER then ns.MakeWorkflowUI(w) end
	if w.workflowStatus and w.workflowStatus.Hide then w.workflowStatus:Hide() end
end

local function SetSummary(text, tip)
	if ns.SetPageSummary then ns.SetPageSummary(text, tip) end
end

local function RenderToday(f, business, inventory)
	local stock = InventorySummary(inventory)
	local quality = QualityCount(business, inventory)
	local today = business.today or {}
	local calendar = ns.Business.CalendarReport(business.sales, business.generatedAt or time(), 7)
	local conclusion = ns.Business.TodayConclusion(today, TARGET_COPPER)
	local progress = conclusion.progress
	f.conclusion:Render(conclusion)
	f.kpis[1]:Render({ title = "今日净回款 · 目标1000金", value = Money(today.net),
		sub = progress.pct and ("进度 %.1f%% · %s"):format(progress.pct, progress.met and (progress.exceeded and "已超额" or "已达标") or ("差额 " .. Money(progress.gap))) or "目标不可用",
		tone = conclusion.tone, ratio = progress.ratio })
	local coverage = (tonumber(today.quantity) or 0) > 0 and
		math.max(0, today.quantity - (tonumber(today.unknownQuantity) or 0)) / today.quantity * 100 or nil
	f.kpis[2]:Render({ title = "今日已知利润 · 成本覆盖", value = Money(today.knownProfit),
		sub = coverage and ("覆盖 %.1f%% · %s"):format(coverage, today.costComplete == false and "成本未完整" or "成本完整") or "覆盖 — · 暂无成交",
		tone = today.costComplete == false and "warning" or "profit", ratio = coverage and coverage / 100 or nil })
	local estimate = stock.valueIncomplete and stock.conservativeValue <= 0 and "—" or Money(stock.conservativeValue)
	local valueNote = stock.valueIncomplete and (" · 缺价" .. (stock.conservativeValue > 0 and "部分" or "全部")) or ""
	f.kpis[3]:Render({ title = "库存占用 · 估值与风险", value = "已知" .. Money(stock.knownCost),
		sub = ("估值 %s%s · 风险 %d"):format(estimate, valueNote, stock.stockTodos + (stock.incomplete and 1 or 0)),
		tone = stock.stockTodos > 0 and "serious" or "net",
		ratio = stock.costCoveragePct and stock.costCoveragePct / 100 or nil })
	local todoCount = stock.stockTodos + quality
	f.kpis[4]:Render({ title = "今日待办 · 最优先动作", value = tostring(todoCount),
		sub = stock.stockTodos > 0 and "先去备料核对实盘" or quality > 0 and "先去复盘数据质量" or "无待办 · 可去选品",
		tone = todoCount > 0 and "warning" or "good" })
	f.daily:Render(calendar, { target = TARGET_COPPER })
	local texts = {
		("待备料 %d 项 · 实盘未知或账实不一致的关注原料；没有生产计划缺口，不生成采购建议。"):format(stock.stockTodos),
		"待生产 — · 暂无生产计划/MRP 数据，不编造生产单；可去选品查看配方。",
		"待记销售 — · 暂无可推导的待记销售队列；自动同步已接入，手工入口兜底。",
		("待复盘 %d 项 · 未知成本、无数据或周转样本不足；进入只读复盘检查。"):format(quality),
	}
	for index, text in ipairs(texts) do Fit(f.todos[index], text, 850) end
	Fit(f.todoEmpty, todoCount == 0 and "无待办 · 可去选品查看现有评估，或等待自动同步。"
		or (stock.stockTodos > 0 and "优先：去备料核对实盘/账实差异；不会自动生成采购数。"
			or "优先：去复盘检查未知成本、无销售数据或周转样本。"), 970)
end

local PRODUCTION_CHIP_KEYS = { "all", "recent", "incomplete", "instock" }
local PRODUCTION_NOTE = "只读归档 · 制作完成自动入账；成本按消耗批次FIFO；未完整不计单件趋势/不按0；在库仅剩余批次；仅当前角色；0.15.0前无记录。"

local function ProductionCell(fs, text, width, color, compact)
	text = tostring(text or "")
	fs:SetText(text)
	if compact and (fs.GetStringWidth and fs:GetStringWidth(fs) or 0) > width then
		fs:SetText(tostring(compact))
	end
	if (fs.GetStringWidth and fs:GetStringWidth(fs) or 0) > width then Fit(fs, fs:GetText(fs), width) end
	local tone = color or CHART.text
	fs:SetTextColor(tone[1], tone[2], tone[3])
	fs:Show()
end

local function ProductionNameCell(fs, text, width, color)
	Fit(fs, text, width)
	local tone = color or CHART.text
	fs:SetTextColor(tone[1], tone[2], tone[3])
	fs:Show()
end

local function CompactCount(n)
	n = tonumber(n) or 0
	local sign = n < 0 and "-" or ""
	local av = math.abs(n)
	if av >= 1e12 then return ("%s%.0f万亿"):format(sign, av / 1e12) end
	if av >= 1e8 then return ("%s%.0f亿"):format(sign, av / 1e8) end
	if av >= 1e4 then return ("%s%.0f万"):format(sign, av / 1e4) end
	return tostring(n)
end

local function ProductionUnitText(run)
	if not run.costComplete then return "—", "—", CHART.warning end
	local full = Money(run.unitCost)
	local compact = ShortMoney(run.unitCost)
	if run.changePct ~= nil then
		local arrow = run.changeDirection == "down" and "↓" or run.changeDirection == "up" and "↑" or "→"
		local suffix = (" %s%.1f%%"):format(arrow, math.abs(run.changePct))
		full, compact = full .. suffix, compact .. suffix
	end
	local tone = run.changeDirection == "down" and CHART.good
		or run.changeDirection == "up" and CHART.serious or CHART.text
	return full, compact, tone
end

local function ProductionStatusText(run)
	local text = run.costComplete and "完整" or "未完整"
	if run.isCrit then text = text .. " · 暴击" end
	if run.bonus then text = text .. " · 额外" end
	return text
end

local function SummaryMoney(value)
	if math.abs(tonumber(value) or 0) >= 1e12 then return ShortMoney(value) end
	return Money(value)
end

local function ProductionSummaryLine(metric)
	local incomplete = (metric.recent.incomplete or 0) > 0 or (metric.instock.unknownCount or 0) > 0
	return ("近7日已知制作成本 %s · 在库制作成本 %s%s"):format(
		SummaryMoney(metric.recent.knownCost), SummaryMoney(metric.instock.knownCost),
		incomplete and " · 成本不完整" or "")
end

local function RenderProduce(f)
	local report = ns.GetProductionReadOnlyReport and ns.GetProductionReadOnlyReport() or ns.Business.ProductionReport({}, time())
	local state = type(ns.productionView) == "table" and ns.productionView or { filter = "all", sort = "time", desc = true, page = 1 }
	local view = ns.Business.ProductionView(report, { filter = state.filter, sort = state.sort, desc = state.desc,
		page = state.page, perPage = PRODUCTION_ROWS })
	state.filter, state.sort, state.desc, state.page = view.filter, view.sort, view.desc, view.page
	ns.productionView = state
	if ns.HideRowCard then ns.HideRowCard() end

	local metric = ns.Business.ProductionMetric(report)
	SetSummary(ProductionSummaryLine(metric), {
		title = "生产摘要",
		lines = {
			("近7日 %d 次 · 完整 %d / 未完整 %d · 已知成本 %s"):format(
				metric.recent.count, metric.recent.complete, metric.recent.incomplete, Money(metric.recent.knownCost)),
			("在库剩余 %d 批 / %d 件 · 已知成本 %s%s"):format(
				metric.instock.count, metric.instock.quantity, Money(metric.instock.knownCost),
				(metric.instock.unknownCount or 0) > 0 and (" · 未完整 %d 批"):format(metric.instock.unknownCount) or ""),
			"只读归档 · 成本按消耗批次FIFO；生产图表与原料 Top5 已移至「复盘 · 生产」。",
		},
	})

	for _, key in ipairs(PRODUCTION_CHIP_KEYS) do
		local chip = f.chips[key]
		local text = ("%s %d%s"):format(chip.title, view.counts[key] or 0, view.filter == key and " ●" or "")
		Fit(chip:GetFontString(), text, chip.fitWidth)
	end
	SetProductionEnabled(f.prev, view.page > 1)
	SetProductionEnabled(f.next, view.page < view.pageCount)
	Fit(f.pageText, ("%d/%d"):format(view.page, view.pageCount), 70)
	for _, key in ipairs(PRODUCTION_COLUMNS) do
		local header, spec = f.headers[key], PRODUCTION_COL[key]
		local suffix = spec.sortable and view.sort == key and (view.desc and " ↓" or " ↑") or ""
		Fit(header.fs, spec.title .. suffix, spec.w)
	end
	for index = 1, PRODUCTION_ROWS do
		local row, run = f.rows[index], view.rows[index]
		if run then
			row.productionRun = run.run
			ProductionCell(row.fs.time, Stamp(run.time), PRODUCTION_COL.time.w)
			ProductionNameCell(row.fs.name, run.name, PRODUCTION_COL.name.w, run.quality == 2 and CHART.good or nil)
			ProductionCell(row.fs.quantity, "×" .. tostring(run.quantity), PRODUCTION_COL.quantity.w, nil,
				CompactCount(run.quantity))
			local unitText, unitCompact, unitTone = ProductionUnitText(run)
			ProductionCell(row.fs.unitCost, unitText, PRODUCTION_COL.unitCost.w, unitTone, unitCompact)
			local totalText = run.costComplete and Money(run.knownCost)
				or ("已知 " .. Money(run.knownCost) .. " · 未完整")
			local totalCompact = run.costComplete and ShortMoney(run.knownCost)
				or ("已知 " .. ShortMoney(run.knownCost) .. " · 未完整")
			ProductionCell(row.fs.totalCost, totalText, PRODUCTION_COL.totalCost.w,
				run.costComplete and nil or CHART.warning, totalCompact)
			ProductionCell(row.fs.status, ProductionStatusText(run), PRODUCTION_COL.status.w,
				run.costComplete and CHART.good or CHART.warning)
			ProductionCell(row.fs.remaining, ("%s/%s"):format(run.remaining, run.quantity), PRODUCTION_COL.remaining.w, nil,
				("%s/%s"):format(CompactCount(run.remaining), CompactCount(run.quantity)))
			row.bg:Hide(); row:Show()
		else
			row.productionRun = nil
			for _, key in ipairs(PRODUCTION_COLUMNS) do row.fs[key]:Hide() end
			row.bg:Hide(); row:Hide()
		end
	end
	if view.total == 0 then
		Fit(f.empty, view.emptyText or "暂无制作记录", 940); f.empty:Show()
	else f.empty:Hide() end
	Fit(f.note, PRODUCTION_NOTE, 970)
	Fit(f.status, ("显示 %d / %d 次 · 近7日 %d 次 · 未完整 %d 次 · 第 %d/%d 页")
		:format(#view.rows, view.allTotal, metric.recent.count, metric.total.incomplete, view.page, view.pageCount), 970)
end

local function RenderReview(f, business, inventory)
	ToggleReviewPanel(f, false)
	local calendar = ns.Business.CalendarReport(business.sales, business.generatedAt or time(), 7)
	local composition = ns.Business.ProfitComposition(business.sales)
	local ranking = ns.Business.SKUProfitRanking(business.skus, 6)
	local ages = ns.Business.AgeDistribution(business.inventory, business.staleDays)
	local all, week, previous = business.all or {}, calendar.week, calendar.previousWeek
	if (tonumber(all.count) or 0) == 0 then
		f.conclusion:Render({ title = "复盘样本不足 · 暂无已记成交", detail = "等待自动同步或首单入账；图表保持空态，不生成经营预测。", tone = "warning" })
	elseif all.costComplete == false then
		f.conclusion:Render({ title = ("近7自然日净回款 %s · 累计已知利润 %s · 成本未完整"):format(Money(week.net), Money(all.knownProfit)),
			detail = "优先核对未知成本；排行排除未知成本 SKU，累计完整利润不可计算。", tone = "warning" })
	elseif ages.staleCost > 0 then
		f.conclusion:Render({ title = ("近7自然日净回款 %s · 累计净回款 %s · 长库龄风险"):format(Money(week.net), Money(all.net)),
			detail = ("≥%d天已知占用 %s，占已知批次成本 %.1f%%；结合最老批次周转复盘。"):format(ages.staleDays, Money(ages.staleCost), ages.stalePct or 0), tone = "serious" })
	elseif ranking.rows[1] then
		f.conclusion:Render({ title = ("近7自然日净回款 %s · 关键驱动 %s"):format(Money(week.net), ranking.rows[1].name or "—"),
			detail = ("累计净回款 %s · 该 SKU 已知利润 %s；其余驱动见下方排行。"):format(Money(all.net), Money(ranking.rows[1].value)), tone = "good" })
	else
		f.conclusion:Render({ title = ("近7自然日净回款 %s · 暂无成本完整 SKU"):format(Money(week.net)),
			detail = "保留净回款与费用证据；未知成本不计入利润排行。", tone = "warning" })
	end
	local compare = "前7日无记录"
	if (tonumber(previous.count) or 0) > 0 then
		compare = (tonumber(previous.net) or 0) ~= 0 and ("环比 %+.1f%%"):format((week.net - previous.net) / math.abs(previous.net) * 100)
			or "前7日有记录 · 净回款基数0"
	end
	f.kpis[1]:Render({ title = "近7自然日净回款 · 日均", value = Money(week.net),
		sub = ("%s · 日均 %s"):format(compare, Money(week.net / 7)), tone = "net" })
	local coverage = composition.coverage
	f.kpis[2]:Render({ title = "累计已知利润 · 成本完整度", value = Money(all.knownProfit),
		sub = coverage.pct and ("覆盖 %.1f%% · %s"):format(coverage.pct, all.costComplete == false and "成本未完整" or "成本完整") or "覆盖 — · 暂无成交",
		tone = all.costComplete == false and "warning" or "profit", ratio = coverage.pct and coverage.pct / 100 or nil })
	f.kpis[3]:Render({ title = ("库龄 ≥%d天 · 已知占用"):format(ages.staleDays), value = Money(ages.staleCost),
		sub = ages.stalePct and ("占已知批次成本 %.1f%%"):format(ages.stalePct) or "已知成本分母 —",
		tone = ages.staleCost > 0 and "serious" or "good", ratio = ages.stalePct and ages.stalePct / 100 or nil })
	local oldest = type(business.inventory) == "table" and business.inventory[1] or nil
	f.kpis[4]:Render({ title = "周转天数 · 最老剩余批次", value = oldest and oldest.turnoverDays and ("%.1f天"):format(oldest.turnoverDays) or "—",
		sub = oldest and oldest.turnoverDays and "样本跨≥3自然日 · 沿用原口径" or "样本不足 · 至少跨3自然日", tone = oldest and oldest.turnoverDays and "net" or "warning" })
	f.daily:Render(calendar)
	f.composition:Render(composition)
	f.coverage:Render({ ratio = coverage.pct and coverage.pct / 100 or 0,
		text = ("成本数量覆盖 · 已知 %d件 / 未知 %d件 · %s"):format(coverage.knownQuantity, coverage.unknownQuantity, Percent(coverage.pct)),
		tone = coverage.unknownQuantity > 0 and "warning" or "profit" })
	f.ranking:Render(ranking)
	f.age:Render(ages)
	Fit(f.summaries[1], "今日/7日见上方 · 累计 · " .. SummaryText(all), 492)
	local quality = {}
	if (all.count or 0) == 0 then quality[#quality + 1] = "暂无销售数据" end
	local unknown = false
	for _, period in ipairs({ "today", "week", "all" }) do
		local summary = business[period]
		if summary and summary.count > 0 and summary.costComplete ~= true then unknown = true end
	end
	for _, row in ipairs(type(inventory.items) == "table" and inventory.items or {}) do
		if row.costComplete == false then unknown = true end
	end
	if unknown then quality[#quality + 1] = "存在未知成本，完整利润不可计算" end
	local insufficient = false
	for _, lot in ipairs(type(business.inventory) == "table" and business.inventory or {}) do
		if lot.dailySold == nil or lot.turnoverDays == nil then insufficient = true end
	end
	if insufficient then quality[#quality + 1] = "周转样本不足" end
	if ranking.unknownCount > 0 then quality[#quality + 1] = ("排行排除未知成本SKU %d个"):format(ranking.unknownCount) end
	Fit(f.quality, "数据质量 · " .. (#quality > 0 and table.concat(quality, "；") or "未发现当前报告可识别的数据质量问题"), 970)
end

local function RenderReviewProduction(f)
	ToggleReviewPanel(f, true)
	local report = ns.GetProductionReadOnlyReport and ns.GetProductionReadOnlyReport() or ns.Business.ProductionReport({}, time())
	local metric = ns.Business.ProductionMetric(report)
	Fit(f.productionSummary, ProductionSummaryLine(metric), 970)
	f.productionDaily:Render(ns.Business.ProductionDaily(report, report.generatedAt))
	f.productionMix:Render(ns.Business.ProductionMix(report, report.generatedAt))
	Fit(f.productionNote, PRODUCTION_NOTE, 970)
	Fit(f.productionStatus, ("只读生产报告 · 近7日 %d 次 · 未完整 %d 次 · 在库 %d 批 · 图表与原料 Top5 沿用 0.22.0 归档口径")
		:format(metric.recent.count, metric.total.incomplete, metric.instock.count), 970)
end

function ns.RenderWorkflow(w, reports)
	if not w or w._workflowVer ~= UI_VER then ns.MakeWorkflowUI(w) end
	local key = ns.mode
	local config = STAGE[key]
	if not config then return end
	local frame = w[config[1]]
	if key == "today" then
		Fit(w.sub, config[2], 270)
		SetSummary(nil)
		local business, inventory = GetReports(reports)
		RenderToday(frame, business, inventory)
	elseif key == "produce" then
		Fit(w.sub, config[2], 270)
		RenderProduce(frame)
	elseif key == "review" then
		local active = ReviewTabValue()
		for tab, button in pairs(w.reviewTabs or {}) do
			local fs = button:GetFontString()
			if fs then
				if tab == active then fs:SetTextColor(1, 0.82, 0) else fs:SetTextColor(1, 1, 1) end
			end
		end
		SetSummary(nil)
		if active == "production" then
			Fit(w.sub, "复盘 · 生产", 270)
			RenderReviewProduction(frame)
		else
			Fit(w.sub, "复盘 · 经营", 270)
			local business, inventory = GetReports(reports)
			RenderReview(frame, business, inventory)
		end
	end
end

if ns.window then
	ns.MakeWorkflowUI(ns.window)
	ns.SetMode(ns.mode)
end
