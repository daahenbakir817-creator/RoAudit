local function tide(hour: number): string
    if hour < 6 then
        return "rising"
    elseif hour < 12 then
        return "high"
    end
    return "falling"
end

print(tide(10))
