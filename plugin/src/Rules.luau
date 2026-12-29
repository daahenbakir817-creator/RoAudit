--!nonstrict
--!optimize 2
-- Detection rules. Mirrors src/roaudit/rules.py and src/roaudit/roblox.py.

local Flow = require("./Flow")
local Hazards = require("./Hazards")

type Node = any
type Set = { [any]: any }
type Emit = (rule: string, node: Node, detail: { [string]: any }?) -> ()

local set, strip, scope, walk = Flow.set, Flow.strip, Flow.scope, Flow.walk
local resolve, service, place, globalName = Flow.resolve, Flow.service, Flow.place, Flow.globalName
local discarded, isInstanceNew, CONNECT = Flow.discarded, Flow.isInstanceNew, Flow.CONNECT

local Rules = {}

local RENDER = set("RenderStepped PreRender")
local FRAME = set("RenderStepped PreRender Heartbeat Stepped PreAnimation PreSimulation PostSimulation")
local LEGACY = set("wait spawn delay")
local CREATORS = set("Clone Create LoadAnimation")
local LOOPS = set("While Repeat NumericFor GenericFor")
local REPEATING = set(
	"PlayerAdded PlayerRemoving CharacterAdded CharacterRemoving ChildAdded ChildRemoved DescendantAdded "
		.. "DescendantRemoving OnServerEvent OnClientEvent Activated MouseButton1Click MouseButton1Down MouseButton1Up "
		.. "MouseEnter MouseLeave InputBegan InputChanged InputEnded Touched TouchEnded Changed Equipped Unequipped "
		.. "Triggered MouseClick Event"
)
local SIGNAL_METHODS =
	set("GetPropertyChangedSignal GetAttributeChangedSignal GetInstanceAddedSignal GetInstanceRemovedSignal")
local STORES = set("GetDataStore GetOrderedDataStore GetGlobalDataStore")
local REQUESTS = set(
	"GetAsync SetAsync UpdateAsync RemoveAsync IncrementAsync GetSortedAsync ListKeysAsync ListVersionsAsync "
		.. "GetVersionAsync GetVersionAtTimeAsync RemoveVersionAsync"
)
local OLD_CLASSES =
	set("BodyAngularVelocity BodyForce BodyGyro BodyPosition BodyThrust BodyVelocity RocketPropulsion")
local OLD_WORKSPACE = set(
	"FindPartOnRay FindPartOnRayWithIgnoreList FindPartOnRayWithWhitelist FindPartsInRegion3 "
		.. "FindPartsInRegion3WithIgnoreList FindPartsInRegion3WithWhiteList"
)
local SERVER_ROOTS = set("ServerStorage ServerScriptService")
local PASS_THROUGH = set("Name Parent ClassName")
local DESTRUCTIVE = set(
	"Destroy Remove ClearAllChildren SetAttribute PivotTo MoveTo TakeDamage SetPrimaryPartCFrame SetNetworkOwner "
		.. "Kick BreakJoints"
)
local WRITING_METHODS = { TakeDamage = 1, SetAttribute = 2, PivotTo = 1, MoveTo = 1 }
local SENSITIVE =
	set("Value Health MaxHealth WalkSpeed JumpPower JumpHeight CFrame Position Team Parent")
local PERMISSIONS =
	{ "admin", "owner", "moderator", "staff", "permission", "allowed", "authori", "getrank", "isingroup", "creatorid" }
local CONVERSIONS = set("math.floor math.ceil math.round math.abs Vector3.new CFrame.new")
local COMPARISONS = { ["=="] = true, ["~="] = true, ["<"] = true, [">"] = true, ["<="] = true, [">="] = true, ["and"] = true, ["or"] = true }

Rules.MIN_LINES = 10
Rules.MIN_TOKENS = 80

function Rules.complexity(func: Node): number
	local score = 1
	scope(func, function(node)
		if node.kind == "If" then
			score += #node.conds
		elseif node.kind == "IfExpr" then
			score += #node.parts // 2
		elseif LOOPS[node.kind] then
			score += 1
		elseif node.kind == "Binary" and (node.op == "and" or node.op == "or") then
			score += 1
		end
	end)
	return score
end

-- Frame callbacks ---------------------------------------------------------------

