--!nonstrict
-- The results panel. Only draws and reports clicks. Scanning happens in Main.

local Interface = {}

local GUIDE = Enum.StudioStyleGuideColor
local BOLD = Font.new("rbxasset://fonts/families/BuilderSans.json", Enum.FontWeight.Bold)
local MEDIUM = Font.new("rbxasset://fonts/families/BuilderSans.json", Enum.FontWeight.Medium)
local REGULAR = Font.new("rbxasset://fonts/families/BuilderSans.json")
local MONO = Font.new("rbxasset://fonts/families/RobotoMono.json")
local SEVERITIES = { "error", "warning", "info" }
local LABELS = { error = "Error", warning = "Warning", info = "Suggestion" }
local PLURALS = { error = "Errors", warning = "Warnings", info = "Suggestions" }
local MARKS = { error = "x", warning = "!", info = "i" }
local PAGE = 60

local function make(class: string, properties: { [string]: any }, children: { Instance }?): any
	local instance = Instance.new(class)
	for name, value in properties do
		if name ~= "Parent" then
			instance[name] = value
		end
	end
	for _, child in children or {} do
		child.Parent = instance
	end
	instance.Parent = properties.Parent
	return instance
end

local function corner(radius: number): Instance
	return make("UICorner", { CornerRadius = UDim.new(0, radius) })
end
local function padding(x: number, y: number): Instance
	return make("UIPadding", {
		PaddingLeft = UDim.new(0, x),
		PaddingRight = UDim.new(0, x),
		PaddingTop = UDim.new(0, y),
		PaddingBottom = UDim.new(0, y),
	})
end
local function stack(gap: number, direction: Enum.FillDirection?): Instance
	return make("UIListLayout", {
		Padding = UDim.new(0, gap),
		FillDirection = direction or Enum.FillDirection.Vertical,
		SortOrder = Enum.SortOrder.LayoutOrder,
	})
end

local function palette()
	local theme = settings().Studio.Theme
	local function color(item: Enum.StudioStyleGuideColor): Color3
		return theme:GetColor(item)
	end
	local background = color(GUIDE.MainBackground)
	local dark = background.R + background.G + background.B < 1.5
	return {
		background = background,
		card = if dark then background:Lerp(Color3.new(1, 1, 1), 0.05) else background:Lerp(Color3.new(1, 1, 1), 0.7),
		raised = if dark then background:Lerp(Color3.new(1, 1, 1), 0.1) else background:Lerp(Color3.new(0, 0, 0), 0.05),
		border = if dark then background:Lerp(Color3.new(1, 1, 1), 0.14) else background:Lerp(Color3.new(0, 0, 0), 0.16),
		text = color(GUIDE.MainText),
		subtle = if dark then Color3.fromRGB(177, 190, 207) else Color3.fromRGB(70, 84, 102),
		accent = if dark then Color3.fromRGB(102, 239, 209) else Color3.fromRGB(0, 102, 87),
		onAccent = if dark then Color3.fromRGB(7, 28, 24) else Color3.new(1, 1, 1),
		error = if dark then Color3.fromRGB(255, 138, 138) else Color3.fromRGB(184, 37, 50),
		warning = if dark then Color3.fromRGB(255, 196, 102) else Color3.fromRGB(140, 77, 0),
		info = if dark then Color3.fromRGB(130, 180, 255) else Color3.fromRGB(28, 88, 190),
	}
end

export type Actions = {
	scan: () -> (),
	open: (finding: any) -> (),
	inline: (enabled: boolean) -> (),
	ignore: (group: any) -> (),
	turnOff: (rule: string) -> (),
	showHidden: () -> (),
}

