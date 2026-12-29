--!nonstrict
-- RoAudit for Roblox Studio. Reviews the open place on this computer.
-- It has no network access and changes nothing in the place.

local ScriptEditorService = game:GetService("ScriptEditorService")

local Catalog = require("./Catalog")
local Interface = require("./Interface")
local Session = require("./Session")

local INLINE_SETTING = "ShowInEditor"
local CALLBACK = "RoAudit"

local toolbar = plugin:CreateToolbar("RoAudit")
local toggle = toolbar:CreateButton("RoAuditToggle", "Check the scripts of this place for common problems", "", "RoAudit")
toggle.ClickableWhenViewportHidden = true

local widget = plugin:CreateDockWidgetPluginGui(
	"RoAuditPanel",
	DockWidgetPluginGuiInfo.new(Enum.InitialDockState.Right, false, false, 420, 640, 300, 320)
)
widget.Name = "RoAuditPanel"
widget.Title = "RoAudit"

local connections = {}
local view

local registered = false
local function setInline(enabled: boolean)
	plugin:SetSetting(INLINE_SETTING, enabled)
	if enabled and not registered then
		registered = pcall(function()
			ScriptEditorService:RegisterScriptAnalysisCallback(CALLBACK, 200, Session.diagnose)
		end)
		if not registered then
			view.setStatus("This Studio version does not allow findings in the editor.")
		end
	elseif not enabled and registered then
		pcall(function()
			ScriptEditorService:DeregisterScriptAnalysisCallback(CALLBACK)
		end)
		registered = false
	end
end

local inline = plugin:GetSetting(INLINE_SETTING) == true
view = Interface.mount(widget, Catalog.rules, inline, {
	scan = Session.scan,
	open = Session.open,
	inline = setInline,
	ignore = Session.ignore,
	turnOff = Session.turnOff,
	showHidden = Session.showHidden,
})
Session.configure({
	get = function(key)
		return plugin:GetSetting(key)
	end,
	set = function(key, value)
		plugin:SetSetting(key, value)
	end,
})
Session.attach(view)
view.setStatus("Private: your scripts stay on this computer.")
if inline then
	setInline(true)
end

table.insert(connections, toggle.Click:Connect(function()
	widget.Enabled = not widget.Enabled
end))
table.insert(connections, widget:GetPropertyChangedSignal("Enabled"):Connect(function()
	toggle:SetActive(widget.Enabled)
end))
table.insert(connections, ScriptEditorService.TextDocumentDidChange:Connect(function(document)
	if not document:IsCommandBar() then
		Session.scriptChanged()
	end
end))
toggle:SetActive(widget.Enabled)

plugin.Unloading:Connect(function()
	Session.stop()
	for _, connection in connections do
		connection:Disconnect()
	end
	if registered then
		pcall(function()
			ScriptEditorService:DeregisterScriptAnalysisCallback(CALLBACK)
		end)
	end
	view.destroy()
end)
