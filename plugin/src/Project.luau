--!nonstrict
-- Reads the scripts of the open place. Never changes anything.

local ScriptEditorService = game:GetService("ScriptEditorService")

local Project = {}

local CONTAINERS = {
	"Workspace", "ReplicatedFirst", "ReplicatedStorage", "ServerScriptService", "ServerStorage",
	"StarterGui", "StarterPack", "StarterPlayer", "SoundService", "Lighting", "Teams", "TextChatService", "Chat",
	"TestService",
}
local CLIENT = { StarterPlayer = true, StarterGui = true, StarterPack = true, ReplicatedFirst = true }
-- Installed by Wally or pesde. Findings there belong to someone else.
local PACKAGES = {
	Packages = true, DevPackages = true, ServerPackages = true, luau_packages = true, roblox_packages = true,
	roblox_server_packages = true, lune_packages = true,
}

local function describe(instance: Instance): ({ string }, boolean)
	local names, inPackage = {}, false
	local current: Instance? = instance
	while current and current ~= game do
		local parent = current.Parent
		if parent == game then
			table.insert(names, 1, current.ClassName)
		else
			table.insert(names, 1, current.Name)
			inPackage = inPackage or PACKAGES[current.Name] == true
		end
		current = parent
	end
	return names, inPackage
end

function Project.item(instance: Instance)
	local names, inPackage = describe(instance)
	local side = ""
	if instance:IsA("ModuleScript") then
		side = if CLIENT[names[1]] then "client" else ""
	elseif instance:IsA("LocalScript") then
		side = "client"
	else
		local context = (instance :: Script).RunContext
		side = if context == Enum.RunContext.Client
			then "client"
			elseif context == Enum.RunContext.Plugin then "plugin"
			else "server"
	end
	return {
		key = instance,
		names = names,
		side = side,
		isModule = instance:IsA("ModuleScript"),
		source = ScriptEditorService:GetEditorSource(instance :: LuaSourceContainer),
	}, inPackage
end

-- Returns the scripts to review and how many were skipped.
function Project.collect(pause: () -> ()): ({ any }, number, number)
	local items, packages, unreadable = {}, 0, 0
	for _, name in CONTAINERS do
		local ok, service = pcall(game.GetService, game, name)
		if not ok or not service then
			continue
		end
		for index, instance in service:GetDescendants() do
			if index % 5000 == 0 then
				pause()
			end
			if instance:IsA("LuaSourceContainer") then
				local read, item, inPackage = pcall(Project.item, instance)
				if not read then
					unreadable += 1
				elseif inPackage then
					packages += 1
				else
					table.insert(items, item)
				end
			end
		end
	end
	return items, packages, unreadable
end

-- Opens a script and selects the finding. Returns a message when that fails.
function Project.open(instance: Instance, finding): string?
	if not instance:IsDescendantOf(game) then
		return "This script is no longer in the place. Scan again."
	end
	local start = { Line = finding.line, Character = finding.column or 1 }
	local stop = { Line = finding.endLine or finding.line, Character = (finding.endColumn or 1) + 1 }
	if stop.Line > start.Line + 3 then
		stop = { Line = start.Line, Character = 1000 } -- Do not select a whole function.
	end
	local ok, opened, message = pcall(function()
		return ScriptEditorService:OpenScriptDocumentAsync(instance :: LuaSourceContainer, {
			HighlightRange = { Start = start, End = stop },
		})
	end)
	if not ok then
		return tostring(opened)
	end
	return if opened then nil else tostring(message)
end

return Project
