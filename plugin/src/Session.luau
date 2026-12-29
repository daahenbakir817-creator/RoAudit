--!nonstrict
-- Connects the panel to the scanner. Needs no plugin object, so it can be tested on its own.

local Catalog = require("./Catalog")
local Engine = require("./Engine")
local Project = require("./Project")

local ORDER = { error = 1, warning = 2, info = 3 }
local CONFIDENCE = { high = 1, medium = 2, low = 3 }
local SEVERITY = {
	error = Enum.Severity.Error,
	warning = Enum.Severity.Warning,
}

local Session = {}
local view: any
local scanning, stopRequested, changedSince = false, false, false
local last: any -- the latest report, before anything is ignored
local previous: { [string]: boolean }? -- fingerprints of the scan before
local statusParts: { string } = {}

-- Choices are kept by the plugin and never written into the place.
local store = { get = function(_: string): any return nil end, set = function(_: string, _: any) end }
local OFF, IGNORED = "ChecksOff", "Ignored"

function Session.configure(settings: any)
	store = settings
end

local function placeKey(): string
	return if game.PlaceId ~= 0 then tostring(game.PlaceId) else game.Name
end
local function checksOff(): { [string]: boolean }
	return store.get(OFF) or {}
end
local function ignoredHere(): { [string]: boolean }
	return (store.get(IGNORED) or {})[placeKey()] or {}
end

function Session.attach(panel: any)
	view = panel
end
function Session.stop()
	stopRequested = true
end
function Session.scriptChanged()
	if view and Session.hasReport and not scanning and not changedSince then
		changedSince = true
		view.setStatus("Scripts changed since the last scan.")
	end
end

local function displayPath(names: { string }): string
	local text = ""
	for _, name in names do
		if string.find(name, "^[%a_][%w_]*$") then
			text ..= if text == "" then name else "." .. name
		else
			text ..= `["{string.gsub(name, "%c", "?")}"]`
		end
	end
	return text
end

local function count(amount: number, word: string): string
	return `{amount} {word}{if amount == 1 then "" else "s"}`
end

local function group(report): { any }
	local groups, byKey = {}, {}
	for index, failure in report.errors do
		table.insert(groups, {
			id = `failure{index}`,
			rule = "",
			path = displayPath(failure.item.names),
			failure = failure.message,
			detail = "",
			findings = { failure },
			rank = 0,
		})
	end
	local itemIds = {} -- Two scripts can have the same path.
	for index, finding in report.findings do
		local path = displayPath(finding.item.names)
		itemIds[finding.item.key] = itemIds[finding.item.key] or index
		local target = if finding.target then displayPath(finding.target.names) else ""
		local key = `{finding.rule}\0{path}\0{itemIds[finding.item.key]}\0{target}\0{finding.scope or 0}`
		local existing = byKey[key]
		if existing and existing.findings[1].item == finding.item then
			table.insert(existing.findings, finding)
			continue
		end
		local rule = Catalog.rules[finding.rule]
		local detail = finding.subject or ""
		if finding.score then
			detail = `score {finding.score}`
		elseif finding.isNew then
			detail = if detail == "" then "new" else detail .. "  ·  new"
		elseif target ~= "" then
			detail = `see {target}{if finding.targetLine then ":" .. finding.targetLine else ""}`
		end
		local new = {
			id = key,
			rule = finding.rule,
			path = path,
			detail = detail,
			findings = { finding },
			rank = ORDER[rule.severity] * 10 + CONFIDENCE[rule.confidence],
		}
		byKey[key] = new
		table.insert(groups, new)
	end
	for _, item in groups do
		table.sort(item.findings, function(a, b)
			return a.line < b.line
		end)
	end
	table.sort(groups, function(a, b)
		if a.rank ~= b.rank then
			return a.rank < b.rank
		elseif a.path ~= b.path then
			return a.path < b.path
		elseif a.findings[1].line ~= b.findings[1].line then
			return a.findings[1].line < b.findings[1].line
		end
		return a.id < b.id
	end)
	return groups
end

