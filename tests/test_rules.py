"""Original regression fixtures for the file-local rules."""

import unittest

from roaudit.rules import RULES, analyze, complexity
from roaudit.syntax import nodes as n
from roaudit.syntax import parse

RUN = 'local run = game:GetService("RunService")\n'


def frame(code, event="Heartbeat"):
    return RUN + f"run.{event}:Connect(function()\n{code}\nend)"


def ids(code, limit=15):
    results = sorted(analyze(parse(code), limit), key=lambda pair: pair[1].offset)
    return [rid for rid, node in results]


class CatalogTests(unittest.TestCase):
    def test_metadata_contract(self):
        fields = (
            "name description severity confidence explanation fix before after limitation category effort"
        ).split()
        for rid, rule in RULES.items():
            with self.subTest(rule=rid):
                self.assertRegex(rid, "^RA[0-9]{3}$")
                for field in fields:
                    self.assertTrue(rule[field].strip(), field)
                self.assertIn(rule["confidence"], {"high", "medium", "low"})
                self.assertIn(rule["severity"], {"error", "warning", "info"})
                self.assertIn(rule["effort"], {"small", "medium", "large"})

    def test_all_remediations_parse_and_remove_target(self):
        for rid, rule in RULES.items():
            if rid == "RA401":
                continue  # Requires multiple files and the project resolver.
            with self.subTest(rule=rid):
                limit = 2 if rid == "RA302" else 15
                self.assertEqual(set(ids(RUN + rule["before"], limit)), {rid})
                self.assertEqual(ids(RUN + rule["after"], limit), [])

    def test_strings_comments_and_type_expressions_are_inert(self):
        code = """
            -- wait()
            local source = [=[{k=1,k=2}]=]
            --[[ game.RunService.PreRender:Connect(function() task.wait() end) ]]
            local s = "spawn(run)"
            type T = typeof(delay(1, f))
        """
        self.assertEqual(ids(code), [])


class FrameTests(unittest.TestCase):
    def test_ra101_service_event_and_callback_aliases(self):
        code = (
            RUN
            + """
            local alias = run
            local signal = alias.PreSimulation
            local function draw()
                consume(workspace:GetDescendants())
            end
            local handler = draw
            signal:ConnectParallel(handler)
            run.PostSimulation:Connect(draw)
        """
        )
        [(rid, node)] = analyze(parse(code))
        self.assertEqual((rid, node.line, node.column), ("RA101", 6, 25))

    def test_ra101_supported_signals(self):
        for event in (
            "PreRender",
            "RenderStepped",
            "PreSimulation",
            "Stepped",
            "PostSimulation",
            "Heartbeat",
            "PreAnimation",
        ):
            with self.subTest(event=event):
                self.assertEqual(ids(frame("root:GetDescendants()", event)), ["RA101"])

    def test_ra101_unproven_or_non_repeating_registration(self):
        callback = "function() workspace:GetDescendants() end"
        for prefix in (
            "fake.Heartbeat:Connect",
            "run.Heartbeat:Once",
            "run.SomeEvent:Connect",
            "run = fake run.Heartbeat:Connect",
            "local game = fake game.RunService.Heartbeat:Connect",
            'game:GetService("Other").Heartbeat:Connect',
            "local function f() end f = proxy run.Heartbeat:Connect",
        ):
            with self.subTest(prefix=prefix):
                arg = "f" if prefix.startswith("local function f") else callback
                self.assertEqual(ids(RUN + prefix + "(" + arg + ")"), [])

    def test_ra101_reassigned_callback(self):
        code = (
            RUN
            + """
            local function step() root:GetDescendants() end
            step = another
            run.Heartbeat:Connect(step)
        """
        )
        self.assertEqual(ids(code), [])

    def test_ra102_render_binding(self):
        code = 'game.RunService:BindToRenderStep("test", 42, function() Instance.new("Part") end)'
        self.assertEqual(ids(code), ["RA102"])
        self.assertEqual(ids("local Instance = fake\n" + code), [])
        self.assertEqual(ids(code.replace("game.RunService", "renderer")), [])

    def test_ra102_setup_or_nested_function(self):
        self.assertEqual(ids('local p = Instance.new("Part")\n' + frame("draw(p)")), [])
        self.assertEqual(ids(frame('task.defer(function() Instance.new("Part") end)')), [])

    def test_ra201_ignores_saved_connections(self):
        self.assertEqual(ids(frame("button.Activated:Connect(selectItem)")), ["RA201"])
        self.assertEqual(ids(frame("signal:ConnectParallel(fn)")), ["RA201"])
        self.assertEqual(ids(frame("local conn = signal:Connect(fn)")), ["RA201"])
        self.assertEqual(ids(frame("local conn = signal:Connect(fn) keep(conn)")), [])
        self.assertEqual(ids(frame("bag:Add(signal:Connect(fn))")), [])
        self.assertEqual(ids(frame("signal:Once(fn)")), [])
        self.assertEqual(ids("signal:Connect(fn)"), [])

    def test_ra304_render_only_and_task_shadowing(self):
        code = 'task.wait()\nroot:WaitForChild("Label")'
        self.assertEqual(ids(frame(code, "RenderStepped")), ["RA304", "RA304"])
        self.assertEqual(ids(frame(code)), [])
        self.assertEqual(ids(frame("local task = fake task.wait()", "PreRender")), [])
        self.assertEqual(ids(frame("task.defer(function() task.wait() end)", "PreRender")), [])

    def test_ra304_render_and_heartbeat_shared_callback(self):
        code = (
            RUN
            + """
            local function step() task.wait() end
            run.PreRender:Connect(step)
            run.Heartbeat:Connect(step)
        """
        )
        self.assertEqual(ids(code), ["RA304"])

    def test_deep_method_chains(self):
        code = frame("object" + ":child()" * 2000 + ":GetDescendants()")
        self.assertEqual(ids(code), ["RA101"])


