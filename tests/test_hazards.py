"""Hidden code and saves that can overwrite progress. All snippets are original."""

import unittest

from roaudit import hazards, roblox, rules
from roaudit.syntax import parse

STORE = 'local store = game:GetService("DataStoreService"):GetDataStore("A")\nlocal cache = {}\n'
LOAD = "local ok, data = pcall(function() return store:GetAsync(player.UserId) end)\n"
SAVE = (
    "local function save(player) pcall(function() store:SetAsync(player.UserId, cache[player]) end) end\n"
)


def found(code):
    chunk = parse(code)
    hits = roblox.analyze(chunk, rules.changed_globals(chunk))
    return sorted(rid for rid, node, _ in hits if rid in hazards.RULES)


def loader(body, save=SAVE):
    return STORE + f"local function load(player)\n{LOAD}{body}\nend\n{save}"


class SaveTests(unittest.TestCase):
    def expect(self, expected, *sources):
        for source in sources:
            with self.subTest(source=source):
                self.assertEqual(found(source), expected)

    def test_starting_values_after_a_failed_load(self):
        checked = "local function save(player) local d = cache[player] if not d then return end "
        checked += "store:SetAsync(player.UserId, d) end"
        self.expect(
            ["RA310"],
            loader("cache[player] = data or {}"),
            loader("cache[player] = ok and data or {}"),
            loader("if ok and data then cache[player] = data else cache[player] = {} end"),
            loader("if not ok then warn(data) end cache[player] = data or {}"),
            loader("if not ok then data = {} end cache[player] = data"),
            loader("if not ok then warn(data) return end coins.Value = data"),
            loader("if ok then coins.Value = data end"),
            loader("cache[player] = ok and data or {}", checked),
            loader(
                "cache[player] = {}",
                "function M.save(player) if not store then return end store:SetAsync(1, 2) end",
            ),
            loader("cache[player] = data or {}", "store:UpdateAsync(1, function() return cache[1] end)"),
            STORE
            + "local _, data = pcall(store.GetAsync, store, 1) cache[1] = data or 0 store:SetAsync(1, cache[1])",
        )

    def test_failed_load_is_handled(self):
        guard = "local function save(player) local d = cache[player] if not d then return end "
        guard += "store:SetAsync(player.UserId, d) end"
        self.expect(
            [],
            loader('if not ok then player:Kick("Try again") return end cache[player] = data or {}'),
            loader("if not ok then failed[player] = true end cache[player] = data or {}"),
            loader("if not ok then error(data) end cache[player] = data"),
            loader("cache[player] = data or {} loaded[player] = ok"),
            loader("if ok then cache[player] = data loaded[player] = true end"),
            loader('if ok then player:SetAttribute("Loaded", true) end'),
            loader("return ok, data"),
            loader("if not ok then return nil end cache[player] = data"),
            loader("if ok then cache[player] = data or {} end", guard),
            loader("if not ok then warn(data) return end cache[player] = data or {}", guard),
            loader("cache[player] = data or {}", 'local function save(player) if player:GetAttribute("Bad") then '
                   "return end store:SetAsync(1, 2) end"),
            loader("cache[player] = data", "store:UpdateAsync(1, function(old) return merge(old) end)"),
            loader("cache[player] = data", "other:SetAsync(1, 2)"),
            loader("cache[player] = data", ""),
            STORE + "for try = 1, 5 do " + LOAD.replace("player.UserId", "1") + "if ok then break end end\n" + SAVE,
            "local ok, page = pcall(function() return http:GetAsync(url) end) cache:SetAsync(1, page)",
        )  # fmt: skip


class HiddenCodeTests(unittest.TestCase):
    def expect(self, expected, *sources):
        for source in sources:
            with self.subTest(source=source[:120]):
                self.assertEqual(found(source), expected)

    def test_tricks(self):
        self.expect(
            ["RA502"],
            "weld()" + " " * 400 + "steal()",
            "weld()\n" + "\t" * 200 + "steal()",
            "local name = string.reverse('eriuqer')",
            r'local name = "\114\101\113\117\105\114\101"',
            "getfenv()[name](id)",
            "local env = getfenv() env.require(id)",
            "local angle = 350.5 + 1000 require(angle)",
        )
        self.expect(["RA502"] * 3, "weld()" + " " * 400 + 'getfenv()[string.reverse("eriuqer")](1)')

    def test_loading_an_asset(self):
        self.expect(["RA503"], "require(1234567)", "local id = 1234567 local M = require(id)")

    def test_ordinary_code(self):
        self.expect(
            [],
            "require(script.Module) require('./Other') require(modules[1])",
            "getfenv().client = nil local env = getfenv(1) env.x = 1 setfenv(f, getfenv())",
            "local getfenv = custom getfenv()[name]()",
            "local text = [[" + " " * 400 + "x]]",
            "-- note" + " " * 400 + "still a comment",
            "run()" + " " * 400,
            "local text = 'require' print('loadstring')",
            "local a = 5 + 6 print(a)",
        )


if __name__ == "__main__":
    unittest.main()