function Interface.mount(widget: DockWidgetPluginGui, rules: { [string]: any }, inlineEnabled: boolean, actions: Actions)
	local self = {}
	local colors = palette()
	local state = {
		report = nil :: any,
		groups = {} :: { any },
		shown = { error = true, warning = true, info = false },
		query = "",
		expanded = {} :: { [string]: boolean },
		page = 1,
		inline = inlineEnabled,
		scanning = false,
		status = "",
	}
	local root: Frame
	local status: TextLabel, progress: Frame, scanLabel: TextButton, list: ScrollingFrame, search: TextBox
	local chips: { [string]: any } = {}
	local filters: Frame
	local drawList: () -> ()

	local function label(properties: { [string]: any }): TextLabel
		local result = make("TextLabel", {
			BackgroundTransparency = 1,
			FontFace = REGULAR,
			TextSize = 16,
			TextColor3 = colors.text,
			TextXAlignment = Enum.TextXAlignment.Left,
			TextYAlignment = Enum.TextYAlignment.Top,
			TextWrapped = true,
			AutomaticSize = Enum.AutomaticSize.Y,
			Size = UDim2.new(1, 0, 0, 0),
		})
		for name, value in properties do
			result[name] = value
		end
		return result
	end

	local function button(properties: { [string]: any }, primary: boolean, click: () -> ()): TextButton
		local result = make("TextButton", {
			AutoButtonColor = true,
			BackgroundColor3 = if primary then colors.accent else colors.raised,
			TextColor3 = if primary then colors.onAccent else colors.text,
			FontFace = MEDIUM,
			TextSize = 16,
			AutomaticSize = Enum.AutomaticSize.X,
			Size = UDim2.fromOffset(0, 30),
		}, { corner(6), padding(12, 0) })
		for name, value in properties do
			result[name] = value
		end
		result.Activated:Connect(click)
		return result
	end

	local function matches(group): boolean
		local rule = rules[group.rule]
		if group.failure then
			return state.query == "" or string.find(string.lower(group.path), state.query, 1, true) ~= nil
		end
		if state.query == "" then
			return state.shown[rule.severity]
		end
		local haystack = string.lower(`{group.rule} {rule.name} {rule.category} {group.path}`)
		return string.find(haystack, state.query, 1, true) ~= nil
	end

	local function section(title: string, text: string, order: number, parent: Instance)
		label({ Text = title, FontFace = BOLD, LayoutOrder = order, Parent = parent })
		label({ Text = text, TextColor3 = colors.subtle, LayoutOrder = order + 1, Parent = parent })
	end
	local function code(title: string, text: string, order: number, parent: Instance)
		label({ Text = title, FontFace = BOLD, LayoutOrder = order, Parent = parent })
		make("Frame", {
			BackgroundColor3 = colors.background,
			AutomaticSize = Enum.AutomaticSize.Y,
			Size = UDim2.new(1, 0, 0, 0),
			LayoutOrder = order + 1,
			Parent = parent,
		}, {
			corner(6),
			padding(10, 8),
			label({ Text = string.gsub(text, "\t", "    "), FontFace = MONO, TextSize = 14 }),
		})
	end

	local function details(group, parent: Instance)
		local rule = rules[group.rule]
		local places = make("Frame", {
			Name = "Places",
			BackgroundTransparency = 1,
			AutomaticSize = Enum.AutomaticSize.Y,
			Size = UDim2.new(1, 0, 0, 0),
			LayoutOrder = 10,
			Parent = parent,
		}, {
			make("UIListLayout", {
				FillDirection = Enum.FillDirection.Horizontal,
				Wraps = true,
				Padding = UDim.new(0, 6),
				SortOrder = Enum.SortOrder.LayoutOrder,
			}),
		})
		for index, finding in group.findings do
			if index > 24 then
				label({
					Text = `and {#group.findings - 24} more`,
					Size = UDim2.fromOffset(90, 30),
					TextYAlignment = Enum.TextYAlignment.Center,
					LayoutOrder = index,
					Parent = places,
				})
				break
			end
			button({
				Name = `Open{index}`,
				Text = if index == 1 then `Open line {finding.line}` else `Line {finding.line}`,
				LayoutOrder = index,
				Parent = places,
			}, index == 1, function()
				actions.open(finding)
			end)
		end
		local lines = {}
		for _, line in group.findings[1].code or {} do
			local mark = if line.number == group.findings[1].line then ">" else " "
			table.insert(lines, string.format("%s %d  %s", mark, line.number, line.text))
		end
		if #lines > 0 then
			code("Your code", table.concat(lines, "\n"), 12, parent)
		end
		section("Why it matters", rule.explanation, 20, parent)
		section("What to try", rule.fix, 30, parent)
		section("Check first", rule.limitation, 40, parent)
		code("Before", rule.before, 50, parent)
		code("Suggested approach", rule.after, 60, parent)
		local choices = make("Frame", {
			Name = "Choices",
			BackgroundTransparency = 1,
			AutomaticSize = Enum.AutomaticSize.Y,
			Size = UDim2.new(1, 0, 0, 0),
			LayoutOrder = 70,
			Parent = parent,
		}, {
			make("UIListLayout", {
				FillDirection = Enum.FillDirection.Horizontal,
				Wraps = true,
				Padding = UDim.new(0, 6),
				SortOrder = Enum.SortOrder.LayoutOrder,
			}),
		})
		button({ Name = "Ignore", Text = "Ignore this", LayoutOrder = 1, Parent = choices }, false, function()
			actions.ignore(group)
		end)
		button({ Name = "TurnOff", Text = "Turn off this check", LayoutOrder = 2, Parent = choices }, false, function()
			actions.turnOff(group.rule)
		end)
	end

	local function row(group, order: number): Instance
		local rule = rules[group.rule]
		local severity = if group.failure then "error" else rule.severity
		local open = state.expanded[group.id] == true
		local first = group.findings[1]
		local extra = {}
		if group.detail ~= "" then
			table.insert(extra, group.detail)
		end
		if #group.findings > 1 then
			table.insert(extra, `{#group.findings} places`)
		end
		local note = if #extra > 0 then "  ·  " .. table.concat(extra, "  ·  ") else ""
		local card = make("Frame", {
			Name = `Finding{order}`,
			BackgroundColor3 = colors.card,
			AutomaticSize = Enum.AutomaticSize.Y,
			Size = UDim2.new(1, 0, 0, 0),
			LayoutOrder = order,
		}, { corner(8), stack(0), make("UIStroke", { Color = colors.border }) })
		local header = make("TextButton", {
			Name = "Header",
			Text = "",
			BackgroundTransparency = 1,
			AutomaticSize = Enum.AutomaticSize.Y,
			Size = UDim2.new(1, 0, 0, 0),
			LayoutOrder = 1,
			Parent = card,
		}, { padding(12, 10) })
		make("TextLabel", {
			Text = MARKS[severity],
			FontFace = BOLD,
			TextSize = 15,
			TextColor3 = colors.card,
			BackgroundColor3 = colors[severity],
			Size = UDim2.fromOffset(20, 20),
			Position = UDim2.fromOffset(0, 1),
			Parent = header,
		}, { corner(10) })
		make("Frame", {
			BackgroundTransparency = 1,
			AutomaticSize = Enum.AutomaticSize.Y,
			Position = UDim2.fromOffset(32, 0),
			Size = UDim2.new(1, -76, 0, 0),
			Parent = header,
		}, {
			stack(3),
			label({ Text = if group.failure then "Script could not be reviewed" else rule.name, FontFace = BOLD, TextSize = 17, LayoutOrder = 1 }),
			label({ Text = `{group.path}:{first.line}`, FontFace = MONO, TextSize = 14, TextColor3 = colors.subtle, LayoutOrder = 2 }),
			label({
				Text = if group.failure then group.failure else `{LABELS[severity]}  ·  {group.rule}{note}`,
				TextSize = 15,
				TextColor3 = colors.subtle,
				LayoutOrder = 3,
			}),
		})
		label({
			Text = if open then "Less" else "More",
			FontFace = MEDIUM,
			TextSize = 14,
			TextColor3 = colors.subtle,
			TextXAlignment = Enum.TextXAlignment.Center,
			AnchorPoint = Vector2.new(1, 0),
			Position = UDim2.fromScale(1, 0),
			Size = UDim2.fromOffset(36, 20),
			Parent = header,
		})
		header.Activated:Connect(function()
			if group.failure then
				actions.open(first)
				return
			end
			state.expanded[group.id] = not open or nil
			drawList()
		end)
		if open and not group.failure then
			local body = make("Frame", {
				Name = "Details",
				BackgroundTransparency = 1,
				AutomaticSize = Enum.AutomaticSize.Y,
				Size = UDim2.new(1, 0, 0, 0),
				LayoutOrder = 2,
				Parent = card,
			}, {
				stack(6),
				make("UIPadding", {
					PaddingLeft = UDim.new(0, 44),
					PaddingRight = UDim.new(0, 14),
					PaddingBottom = UDim.new(0, 14),
				}),
			})
			details(group, body)
		end
		return card
	end

	local function message(title: string, text: string)
		make("Frame", {
			Name = "Message",
			BackgroundTransparency = 1,
			AutomaticSize = Enum.AutomaticSize.Y,
			Size = UDim2.new(1, 0, 0, 0),
			Parent = list,
		}, {
			stack(8),
			padding(14, 28),
			label({ Text = title, FontFace = BOLD, TextSize = 18, TextXAlignment = Enum.TextXAlignment.Center, LayoutOrder = 1 }),
			label({ Text = text, TextColor3 = colors.subtle, TextXAlignment = Enum.TextXAlignment.Center, LayoutOrder = 2 }),
		})
	end

	function drawList()
		local position = list.CanvasPosition
		for _, child in list:GetChildren() do
			if child:IsA("GuiObject") then
				child:Destroy()
			end
		end
		for _, severity in SEVERITIES do
			local chip = chips[severity]
			local active = state.shown[severity]
			chip.BackgroundColor3 = if active then colors.raised else colors.background
			chip.TextColor3 = if active then colors[severity] else colors.subtle
			chip.TextTransparency = if active then 0 else 0.35
			local total = if state.report then state.report.totals[severity] else 0
			chip.Text = `{MARKS[severity]}  {total} {if total == 1 then LABELS[severity] else PLURALS[severity]}`
		end
		-- Zero findings before a scan would look like good news.
		filters.Visible = state.report ~= nil
		search.Visible = state.report ~= nil
		if not state.report then
			message(
				"Check your game for hidden problems",
				"RoAudit reads every script in this place and points out listeners that pile up, remotes that trust the "
					.. "client, unprotected data store calls and more.\n\nIt works on this computer and never changes your scripts."
			)
			return
		end
		local visible = {}
		for _, group in state.groups do
			if matches(group) then
				table.insert(visible, group)
			end
		end
		local waiting = if state.query == "" and not state.shown.info then state.report.totals.info else 0
		local function offerSuggestions(order: number)
			if waiting > 0 then
				button({
					Name = "Suggestions",
					Text = `Show {waiting} smaller suggestion{if waiting == 1 then "" else "s"}`,
					LayoutOrder = order,
					Parent = list,
				}, false, function()
					state.shown.info = true
					drawList()
				end)
			end
			if (state.report.hidden or 0) > 0 then
				button({
					Name = "Hidden",
					Text = `Bring back {state.report.hidden} ignored`,
					LayoutOrder = order + 1,
					Parent = list,
				}, false, actions.showHidden)
			end
		end
		if #visible == 0 then
			if waiting > 0 and #state.groups > 0 and state.shown.error and state.shown.warning then
				message("No problems found", "There are some smaller suggestions. Keep testing: RoAudit does not find everything.")
			elseif #state.groups == 0 then
				message(
					"Nothing found",
					"The enabled checks found no known problem patterns. That does not prove that everything works, so keep testing."
				)
			else
				message("No matches", "Clear the search or turn a filter back on.")
			end
			offerSuggestions(10)
			return
		end
		local last = math.min(#visible, state.page * PAGE)
		for index = 1, last do
			row(visible[index], index).Parent = list
		end
		if last < #visible then
			button({ Name = "More", Text = `Show {math.min(PAGE, #visible - last)} more`, LayoutOrder = last + 1, Parent = list }, false, function()
				state.page += 1
				drawList()
			end)
		end
		offerSuggestions(#visible + 10)
		list.CanvasPosition = position
	end

	local function build()
		if root then
			root:Destroy()
		end
		root = make("Frame", {
			Name = "RoAudit",
			BackgroundColor3 = colors.background,
			BorderSizePixel = 0,
			Size = UDim2.fromScale(1, 1),
		}, { padding(12, 12) })
		local top = make("Frame", {
			Name = "Top",
			BackgroundTransparency = 1,
			AutomaticSize = Enum.AutomaticSize.Y,
			Size = UDim2.new(1, 0, 0, 0),
			Parent = root,
		}, { stack(10) })

		local bar = make("Frame", { BackgroundTransparency = 1, Size = UDim2.new(1, 0, 0, 34), LayoutOrder = 1, Parent = top })
		local logo = make("Frame", {
			BackgroundColor3 = colors.accent,
			Size = UDim2.fromOffset(26, 26),
			Position = UDim2.fromOffset(0, 4),
			Parent = bar,
		}, { corner(7) })
		-- A check mark drawn from two lines, so no uploaded image is needed.
		for _, stroke in { { 8.5, 14.5, 8, 45 }, { 14.5, 12, 14, -50 } } do
			make("Frame", {
				AnchorPoint = Vector2.new(0.5, 0.5),
				BackgroundColor3 = colors.onAccent,
				Position = UDim2.fromOffset(stroke[1] + 0.5, stroke[2]),
				Size = UDim2.fromOffset(stroke[3], 3),
				Rotation = stroke[4],
				Parent = logo,
			}, { corner(2) })
		end
		make("TextLabel", {
			Text = "RoAudit",
			FontFace = BOLD,
			TextSize = 20,
			TextColor3 = colors.text,
			TextXAlignment = Enum.TextXAlignment.Left,
			BackgroundTransparency = 1,
			Position = UDim2.fromOffset(36, 0),
			Size = UDim2.new(0, 90, 1, 0),
			Parent = bar,
		})
		scanLabel = button({
			Name = "Scan",
			Text = "",
			Size = UDim2.fromOffset(0, 34),
			AnchorPoint = Vector2.new(1, 0),
			Position = UDim2.fromScale(1, 0),
			Parent = bar,
		}, true, actions.scan)

		status = label({ Name = "Status", TextColor3 = colors.subtle, TextSize = 15, LayoutOrder = 2, Parent = top })
		local track = make("Frame", {
			Name = "Progress",
			BackgroundColor3 = colors.raised,
			BorderSizePixel = 0,
			Size = UDim2.new(1, 0, 0, 3),
			LayoutOrder = 3,
			Parent = top,
		})
		progress = make("Frame", { BackgroundColor3 = colors.accent, BorderSizePixel = 0, Size = UDim2.fromScale(0, 1), Parent = track })

		filters = make("Frame", {
			BackgroundTransparency = 1,
			AutomaticSize = Enum.AutomaticSize.Y,
			Size = UDim2.new(1, 0, 0, 0),
			LayoutOrder = 4,
			Parent = top,
		}, {
			make("UIListLayout", {
				FillDirection = Enum.FillDirection.Horizontal,
				Wraps = true,
				Padding = UDim.new(0, 6),
				SortOrder = Enum.SortOrder.LayoutOrder,
			}),
		})
		for index, severity in SEVERITIES do
			chips[severity] = button({ Name = "Filter_" .. severity, LayoutOrder = index, Parent = filters }, false, function()
				state.shown[severity] = not state.shown[severity]
				state.page = 1
				drawList()
			end)
		end
		search = make("TextBox", {
			Name = "Search",
			Text = state.query,
			PlaceholderText = "Search scripts or checks",
			PlaceholderColor3 = colors.subtle,
			ClearTextOnFocus = false,
			BackgroundColor3 = colors.card,
			TextColor3 = colors.text,
			FontFace = REGULAR,
			TextSize = 16,
			TextXAlignment = Enum.TextXAlignment.Left,
			Size = UDim2.new(1, 0, 0, 32),
			LayoutOrder = 5,
			Parent = top,
		}, { corner(6), padding(10, 0), make("UIStroke", { Color = colors.border, ApplyStrokeMode = Enum.ApplyStrokeMode.Border }) })
		search:GetPropertyChangedSignal("Text"):Connect(function()
			state.query = string.lower(string.match(search.Text, "^%s*(.-)%s*$") or "")
			state.page = 1
			drawList()
		end)

		local bottom = make("Frame", {
			AnchorPoint = Vector2.new(0, 1),
			BackgroundTransparency = 1,
			Position = UDim2.fromScale(0, 1),
			Size = UDim2.new(1, 0, 0, 26),
			Parent = root,
		})
		local mark = make("Frame", {
			AnchorPoint = Vector2.new(0.5, 0.5),
			BackgroundColor3 = colors.accent,
			Position = UDim2.fromScale(0.5, 0.5),
			Size = UDim2.fromOffset(10, 10),
			Visible = state.inline,
		}, { corner(3) })
		local toggle = make("TextButton", {
			Name = "Inline",
			Text = "",
			BackgroundTransparency = 1,
			Size = UDim2.fromScale(1, 1),
			Parent = bottom,
		}, {
			make("Frame", {
				AnchorPoint = Vector2.new(0, 0.5),
				BackgroundColor3 = colors.card,
				Position = UDim2.new(0, 1, 0.5, 0),
				Size = UDim2.fromOffset(18, 18),
			}, { corner(4), make("UIStroke", { Color = colors.subtle }), mark }),
			label({
				Text = "Also show findings in the script editor",
				TextSize = 16,
				TextColor3 = colors.subtle,
				TextYAlignment = Enum.TextYAlignment.Center,
				AutomaticSize = Enum.AutomaticSize.None,
				Position = UDim2.fromOffset(28, 0),
				Size = UDim2.new(1, -28, 1, 0),
			}),
		})
		toggle.Activated:Connect(function()
			state.inline = not state.inline
			mark.Visible = state.inline
			actions.inline(state.inline)
		end)

		list = make("ScrollingFrame", {
			Name = "Results",
			BackgroundTransparency = 1,
			BorderSizePixel = 0,
			ScrollBarThickness = 8,
			ScrollBarImageColor3 = colors.subtle,
			AutomaticCanvasSize = Enum.AutomaticSize.Y,
			CanvasSize = UDim2.new(),
			Parent = root,
		}, { stack(8), make("UIPadding", { PaddingRight = UDim.new(0, 12), PaddingLeft = UDim.new(0, 1), PaddingTop = UDim.new(0, 1) }) })
		local function resize()
			local height = top.AbsoluteSize.Y + 12
			list.Position = UDim2.fromOffset(0, height)
			list.Size = UDim2.new(1, 4, 1, -height - 34)
		end
		top:GetPropertyChangedSignal("AbsoluteSize"):Connect(resize)
		root.Parent = widget
		resize()
		self.setScanning(state.scanning)
		self.setStatus(state.status)
		drawList()
	end

	function self.setStatus(text: string)
		state.status = text
		status.Text = text
	end
	function self.setProgress(fraction: number)
		progress.Size = UDim2.fromScale(fraction, 1)
	end
	function self.setScanning(active: boolean)
		state.scanning = active
		scanLabel.Text = if active then "Stop" elseif state.report then "Scan again" else "Scan this place"
		if not active then
			progress.Size = UDim2.fromScale(0, 1)
		end
	end
	-- Groups are sorted by importance and hold every place of one rule in one script.
	function self.show(report, groups)
		-- Open the most important finding once, to show what a card contains.
		if not state.report and groups[1] and not groups[1].failure then
			state.expanded[groups[1].id] = true
		end
		state.report, state.groups, state.page = report, groups, 1
		list.CanvasPosition = Vector2.zero
		self.setScanning(false)
		drawList()
	end

	local themeConnection = settings().Studio.ThemeChanged:Connect(function()
		colors = palette()
		build()
	end)
	function self.destroy()
		themeConnection:Disconnect()
		root:Destroy()
	end
	build()
	return self
end

return Interface
