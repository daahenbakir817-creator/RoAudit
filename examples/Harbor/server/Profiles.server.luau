local Players = game:GetService("Players")
local DataStoreService = game:GetService("DataStoreService")

local coinStore = DataStoreService:GetDataStore("Coins")
local coins = {}

Players.PlayerAdded:Connect(function(player)
    local loaded, saved = pcall(function()
        return coinStore:GetAsync(player.UserId)
    end)
    coins[player] = loaded and saved or 100
end)

Players.PlayerRemoving:Connect(function(player)
    pcall(function()
        coinStore:SetAsync(player.UserId, coins[player])
    end)
    coins[player] = nil
end)