-- Remember a finding by its text, so it stays ignored when lines above it change.
local function addContext(report)
	local seen, lines = {}, {}
	for _, finding in report.findings do
		local item = finding.item
		lines[item] = lines[item] or string.split((string.gsub(item.source, "\r\n", "\n")), "\n")
		local own = lines[item][finding.line] or ""
		local key = `{finding.rule}|{displayPath(item.names)}|{string.sub(string.gsub(own, "%s+", " "), 1, 120)}`
		seen[key] = (seen[key] or 0) + 1
		finding.fingerprint = `{key}|{seen[key]}`
		finding.code = {}
		for number = math.max(1, finding.line - 2), math.min(#lines[item], finding.line + 2) do
			-- Hidden code sits behind long gaps, so shorten those instead of cutting it off.
			local text = string.gsub(lines[item][number], "[ \t]+", function(gap)
				return if #gap >= 60 then " [many spaces] " else string.gsub(gap, "\t", "    ")
			end)
			table.insert(finding.code, { number = number, text = string.sub(text, 1, 200) })
		end
	end
end

-- Draw the latest report again with the current choices.
function Session.refresh()
	if not last then
		return
	end
	local off, ignored = checksOff(), ignoredHere()
	local visible = table.clone(last)
	visible.findings = {}
	visible.totals = { error = 0, warning = 0, info = 0 }
	local hidden, fresh, current = 0, 0, {}
	for _, finding in last.findings do
		if off[finding.rule] or ignored[finding.fingerprint] then
			hidden += 1
			continue
		end
		current[finding.fingerprint] = true
		finding.isNew = previous ~= nil and not previous[finding.fingerprint]
		fresh += if finding.isNew then 1 else 0
		table.insert(visible.findings, finding)
		visible.totals[Catalog.rules[finding.rule].severity] += 1
	end
	visible.hidden = hidden
	local parts = table.clone(statusParts)
	if previous then
		local gone = 0
		for fingerprint in previous do
			gone += if current[fingerprint] or ignored[fingerprint] then 0 else 1
		end
		table.insert(parts, 1, `{fresh} new, {gone} gone since the last scan`)
	end
	view.show(visible, group(visible))
	view.setStatus(table.concat(parts, "  ·  "))
end

function Session.ignore(item)
	local all = store.get(IGNORED) or {}
	local here = all[placeKey()] or {}
	for _, finding in item.findings do
		here[finding.fingerprint] = true
	end
	all[placeKey()] = here
	store.set(IGNORED, all)
	Session.refresh()
end
function Session.turnOff(rule: string)
	local off = checksOff()
	off[rule] = true
	store.set(OFF, off)
	Session.refresh()
end
function Session.showHidden()
	store.set(OFF, {})
	local all = store.get(IGNORED) or {}
	all[placeKey()] = nil
	store.set(IGNORED, all)
	Session.refresh()
end

function Session.scan()
	if scanning then
		stopRequested = true
		return
	end
	scanning, stopRequested, changedSince = true, false, false
	view.setScanning(true)
	view.setStatus("Reading scripts...")
	local started, lastPause = os.clock(), os.clock()
	local function pause()
		-- Give Studio time to draw, so it stays responsive in large places.
		if os.clock() - lastPause > 0.02 then
			task.wait()
			lastPause = os.clock()
		end
	end
	local ok, problem = pcall(function()
		task.wait()
		local items, packages, unreadable = Project.collect(pause)
		local report = Engine.scan(items, Catalog.rules, {
			rooted = true,
			mergeCopies = true,
			step = function(done, total)
				if os.clock() - lastPause > 0.02 then
					view.setProgress(done / total)
					view.setStatus(`Reviewing script {done + 1} of {total}`)
				end
				pause()
				return stopRequested
			end,
		})
		if report.stopped or #report.files == 0 then
			-- Reading nothing is not good news, so never show it as an empty result.
			view.setScanning(false)
			local reason = if report.stopped
				then "Stopped before the end." .. (if last then " You still see the results of the scan before." else "")
				elseif unreadable > 0 then `None of the {unreadable} scripts could be read.`
				elseif packages > 0 then "All scripts are in package folders, which RoAudit skips."
				else "There are no scripts in this place yet."
			view.setStatus(reason)
			return
		end
		addContext(report)
		local lines = 0
		for _, file in report.files do
			lines += file.lines
		end
		local parts = { count(#report.files, "script"), count(lines, "line"), string.format("%.1f s", os.clock() - started) }
		if packages > 0 then
			table.insert(parts, count(packages, "package script") .. " skipped")
		end
		if unreadable > 0 then
			table.insert(parts, count(unreadable, "script") .. " could not be read")
		end
		if report.suppressed > 0 then
			table.insert(parts, `{report.suppressed} ignored by comment`)
		end
		previous = nil
		if last then
			previous = {}
			for _, finding in last.findings do
				previous[finding.fingerprint] = true
			end
		end
		last, statusParts = report, parts
		Session.hasReport = true
		Session.refresh()
	end)
	scanning = false
	if not ok then
		view.setScanning(false)
		view.setStatus("The scan failed. Please report this message: " .. tostring(problem))
	end
end

function Session.open(finding)
	local problem = Project.open(finding.item.key, finding)
	if problem then
		view.setStatus(problem)
	end
end

-- The answer Studio expects from a Script Analysis callback. Must not yield.
function Session.diagnose(request)
	local instance = request.script
	if not instance then
		return { diagnostics = {} }
	end
	local ok, item, inPackage = pcall(Project.item, instance)
	if not ok or inPackage or #item.source > 120_000 then
		return { diagnostics = {} }
	end
	local known = cache[instance]
	if known and known.source == item.source then
		return known.response
	end
	local response = { diagnostics = {} }
	local reviewed, report = pcall(Engine.scan, { item }, Catalog.rules, { rooted = true })
	if reviewed then
		local off = checksOff()
		for _, finding in report.findings do
			local rule = Catalog.rules[finding.rule]
			if off[finding.rule] or rule.severity == "info" then
				continue -- Studio already has its own small hints.
			end
			local stop = { line = finding.endLine, character = finding.endColumn + 1 }
			if finding.endLine > finding.line then
				stop = { line = finding.line, character = 1000 }
			end
			table.insert(response.diagnostics, {
				range = { start = { line = finding.line, character = finding.column }, ["end"] = stop },
				code = finding.rule,
				message = `{rule.name}. {rule.explanation} Try: {rule.fix} (RoAudit)`,
				severity = SEVERITY[rule.severity],
			})
		end
	end
	cache[instance] = { source = item.source, response = response }
	return response
end

return Session
