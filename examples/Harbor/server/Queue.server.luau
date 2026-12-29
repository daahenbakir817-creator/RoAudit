local jobs = { "unload", "inspect", "depart" }
while #jobs > 0 do
    local nextJob = table.remove(jobs, 1)
    print(nextJob)
end
