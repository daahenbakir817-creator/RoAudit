-- Synthetic review fixture. Inspect this example without running it.
local RunService = game:GetService("RunService")
local docks = workspace:WaitForChild("Docks")
local shared = game:GetService("ReplicatedStorage"):WaitForChild("Harbor")
local palette = require(shared.Palette)

RunService.PreRender:Connect(function()
    for _, item in docks:GetDescendants() do
        if item:IsA("BasePart") then
            item.Color = palette.idle
        end
    end
    local wake = Instance.new("Part")
    wake.Parent = docks
    docks.ChildAdded:Connect(function(child)
        print(child.Name)
    end)
    local marker = docks:WaitForChild("Beacon")
    marker.Transparency = 0.3
end)
