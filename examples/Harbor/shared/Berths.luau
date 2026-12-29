local schedule = require(script.Parent.Schedule)

return function(boat)
    return schedule[boat]
end
