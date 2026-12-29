local Players = game:GetService("Players")
local RunService = game:GetService("RunService")
local DataStoreService = game:GetService("DataStoreService")

local cargo = DataStoreService:GetDataStore("Cargo")

Players.PlayerAdded:Connect(function(player)
    local crates = cargo:GetAsync(player.UserId)
    player:SetAttribute("Crates", crates)
    RunService.Heartbeat:Connect(function(delta)
        player:SetAttribute("Docked", player:GetAttribute("Docked") + delta)
    end)
end)