class LocalRuleTests(unittest.TestCase):
    def test_ra103_queues_in_loop_bodies_and_conditions(self):
        for code in (
            "local q = {} while #q > 0 do table.remove(q, 1) end",
            "while table.remove(q, 1) do step() end",
            "repeat table.remove(q, 1) until done",
            "for i = 1, n do table.remove(q, (1)) end",
            "for _, item in values do table.remove(q, 1) end",
        ):
            with self.subTest(code=code):
                self.assertEqual(ids(code), ["RA103"])

    def test_ra103_excludes_one_off_work_and_other_tables(self):
        for code in (
            "table.remove(q, 1)",
            "for i = 1, table.remove(q, 1) do step() end",
            "for _, v in table.remove(q, 1) do step() end",
            "while a do table.remove(q) end",
            "while a do table.remove(q, 2) end",
            "while a do local q = build() table.remove(q, 1) end",
            "for _, q in queues do table.remove(q, 1) end",
            "local table = fake while a do table.remove(q, 1) end",
            "while a do connect(function() table.remove(q, 1) end) end",
        ):
            with self.subTest(code=code):
                self.assertEqual(ids(code), [])

    def test_ra301_uses_lexical_scope(self):
        code = "wait()\ndo local wait = f wait() end\nfunction f(delay) delay() end\nspawn(g)"
        self.assertEqual(ids(code), ["RA301", "RA301"])
        self.assertEqual(ids("delay(1, f)\ntask.wait()\nservice:spawn()"), ["RA301"])
        self.assertEqual(ids("local function spawn() end spawn()"), [])
        self.assertEqual(ids("function wait() end wait()"), [])
        self.assertEqual(ids("delay = f delay(1, f)"), [])
        self.assertEqual(ids("local text = `elapsed {wait()}`"), ["RA301"])

    def test_ra302_counts_decisions_and_excludes_nested_functions(self):
        source = """
            local function run(a, b)
                if a and b then x() elseif a then y() else z() end
                for i = 1, 2 do x() end
                while a or b do break end
                repeat step() until b
                local function inner() if c then return 42 end end
                return if a then 1 elseif b then 2 else 3
            end
        """
        self.assertEqual([complexity(f) for f in parse(source).all(n.Function)], [10, 2])
        self.assertEqual(ids(source, 10), [])
        self.assertEqual(ids(source, 9), ["RA302"])
        self.assertEqual(ids(source, 1), ["RA302", "RA302"])

    def test_ra303_typed_keys_and_nested_tables(self):
        code = 'return {x = 1, ["x"] = 2, ["1"] = 3, [1] = 4, [true] = 5, nested = {x = 1}}'
        [(rid, node)] = analyze(parse(code))
        self.assertEqual((rid, node.column), ("RA303", code.index('["x"]') + 1))
        self.assertEqual(ids("return {[1]=2,[1]=3,[false]=2,[false]=3}"), ["RA303", "RA303"])
        self.assertEqual(ids("return {x=1, X=2, [x]=1, [1]=3, true}"), [])
        self.assertEqual(ids(r'return {["\233"]=1, ["é"]=2}'), [])

    def test_ra305_dereferences_timed_result(self):
        for code in (
            'root:WaitForChild("Marker", 2):Destroy()',
            'local name = (root:WaitForChild("Marker", 1.5)).Name',
            'local value = root:WaitForChild(key, 0)["Name"]',
        ):
            with self.subTest(code=code):
                self.assertEqual(ids(code), ["RA305"])

    def test_ra305_guarded_or_unbounded_wait(self):
        for code in (
            'local marker = root:WaitForChild("Marker", 2) if marker then marker:Destroy() end',
            'root:WaitForChild("Marker"):Destroy()',
            'root:WaitForChild("Marker", timeout):Destroy()',
            'assert(root:WaitForChild("Marker", 2)):Destroy()',
            'local v = map[root:WaitForChild("Marker", 2)]',
            'local v = (root:WaitForChild("Marker", 2) or fallback).Name',
        ):
            with self.subTest(code=code):
                self.assertEqual(ids(code), [])
