local ReplicatedStorage = game:GetService("ReplicatedStorage")
local sell = ReplicatedStorage.Remotes.Sell
local confirm = ReplicatedStorage.Remotes.Confirm

sell.OnServerEvent:Connect(function(player, crate, price)
    if confirm:InvokeClient(player) then
        player.leaderstats.Coins.Value += price
        crate:Destroy()
    end
end)
