"""Offline checks for the public page format and the explicit publication CLI."""
import base64
from datetime import datetime, timezone
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile
import unittest


TOOL = Path(__file__).resolve().parents[1] / "tools" / "health.py"
API = runpy.run_path(str(TOOL))
TARGET = "a" * 40
BASE = "b" * 40
SECRET = "PRIVATE_FIXTURE_257"
IDS = {"rules", "atlas.board.py", "atlas.monitor.py"} | {
    f"{client}.{skill}" for client in ("codex", "antigravity", "dsh")
    for skill in ("project-management", "harness-dispatch")
}


def fixture():
    # An input file can claim a successful check. Only the trusted API supplies it.
    return {"target": TARGET, "demo": True, "health": "running", "checkedAt": SECRET,
            "generatedAt": SECRET, "device": SECRET, "items": [
                {"id": "rules", "base": BASE, "status": "upgrade", "evidence": "match",
                 "reason": f"</script><script>{SECRET}</script>", "next": SECRET},
                {"id": "atlas.board.py", "base": None, "status": "unknown",
                 "path": f"/{SECRET}/board.py", "fingerprint": SECRET}]}


def instant(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.csp = []
        self.blocks = {"script": [], "style": []}
        self.forbidden = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        props = dict(attrs)
        if tag == "meta":
            directive = props.get("http-equiv", "").lower()
            if directive == "content-security-policy":
                self.csp.append(props["content"])
            if directive == "refresh":
                self.forbidden.append(tag)
        if tag in ("iframe", "object", "embed", "form", "base", "link"):
            self.forbidden.append(tag)
        for key, value in attrs:
            if key.startswith("on") or key in ("src", "srcset", "action", "poster"):
                self.forbidden.append(key)
            if key == "href" and not (value or "").startswith("#"):
                self.forbidden.append(key)

    def handle_data(self, data):
        if self.lasttag in self.blocks and data.strip():
            self.blocks[self.lasttag].append(data)

    def handle_endtag(self, tag):
        self.lasttag = None


class HealthTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / SECRET
        self.root.mkdir()
        self.output = self.root / "index.html"
        self.report = self.root / "input.json"
        self.report.write_text(json.dumps(fixture()), encoding="utf-8")

    def cli(self, *args, reject=False):
        before = {p: p.read_bytes() for p in self.root.iterdir() if p.is_file()}
        result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", TOOL, *args],
                                cwd=self.root, capture_output=True, encoding="utf-8", timeout=15)
        messages = result.stdout + result.stderr
        self.assertNotIn(SECRET, messages)
        self.assertNotIn("Traceback", messages)
        self.assertEqual(result.returncode, 2 if reject else 0, messages)
        if reject:
            self.assertEqual(before, {p: p.read_bytes() for p in self.root.iterdir() if p.is_file()})
        self.assertEqual(self.report.read_bytes(), before[self.report])

    def inspect_page(self, html):
        self.assertNotIn(SECRET, html)
        page = Page(html)
        self.assertFalse(page.forbidden)
        self.assertEqual(len(page.csp), 1)
        policy = dict(part.strip().split(None, 1) for part in page.csp[0].split(";") if part.strip())
        for rule in ("default-src", "base-uri", "form-action"):
            self.assertEqual(policy[rule], "'none'")
        self.assertEqual(policy.get("connect-src", "'none'"), "'none'")
        for name, blocks in page.blocks.items():
            self.assertEqual(len(blocks), 1)
            digest = hashlib.sha256(blocks[0].encode()).digest()
            self.assertEqual(policy[name + "-src"], "'sha256-" + base64.b64encode(digest).decode() + "'")
        self.assertNotRegex(page.blocks["style"][0], r"@import|url\(\s*['\"]?(?:https?:)?//")
        script = page.blocks["script"][0]
        self.assertNotRegex(script, r"\b(fetch|XMLHttpRequest|WebSocket|EventSource|sendBeacon)\s*\(")
        match = re.search(r"\bconst\s+data\s*=\s*", script)
        self.assertIsNotNone(match)
        data, end = json.JSONDecoder().raw_decode(script, match.end())
        self.assertTrue(script[end:].lstrip().startswith(";"))
        self.assertEqual(set(data), {"demo", "target", "checkedAt", "generatedAt", "health", "items"})
        self.assertIsNotNone(instant(data["generatedAt"]).utcoffset())
        for row in data["items"]:
            self.assertEqual(set(row), {"id", "base", "status", "evidence"})
        return data

    def test_demo_offline_page_covers_all_components(self):
        self.cli("--demo", "--output", self.output)
        data = self.inspect_page(self.output.read_bytes().decode())
        self.assertIs(data["demo"], True)
        self.assertEqual(data["health"], "running")
        rows = data["items"]
        self.assertEqual(len(rows), 9)
        self.assertEqual({row["id"] for row in rows}, IDS)
        self.assertEqual({row["status"] for row in rows},
                         {"same", "upgrade", "custom", "conflict", "unknown", "missing"})
        self.assertEqual({row["evidence"] for row in rows}, {"match", "changed", "none"})

    def test_report_cannot_supply_trusted_health_evidence_or_paths(self):
        self.cli("--report", self.report, "--output", self.output)
        data = self.inspect_page(self.output.read_bytes().decode())
        self.assertIs(data["demo"], False)
        self.assertEqual(data["target"], TARGET)
        self.assertEqual(data["health"], "unknown")
        self.assertIsNone(data["checkedAt"])
        self.assertCountEqual(data["items"], [
            {"id": "rules", "status": "upgrade", "base": BASE, "evidence": "none"},
            {"id": "atlas.board.py", "status": "unknown", "base": None, "evidence": "none"}])

    def test_api_preserves_trusted_check_and_does_not_infer_version_status(self):
        checked = datetime(2025, 4, 3, 2, 1, tzinfo=timezone.utc)
        for status in ("running", "paused", "unreachable", "unknown"):
            html = API["render"](fixture(), health=status, checked_at=checked,
                                 evidence={"rules": "changed", "atlas.board.py": "match"})
            data = self.inspect_page(html)
            self.assertEqual(data["health"], status)
            self.assertEqual(instant(data["checkedAt"]), checked)
            self.assertEqual({row["id"]: (row["status"], row["evidence"]) for row in data["items"]},
                             {"rules": ("upgrade", "changed"), "atlas.board.py": ("unknown", "match")})

    def test_reject_invalid_api_metadata(self):
        for params in ({"health": SECRET}, {"evidence": {"rules": SECRET}},
                       {"evidence": {SECRET: "match"}}, {"checked_at": datetime(2025, 1, 1)}):
            with self.subTest(field=next(iter(params))), self.assertRaises(ValueError):
                API["render"](fixture(), **params)

    def test_reject_malformed_private_and_duplicate_fields(self):
        report = fixture()
        row = report["items"][0]
        bad = [b"\xff", b"{", b"[]", json.dumps(dict(report, target=SECRET)).encode(),
               json.dumps(dict(report, items=[row, row])).encode(),
               json.dumps(report).replace('"status":', '"status":"same","status":', 1).encode()]
        for field in ("id", "base", "status"):
            bad.append(json.dumps(dict(report, items=[dict(row, **{field: SECRET})])).encode())
        for payload in bad:
            self.report.write_bytes(payload)
            self.cli("--report", self.report, "--output", self.output, reject=True)

    def test_reject_bad_arguments_and_implicit_writes(self):
        out = ("--output", self.output)
        missing = self.root / "absent"
        for args in (out, ("--demo",), ("--demo", "--report", self.report, *out),
                     ("--demo", "--demo", *out), ("--demo", *out, *out),
                     ("--demo", "--output", missing / "index.html"),
                     ("--demo", "--output", self.root / "other.html"),
                     ("--report", self.report, "--report", self.report, *out),
                     ("--demo", "--apply", SECRET, *out)):
            self.cli(*args, reject=True)
        self.assertFalse(missing.exists())

    def test_only_explicit_replacement_of_an_intact_page(self):
        API["publish"](self.output, API["render"](fixture()))
        args = ("--demo", "--output", self.output)
        self.cli(*args, reject=True)
        self.cli(*args, "--replace")
        self.assertTrue(self.inspect_page(self.output.read_bytes().decode())["demo"])
        original = self.output.read_bytes()
        for payload in (original.replace(b"<title>", b"<title>edited", 1) if b"<title>" in original
                        else b"edited" + original, b"<html>unrelated</html>"):
            self.output.write_bytes(payload)
            self.cli(*args, "--replace", reject=True)

    def test_reject_hard_linked_input_and_output(self):
        try:
            os.link(self.report, self.root / "copy.json")
        except OSError:
            self.skipTest("Hard links unavailable")
        self.cli("--report", self.report, "--output", self.output, reject=True)
        self.cli("--demo", "--output", self.output)
        os.link(self.output, self.root / "copy.html")
        self.cli("--demo", "--output", self.output, "--replace", reject=True)

    def test_reject_linked_parent(self):
        alias = self.root.parent / "alias"
        try:
            if sys.platform == "win32":
                from _winapi import CreateJunction
                CreateJunction(str(self.root), str(alias))
            else:
                alias.symlink_to(self.root, target_is_directory=True)
        except (ImportError, OSError):
            self.skipTest("Directory links unavailable")
        self.cli("--demo", "--output", alias / "index.html", reject=True)
        self.cli("--report", alias / "input.json", "--output", self.output, reject=True)


if __name__ == "__main__":
    unittest.main()
