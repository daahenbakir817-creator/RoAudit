"""The local app: uploads, protection against other websites, and closing down."""

import http.client
import json
import re
import tempfile
import threading
import time
import unittest
from pathlib import Path

from roaudit import app as module
from roaudit.app import App, unpack

ROOT = Path(__file__).resolve().parents[1]


def pack(name, files):
    header = json.dumps({"name": name, "files": [{"path": p, "size": len(d)} for p, d in files]}).encode()
    return len(header).to_bytes(4, "big") + header + b"".join(data for _, data in files)


class AppTests(unittest.TestCase):
    def start(self, target=None):
        app = App(target)
        thread = threading.Thread(target=app.run, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(app.stop)
        return app, thread

    def ask(self, app, method, path, body=None, **headers):
        connection = http.client.HTTPConnection("127.0.0.1", app.port, timeout=10)
        self.addCleanup(connection.close)
        connection.request(method, path, body, headers)
        response = connection.getresponse()
        return response, response.read()

    def test_page_and_example(self):
        app, _ = self.start()
        response, body = self.ask(app, "GET", f"/{app.token}/")
        self.assertEqual(response.status, 200)
        self.assertNotIn(b"{{", body)
        self.assertNotRegex(body.decode(), r'(src|href)="https?:')
        policy = response.getheader("Content-Security-Policy")
        self.assertIn("default-src 'none'", policy)
        self.assertRegex(policy, "script-src 'sha256-")
        response, example = self.ask(app, "GET", f"/{app.token}/example")
        response, body = self.ask(
            app, "POST", f"/{app.token}/scan", pack("x", [("example.rbxlx", example)])
        )
        answer = json.loads(body)
        self.assertEqual(response.status, 200)
        self.assertIn("16 problems · 3 suggestions", answer["summary"])
        self.assertIn("<title>Project report", answer["html"])
        # Code lines are shown on screen and left out of the saved file.
        self.assertIn("InvokeClient(player) then", answer["html"])
        response, saved = self.ask(app, "GET", f"/{app.token}/report")
        self.assertIn(b"<title>Project report", saved)
        self.assertNotIn(b"InvokeClient(player) then", saved)

    def test_folder_upload(self):
        app, _ = self.start()
        files = [
            ("app/Page.luau", b"return game.ServerStorage.Items"),
            ("default.project.json", b'{"tree": {"StarterGui": {"$path": "app"}}}'),
        ]
        response, body = self.ask(app, "POST", f"/{app.token}/scan", pack("Game", files))
        self.assertIn("1 problem ", json.loads(body)["summary"])
        self.assertIn("default.project.json", json.loads(body)["notes"][0])

    def test_problems_are_explained(self):
        app, _ = self.start()
        for data in (
            pack("a", [("a.rbxl", b"nonsense")]),
            pack("a", [("a.txt", b"x")])[:-1],
            b"",
            b"\0\0\0\2{}",
        ):
            response, body = self.ask(app, "POST", f"/{app.token}/scan", data)
            self.assertEqual(response.status, 422)
            self.assertRegex(json.loads(body)["error"], "^[A-Z]")
        response, _ = self.ask(app, "POST", f"/{app.token}/rescan")
        self.assertEqual(response.status, 422)

    def test_other_websites_cannot_use_it(self):
        app, _ = self.start()
        good = f"/{app.token}/"
        cases = [
            ("/", {}),
            ("/wrong/", {}),
            (good, {"Host": "evil.example"}),
            (good, {"Host": f"evil.example:{app.port}"}),
            (good, {"Origin": "https://evil.example"}),
        ]
        for path, headers in cases:
            for method in ("GET", "POST"):
                with self.subTest(path=path, headers=headers, method=method):
                    response, body = self.ask(app, method, path, **headers)
                    self.assertEqual(response.status, 404)
                    self.assertNotIn(app.token.encode(), body)
        self.assertEqual(app.server.server_address[0], "127.0.0.1")

    def test_started_with_a_file_can_scan_it_again(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a.luau"
            path.write_text("wait()", "utf-8")
            app, _ = self.start(path)
            _, body = self.ask(app, "GET", f"/{app.token}/")
            self.assertIn(b'{"target": "a.luau"}', body)
            _, body = self.ask(app, "POST", f"/{app.token}/rescan")
            self.assertIn("1 suggestion", json.loads(body)["summary"])
            path.write_text("task.wait()", "utf-8")
            _, body = self.ask(app, "POST", f"/{app.token}/rescan")
            self.assertIn("0 suggestions", json.loads(body)["summary"])

    def test_closes_after_the_page_closes(self):
        app, thread = self.start()
        original = module.GOODBYE
        module.GOODBYE = 0.1
        self.addCleanup(setattr, module, "GOODBYE", original)
        self.ask(app, "POST", f"/{app.token}/bye")
        thread.join(5)
        self.assertFalse(thread.is_alive())

    def test_a_reload_keeps_it_open(self):
        app, thread = self.start()
        original = module.GOODBYE
        module.GOODBYE = 1
        self.addCleanup(setattr, module, "GOODBYE", original)
        self.ask(app, "POST", f"/{app.token}/bye")
        self.ask(app, "GET", f"/{app.token}/")
        time.sleep(1.6)
        self.assertTrue(thread.is_alive())

    def test_two_pages_and_malformed_requests(self):
        app, thread = self.start()
        original = module.GOODBYE
        module.GOODBYE = 0.2
        self.addCleanup(setattr, module, "GOODBYE", original)
        for page in (b"one", b"two"):
            self.ask(app, "POST", f"/{app.token}/alive", page)
        self.ask(app, "POST", f"/{app.token}/bye", b"one")
        time.sleep(1.2)
        self.assertTrue(thread.is_alive())
        for path in ("foo", "*", "/"):
            response, _ = self.ask(app, "GET", path)
            self.assertEqual(response.status, 404)
        response, _ = self.ask(app, "GET", f"/{app.token}")
        self.assertEqual(response.getheader("Location"), f"/{app.token}/")
        response, _ = self.ask(app, "POST", f"/{app.token}/scan", b"", **{"Content-Length": "abc"})
        self.assertEqual(response.status, 413)
        self.ask(app, "POST", f"/{app.token}/bye", b"two")
        thread.join(5)
        self.assertFalse(thread.is_alive())

    def test_file_name_cannot_change_the_page(self):
        html, _ = module.page(Path("{{script}}<b>.rbxl"))
        self.assertIn('{"target": "{{script}}\\u003cb>.rbxl"}', html)

    def test_unpack(self):
        self.assertEqual(
            unpack(pack("n", [("a\\b.lua", b"1"), ("c", b"")])), ("n", {"a/b.lua": b"1", "c": b""})
        )
        with self.assertRaises(ValueError):
            unpack(pack("n", [("a", b"1")]) + b"extra")

    def test_script_has_no_external_addresses(self):
        text = (ROOT / "src/roaudit/assets/app.js").read_text("utf-8")
        self.assertEqual(re.findall(r"https?://", text), [])
