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
	info = Enum.Severity.Information,
}

local Session = {}
local view: any
local scanning, stopRequested, changedSince = false, false, false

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
	for _, finding in report.findings do
		local path = displayPath(finding.item.names)
		local target = if finding.target then displayPath(finding.target.names) else ""
		local key = `{finding.rule}\0{path}\0{target}`
		local existing = byKey[key]
		if existing and existing.findings[1].item == finding.item then
			table.insert(existing.findings, finding)
			continue
		end
		local rule = Catalog.rules[finding.rule]
		local detail = finding.subject or ""
		if finding.score then
			detail = `score {finding.score}`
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
		local totals = { error = 0, warning = 0, info = 0 }
		for _, finding in report.findings do
			totals[Catalog.rules[finding.rule].severity] += 1
		end
		report.totals = totals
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
		Session.hasReport = true
		view.show(report, group(report))
		view.setStatus((if report.stopped then "Stopped early. " else "") .. table.concat(parts, "  ·  "))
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

-- Findings inside the script editor ------------------------------------------------

local cache = setmetatable({}, { __mode = "k" })

-- The answer Studio expects from a Script Analysis callback. Must not yield.
function Session.diagnose(request)
	local instance = request.script
	if not instance then
		return { diagnostics = {} }
	end
	local ok, item, inPackage = pcall(Project.item, instance)
	if not ok or inPackage or #item.source > 300_000 then
		return { diagnostics = {} }
	end
	local known = cache[instance]
	if known and known.source == item.source then
		return known.response
	end
	local response = { diagnostics = {} }
	local reviewed, report = pcall(Engine.scan, { item }, Catalog.rules, { rooted = true })
	if reviewed then
		for _, finding in report.findings do
			local rule = Catalog.rules[finding.rule]
			local stop = { line = finding.endLine, character = finding.endColumn + 1 }
			if finding.endLine > finding.line then
				stop = { line = finding.line, character = 1000 }
			end
			table.insert(response.diagnostics, {
				range = { start = { line = finding.line, character = finding.column }, ["end"] = stop },
				code = finding.rule,
				message = `RoAudit: {rule.description} {rule.fix}`,
				severity = SEVERITY[rule.severity],
			})
		end
	end
	cache[instance] = { source = item.source, response = response }
	return response
end

return Session
