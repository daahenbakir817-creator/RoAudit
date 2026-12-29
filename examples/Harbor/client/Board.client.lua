local status = workspace:WaitForChild("Board", 3):FindFirstChild("Status")
if status then
    wait(0.5)
    print(status.Name)
end