local function newObject(expr: Node, changed: Set): boolean
	while expr.kind == "Member" or expr.kind == "MethodCall" do
		if expr.kind == "MethodCall" and CREATORS[expr.name] then
			return true
		end
		expr = resolve(expr.object)
	end
	return isInstanceNew(expr, changed)
end

local function frameRules(chunk, changed: Set, functions, once: (Node) -> boolean, emit: Emit)
	local callbacks, rendered = {}, {}
	for _, call in chunk.byKind.MethodCall or {} do
		local render = false
		if CONNECT[call.name] and #call.args == 1 then
			local event = resolve(call.object)
			if event.kind ~= "Member" or not FRAME[event.name] or service(event.object, changed) ~= "RunService" then
				continue
			end
			render = RENDER[event.name] == true
		elseif call.name == "BindToRenderStep" and #call.args == 3 and service(call.object, changed) == "RunService" then
			render = true
		else
			continue
		end
		local func = functions.find(call.args[#call.args])
		if func then
			table.insert(callbacks, func)
			if render then
				table.insert(rendered, func)
			end
		end
	end
	local inRender = {}
	for _, func in functions.reachable(rendered) do
		inRender[func] = true
	end
	for _, func in functions.reachable(callbacks) do
		local render = inRender[func]
		scope(func, function(call)
			local found
			if call.kind == "MethodCall" then
				if call.name == "GetDescendants" and #call.args == 0 then
					found = "RA101"
				elseif CONNECT[call.name] and #call.args == 1 and discarded(call) then
					found = if newObject(resolve(call.object), changed) then nil else "RA201"
				elseif render and call.name == "WaitForChild" and (#call.args == 1 or #call.args == 2) then
					found = "RA304"
				end
			elseif call.kind == "Call" then
				if isInstanceNew(call, changed) then
					-- Behind a condition it is usually a single event, such as a hit effect.
					found = if Flow.alwaysRuns(call, func) then "RA102" else nil
				elseif render then
					local target = resolve(call.func)
					if target.kind == "Member" and target.name == "wait" and globalName(target.object, changed) == "task" then
						found = "RA304"
					end
				end
			end
			if found and not once(call) then
				emit(found, call)
			end
		end)
	end
end

-- Queues, tables, timeouts --------------------------------------------------------

local function trims(conds: { Node }, key: string): boolean
	for _, item in conds do
		local cond = strip(item)
		if cond.kind == "Binary" and (cond.op == ">" or cond.op == ">=") then
			local size, limit = strip(cond.left), strip(cond.right)
			if size.kind == "Unary" and size.op == "#" and place(size.operand) == key then
				return not (limit.kind == "Number" and (limit.text == "0" or limit.text == "1"))
			end
		end
	end
	return false
end

local function readsFirst(cond: Node, key: string): boolean
	local first, found = key .. "\0[1]", false
	walk(cond, function(node)
		if node.kind == "Index" and place(node) == first then
			found = true
		end
		return found
	end)
	return found
end

local function inRepeatingLoop(call: Node): boolean
	if #call.args ~= 2 then
		return false
	end
	local queue, index = strip(call.args[1]), strip(call.args[2])
	local key = place(queue)
	if not key or index.kind ~= "Number" or index.text ~= "1" then
		return false
	end
	local root = queue
	while root.kind ~= "Name" do
		root = strip(root.object)
	end
	local child, parent = call, call.parent
	while parent and parent.kind ~= "Function" do
		if parent.kind == "If" and child.kind == "Block" and trims(parent.conds, key) then
			return false
		end
		if parent.kind == "While" and child == parent.body then
			if trims({ parent.cond }, key) or readsFirst(parent.cond, key) then
				return false
			end
		end
		if LOOPS[parent.kind] and (parent.kind == "While" or parent.kind == "Repeat" or child == parent.body) then
			local binding = root.binding
			return not binding or binding.decl.first < parent.first
		end
		child, parent = parent, parent.parent
	end
	return false
end

local function duplicateKeys(node: Node, emit: Emit)
	local seen = {}
	for _, item in node.items do
		local key = if item.key then strip(item.key) else nil
		local value
		if item.name then
			value = "s:" .. item.name
		elseif key and key.kind == "String" and not key.escaped then
			value = "s:" .. key.value
		elseif key and key.kind == "Number" and string.find(key.text, "^%d+$") then
			value = "n:" .. (string.match(key.text, "^0*(%d+)$") or "0")
		elseif key and key.kind == "Constant" and key.value ~= "nil" then
			value = "b:" .. key.value
		else
			continue
		end
		if seen[value] then
			emit("RA303", item)
		end
		seen[value] = true
	end
end

local function dereferenced(expr: Node): boolean
	while expr.parent.kind == "Paren" do
		expr = expr.parent
	end
	local parent = expr.parent
	return (parent.kind == "Member" or parent.kind == "Index" or parent.kind == "MethodCall") and parent.object == expr
end

local function owner(node: Node): Node?
	local parent = node.parent
	while parent and parent.kind ~= "Function" do
		parent = parent.parent
	end
	return parent
end

local function inlineProtected(node: Node, changed: Set): boolean
	local func = owner(node)
	if not func then
		return false
	end
	local parent = func.parent
	if parent.kind ~= "Call" or parent.args[1] ~= func then
		return false
	end
	local name = globalName(parent.func, changed)
	return name == "pcall" or name == "xpcall"
end

local function shortTimeout(expr: Node): boolean
	if expr.kind ~= "Number" then
		return false
	end
	local value = tonumber((string.gsub(expr.text, "_", "")))
	return value ~= nil and value < 3600
end

-- Listeners -----------------------------------------------------------------------

local function componentSetups(chunk, functions, add: (Node) -> ())
	for _, stat in chunk.byKind.FunctionStat or {} do
		local target = stat.target
		if target.kind == "Member" and (target.name == "init" or target.name == "didMount") then
			local component = resolve(target.object)
			if component.kind == "MethodCall" and component.name == "extend" then
				add(stat.func)
			end
		end
	end
	for _, call in chunk.byKind.Call or {} do
		local hook = resolve(call.func)
		if hook.kind == "Member" and (hook.name == "useEffect" or hook.name == "useLayoutEffect") and #call.args > 0 then
			local effect = functions.find(call.args[1])
			if effect then
				local cleans = false
				scope(effect, function(node)
					if node.kind == "Return" and #node.values > 0 then
						cleans = true
					end
				end)
				if not cleans then
					add(effect)
				end
			end
		end
	end
end

-- A service, or an object with a fixed name inside one, such as a remote or a door.
local function lasting(expr: Node, changed: Set): boolean
	for _ = 1, 32 do
		expr = resolve(expr)
		if service(expr, changed) then
			return true
		end
		if expr.kind == "Member" then
			if expr.name == "Character" or expr.name == "Parent" then
				return false
			end
		elseif expr.kind == "Index" then
			if strip(expr.key).kind ~= "String" then
				return false
			end
		elseif
			expr.kind ~= "MethodCall"
			or (expr.name ~= "WaitForChild" and expr.name ~= "FindFirstChild")
			or #expr.args == 0
			or expr.args[1].kind ~= "String"
		then
			return false
		end
		expr = expr.object
	end
	return false
end

local function serviceListeners(chunk, changed: Set, functions, once: (Node) -> boolean, emit: Emit)
	local handlers = {}
	for _, outer in chunk.byKind.MethodCall or {} do
		if CONNECT[outer.name] and #outer.args == 1 then
			local event = resolve(outer.object)
			local repeats = (event.kind == "Member" and REPEATING[event.name])
				or (event.kind == "MethodCall" and SIGNAL_METHODS[event.name])
			local handler = if repeats then functions.find(outer.args[1]) else nil
			if handler then
				table.insert(handlers, handler)
			end
		end
	end
	componentSetups(chunk, functions, function(func)
		table.insert(handlers, func)
	end)
	for _, handler in functions.reachable(handlers, true) do
		scope(handler, function(inner)
			if inner.kind ~= "MethodCall" or not CONNECT[inner.name] or #inner.args ~= 1 or not discarded(inner) then
				return
			end
			local signal = resolve(inner.object)
			local owned = signal.kind == "Member" or (signal.kind == "MethodCall" and SIGNAL_METHODS[signal.name])
			if owned and lasting(signal.object, changed) and not once(inner) then
				emit("RA202", inner)
			end
		end)
	end
end

-- Data stores ---------------------------------------------------------------------

local function createsStore(expr: Node, changed: Set): boolean
	local store = resolve(expr)
	return store.kind == "MethodCall" and STORES[store.name] == true and service(store.object, changed) == "DataStoreService"
end

local function storeKey(expr: Node): any
	expr = strip(expr)
	if expr.kind == "Member" then
		return expr.name
	elseif expr.kind == "Name" then
		if not expr.binding then
			return "global " .. expr.name
		end
		local init = expr.binding.init
		-- A variable that starts with a value has another meaning before the store arrives.
		if (not init or (init.kind == "Constant" and init.value == "nil")) and expr.binding.kind == "local" then
			return expr.binding
		end
	end
	return nil
end

-- Fields and variables that only ever receive a data store, such as `self.store`.
local function storePlaces(chunk, changed: Set): Set
	local places = {}
	for _, stat in chunk.byKind.Assign or {} do
		for index, target in stat.targets do
			local value = stat.values[index]
			if value and value.kind == "Constant" and value.value == "nil" then
				continue
			end
			local key = storeKey(target)
			if key then
				local isStore = value ~= nil and createsStore(value, changed)
				places[key] = places[key] ~= false and isStore
			end
		end
	end
	return places
end

local function protection(chunk, changed: Set, functions)
	local safe, names, pending = {}, {}, {}

	-- Known callers that let an error in their callback end the thread.
	local function uncaught(call: Node): boolean
		if call.kind == "MethodCall" then
			return CONNECT[call.name] or call.name == "Once" or call.name == "BindToClose"
		end
		local callee = resolve(call.func)
		if callee.kind == "Member" then
			local library = globalName(callee.object, changed)
			return library == "task" or library == "coroutine"
		end
		local name = globalName(callee, changed)
		return name == "spawn" or name == "delay"
	end
	local function add(target: Node)
		local func = functions.find(target)
		if func then
			table.insert(pending, func)
		elseif strip(target).kind == "Member" then
			names[strip(target).name] = true
		end
	end
	for _, kind in { "Call", "MethodCall" } do
		for _, call in chunk.byKind[kind] or {} do
			local caller = if kind == "Call" then globalName(call.func, changed) else nil
			if caller == "pcall" or caller == "xpcall" then
				if call.args[1] then
					add(call.args[1])
				end
			elseif not uncaught(call) then
				for _, arg in call.args do -- An unknown function may call it safely.
					local kindOf = strip(arg).kind
					if kindOf == "Name" or kindOf == "Member" then
						add(arg)
					end
				end
			end
		end
	end
	while #pending > 0 do
		local func = table.remove(pending)
		if not safe[func] then
			safe[func] = true
			walk(func, function(node)
				if node.kind == "Call" or node.kind == "MethodCall" then
					local called = functions.called(node)
					if called then
						table.insert(pending, called)
					elseif node.kind == "MethodCall" then
						names[node.name] = true
					else
						add(node.func)
					end
				end
				return false
			end)
		end
	end

	return function(node: Node): boolean
		local func = owner(node)
		if not func then
			return false
		end
		local current = func
		while current do
			if safe[current] then
				return true
			end
			current = owner(current)
		end
		local parent = func.parent
		if parent.kind == "Call" or parent.kind == "MethodCall" then
			return not uncaught(parent) and parent.func ~= func
		end
		if node.parent.kind == "Return" then
			return true -- A thin wrapper leaves error handling to its caller.
		end
		if parent.kind == "FunctionStat" then
			return parent.target.kind == "Member" and names[parent.target.name] == true
		end
		return parent.kind ~= "LocalFunction" and parent.kind ~= "LocalStat"
	end
end

-- Remotes -------------------------------------------------------------------------

-- Functions that change the form of a value but accept anything a cheater sends.
local function converts(call: Node): boolean
	local func = strip(call.func)
	if func.kind == "Name" then
		return func.name == "tonumber" or func.name == "tostring"
	end
	return func.kind == "Member" and func.object.kind == "Name" and CONVERSIONS[`{func.object.name}.{func.name}`] == true
end

-- True when the parent expression still holds whatever the client sent.
local function passesOn(node: Node): boolean
	local parent = node.parent
	if parent.kind == "Call" then
		return converts(parent) and table.find(parent.args, node) ~= nil
	elseif parent.kind == "Binary" then
		return parent.op == "or" and parent.left == node -- A default value.
	end
	return parent.kind == "Paren" or parent.kind == "Member"
end

local HARMLESS = set("Name Number Constant Member Paren Unary")

-- True for `value = tonumber(value) or 0`, which is not a check.
local function onlyConverted(param): boolean
	for _, write in param.writeNodes do
		local stat = write.parent
		if stat.kind ~= "Assign" or #stat.targets ~= 1 or #stat.values ~= 1 then
			return false
		end
		local fine = true
		walk(stat.values[1], function(part)
			if part.kind == "Call" then
				fine = fine and converts(part)
			elseif part.kind == "Binary" then
				fine = fine and (not COMPARISONS[part.op] or part.op == "and" or part.op == "or")
			else
				fine = fine and HARMLESS[part.kind] == true
			end
			return not fine
		end)
		if not fine then
			return false
		end
	end
	return true
end

local function classify(read: Node, params: Set): string
	local node, parent, calculated = read, read.parent, false
	while true do
		if parent.kind == "Member" or (parent.kind == "Index" and parent.object == node) then
			local outer = parent.parent
			if outer.kind == "Assign" and table.find(outer.targets, parent) then
				return "sink"
			elseif outer.kind == "CompoundAssign" and outer.target == parent then
				return "sink"
			end
		elseif parent.kind == "Binary" and not COMPARISONS[parent.op] and parent.op ~= ".." then
			calculated = true
		elseif parent.kind == "Unary" and parent.op == "-" then
			calculated = true
		elseif parent.kind == "Call" and converts(parent) and table.find(parent.args, node) then
			calculated = true
		elseif parent.kind == "Binary" and parent.op == "or" and parent.left == node then
			-- A default value.
		elseif parent.kind ~= "Paren" then
			break
		end
		node, parent = parent, parent.parent
	end
	if parent.kind == "Binary" and parent.op == ".." then
		return "other" -- Building a message does not check the value.
	end
	if parent.kind == "MethodCall" then
		if parent.object == node then
			return if DESTRUCTIVE[parent.name] then "sink" else "check"
		end
		if parent.name == "FireClient" or parent.name == "FireAllClients" then
			return "other"
		end
		return if WRITING_METHODS[parent.name] == table.find(parent.args, node) then "sink" else "check"
	elseif parent.kind == "Call" and parent.func.kind == "Name" then
		if not parent.func.binding and (parent.func.name == "loadstring" or parent.func.name == "require") then
			return "sink"
		end
		return if parent.func.name == "print" or parent.func.name == "warn" then "other" else "check"
	elseif parent.kind == "CompoundAssign" then
		return if parent.target.kind == "Member" or parent.target.kind == "Index" then "sink" else "other"
	elseif parent.kind == "Assign" then
		if #parent.targets == 1 and parent.targets[1].kind == "Name" then
			local own = parent.targets[1].binding
			return if own and params[own] then "other" else "check"
		end
		local position = table.find(parent.values, node)
		if not position then
			return "check"
		end
		local target = parent.targets[math.min(position, #parent.targets)]
		if target.kind == "Member" then
			return if calculated or SENSITIVE[target.name] then "sink" else "other"
		elseif target.kind == "Index" then
			local key = strip(target.key)
			local chosen = key.kind == "Name" and key.binding and params[key.binding]
			return if calculated or chosen then "sink" else "other"
		end
		return "check"
	elseif parent.kind == "TableItem" or parent.kind == "Return" or parent.kind == "Interp" then
		return "other"
	elseif parent.kind == "If" or parent.kind == "IfExpr" or (parent.kind == "Unary" and parent.op == "not") then
		return "other" -- Being present is not a check.
	elseif parent.kind == "Binary" and (parent.op == "and" or parent.op == "or") then
		return "other"
	end
	return "check"
end

local function authorized(handler: Node): boolean
	local found = false
	scope(handler, function(node)
		if node.kind == "If" and not found then
			for _, cond in node.conds do
				walk(cond, function(part)
					if type(part.name) == "string" then
						local name = string.lower(part.name)
						for _, word in PERMISSIONS do
							if string.find(name, word, 1, true) then
								found = true
							end
						end
					end
					return found
				end)
			end
		end
	end)
	return found
end

local function uncheckedArguments(chunk, functions, emit: Emit)
	local handlers, seen = {}, {}
	local function add(func: Node?)
		if func and not seen[func] then
			seen[func] = true
			table.insert(handlers, func)
		end
	end
	for _, call in chunk.byKind.MethodCall or {} do
		if (CONNECT[call.name] or call.name == "Once") and #call.args == 1 then
			local event = resolve(call.object)
			if event.kind == "Member" and event.name == "OnServerEvent" then
				add(functions.find(call.args[1]))
			end
		end
	end
	for _, stat in chunk.byKind.Assign or {} do
		for index, target in stat.targets do
			if target.kind == "Member" and target.name == "OnServerInvoke" and stat.values[index] then
				add(functions.find(stat.values[index]))
			end
		end
	end
	for _, stat in chunk.byKind.FunctionStat or {} do
		if stat.target.kind == "Member" and stat.target.name == "OnServerInvoke" then
			add(stat.func)
		end
	end
	for _, handler in handlers do
		if authorized(handler) then
			continue
		end
		local params = {}
		for index = 2, #handler.params do
			params[handler.params[index]] = true
		end
		for index = 2, #handler.params do
			local param = handler.params[index]
			if param.writes > 0 and not onlyConverted(param) then
				continue
			end
			-- Follow constant local aliases of the value.
			local pending, known, sinks, checked = { param }, { [param] = true }, {}, false
			while #pending > 0 do
				for _, read in table.remove(pending).reads do
					local node = read
					while passesOn(node) do
						node = node.parent
					end
					local alias
					if node.parent.kind == "LocalStat" then
						for _, binding in node.parent.locals do
							if binding.init == node then
								alias = binding
							end
						end
					end
					if alias and alias.writes == 0 then
						if not known[alias] then
							known[alias] = true
							table.insert(pending, alias)
						end
					else
						local use = classify(read, params)
						if use == "check" then
							checked = true
						elseif use == "sink" then
							table.insert(sinks, read)
						end
					end
				end
			end
			if not checked then
				for _, read in sinks do
					emit("RA501", read, { scope = handler.line })
				end
			end
		end
	end
end

-- The parent argument only costs something when properties follow. UI modifiers are cheap.
local function configuredLater(call: Node): boolean
	local class = resolve(call.args[1])
	if class.kind == "String" and string.sub(class.value, 1, 2) == "UI" then
		return false
	end
	local node = call
	while node.parent.kind == "Paren" do
		node = node.parent
	end
	if node.parent.kind == "Member" then
		return node.parent.parent.kind == "Assign"
	elseif node.parent.kind ~= "LocalStat" then
		return false
	end
	for _, binding in node.parent.locals do
		if binding.init == call then
			for _, read in binding.reads do
				local field = read.parent
				if field.kind == "Member" and field.parent.kind == "Assign" and table.find(field.parent.targets, field) then
					return true
				end
			end
		end
	end
	return false
end

local function serverAccess(chunk, changed: Set, emit: Emit)
	for _, kind in { "Member", "MethodCall", "Name" } do
		for _, node in chunk.byKind[kind] or {} do
			if node.name == "IsServer" or node.name == "IsStudio" then
				return
			end
		end
	end
	local first = {}
	for _, kind in { "Member", "Index", "MethodCall" } do
		for _, node in chunk.byKind[kind] or {} do
			local name = service(node.object, changed)
			if name and SERVER_ROOTS[name] and (kind == "Index" or not PASS_THROUGH[node.name]) then
				if not first[name] or node.first < first[name].first then
					first[name] = node
				end
			end
		end
	end
	for name, node in first do
		emit("RA402", node, { subject = name })
	end
end

-- Assignments to MarketplaceService.ProcessReceipt.
function Rules.receipts(chunk, changed: Set): { Node }
	local result = {}
	local function check(target: Node)
		if
			target.kind == "Member"
			and target.name == "ProcessReceipt"
			and service(target.object, changed) == "MarketplaceService"
		then
			table.insert(result, target)
		end
	end
	for _, stat in chunk.byKind.Assign or {} do
		for _, target in stat.targets do
			check(target)
		end
	end
	for _, stat in chunk.byKind.FunctionStat or {} do
		check(stat.target)
	end
	return result
end

local function firstAtOrAfter(starts: { number }, count: number, offset: number): number
	local low, high = 1, count + 1
	while low < high do
		local middle = (low + high) // 2
		if starts[middle] < offset then
			low = middle + 1
		else
			high = middle
		end
	end
	return low
end

-- Large functions with a key that is equal for token-for-token copies.
function Rules.bodies(chunk): { { func: Node, key: string } }
	local result = {}
	for _, func in chunk.byKind.Function or {} do
		local body = func.body
		if func.endLine - func.line + 1 >= Rules.MIN_LINES and #body.body > 0 then
			local from = firstAtOrAfter(chunk.starts, chunk.count, body.first)
			local to = firstAtOrAfter(chunk.starts, chunk.count, body.last + 1) - 1
			if to - from + 1 >= Rules.MIN_TOKENS then
				local names = {}
				for _, param in func.params do
					table.insert(names, param.name)
				end
				local key = table.concat(names, ",") .. "\n" .. table.concat(chunk.texts, "\0", from, to)
				table.insert(result, { func = func, key = key })
			end
		end
	end
	return result
end

-- Runs every rule that needs one script only. Returns the complexity per function.
function Rules.analyze(chunk, side: string, limit: number, emit: Emit): { number }
	local changed = Flow.changedGlobals(chunk)
	local functions, once = Flow.functions(chunk), Flow.guards(changed)
	frameRules(chunk, changed, functions, once, emit)
	serviceListeners(chunk, changed, functions, once, emit)
	uncheckedArguments(chunk, functions, emit)
	Hazards.hidden(chunk, changed, emit)
	Hazards.unsafeLoads(chunk, changed, functions, function(node)
		emit("RA310", node)
	end)
	if side == "client" then
		serverAccess(chunk, changed, emit)
	end

	local scores = {}
	for _, func in chunk.byKind.Function or {} do
		local score = Rules.complexity(func)
		table.insert(scores, score)
		if score > limit then
			emit("RA302", func, { score = score })
		end
	end
	for _, node in chunk.byKind.Table or {} do
		duplicateKeys(node, emit)
	end

	local places, isProtected = storePlaces(chunk, changed), nil
	for _, call in chunk.byKind.MethodCall or {} do
		if
			call.name == "WaitForChild"
			and #call.args == 2
			and shortTimeout(strip(call.args[2]))
			and dereferenced(call)
			and not inlineProtected(call, changed)
		then
			emit("RA305", call)
		end
		if call.name == "InvokeClient" and #call.args > 0 then
			emit("RA306", call)
		elseif
			REQUESTS[call.name]
			and (createsStore(call.object, changed) or places[storeKey(call.object) or false])
		then
			isProtected = isProtected or protection(chunk, changed, functions)
			if not isProtected(call) then
				emit("RA307", call)
			end
		elseif OLD_WORKSPACE[call.name] and service(call.object, changed) == "Workspace" then
			emit("RA309", call, { subject = call.name })
		end
	end

	local customEnvironment = false
	for _, call in chunk.byKind.Call or {} do
		local target = strip(call.func)
		if target.kind == "Name" and target.name == "setfenv" then
			customEnvironment = true
		end
	end
	for _, call in chunk.byKind.Call or {} do
		local target = strip(call.func)
		local name = globalName(target, changed)
		if name and LEGACY[name] and not customEnvironment then
			emit("RA301", call)
		elseif
			target.kind == "Member"
			and target.name == "remove"
			and globalName(target.object, changed) == "table"
			and inRepeatingLoop(call)
		then
			emit("RA103", call)
		end
		if isInstanceNew(call, changed) then
			local parent = call.args[2]
			if #call.args == 2 and not (parent.kind == "Constant" and parent.value == "nil") and configuredLater(call) then
				emit("RA104", call)
			end
			local class = resolve(call.args[1])
			if class.kind == "String" and OLD_CLASSES[class.value] then
				emit("RA309", call, { subject = class.value })
			end
		end
	end
	return scores
end

return Rules
