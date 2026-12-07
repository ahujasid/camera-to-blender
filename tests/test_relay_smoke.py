"""Static smoke test for relay_server.py: no network, no server, stdlib only.

Third-party packages are never imported, so this runs on a bare interpreter."""
import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

ROUTES = {
    ("websocket", "/ws"), ("post", "/relay"), ("post", "/isolate"),
    ("post", "/generate3d"), ("get", "/generate3d/{task_id}/stream"),
    ("get", "/health"), ("get", "/proxy-model"), ("get", "/connection-info"),
}
CONSTANTS = ("TRIPO_API_KEY", "GEMINI_API_KEY", "TRIPO_BASE_URL")
PACKAGES = ("fastapi", "uvicorn", "websockets", "httpx", "python-dotenv")
ENV_KEYS = {"TRIPO_API_KEY", "GEMINI_API_KEY", "PORT"}


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def blocks(name):
    """Non-empty, non-comment lines of a text file, stripped."""
    return [l.strip() for l in read(name).splitlines()
            if l.strip() and not l.strip().startswith("#")]


def decorators(tree):
    """(method, path) for every @app.<method>("path") decorator."""
    return {
        (d.func.attr, d.args[0].value)
        for node in ast.walk(tree)
        for d in getattr(node, "decorator_list", [])
        if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)
        and isinstance(d.func.value, ast.Name) and d.func.value.id == "app"
        and d.args and isinstance(d.args[0], ast.Constant)
    }


def constants(tree):
    """Top-level NAME = <literal> assignments, unresolved values become None."""
    out = {}
    for node in tree.body:
        for target in getattr(node, "targets", []) if isinstance(node, ast.Assign) else []:
            if isinstance(target, ast.Name):
                try:
                    out[target.id] = ast.literal_eval(node.value)
                except (ValueError, SyntaxError):
                    out[target.id] = None
    return out


class RelayServerTest(unittest.TestCase):
    tree = ast.parse(read("relay_server.py"), filename="relay_server.py")

    def test_source_and_constants(self):
        self.assertGreater(len(self.tree.body), 0)
        found = constants(self.tree)
        for name in CONSTANTS:
            self.assertIn(name, found, f"{name} not defined at module level")
        self.assertEqual(found["TRIPO_BASE_URL"], "https://api.tripo3d.ai/v2/openapi")

    def test_routes_declared(self):
        self.assertEqual(ROUTES - decorators(self.tree), set(), "routes disappeared")

    def test_webapp_mounted(self):
        mounted = any(
            isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "mount"
            for node in ast.walk(self.tree)
        )
        self.assertTrue(mounted, "webapp is no longer mounted")

    def test_requirements_pinned(self):
        lines = blocks("requirements.txt")
        self.assertTrue(lines, "requirements.txt is empty")
        for line in lines:
            self.assertRegex(line, r"^[A-Za-z0-9_.\-]+(\[[^\]]+\])?==[0-9][^ ]*$")

    def test_core_packages_listed(self):
        text = read("requirements.txt").lower()
        self.assertEqual([p for p in PACKAGES if p not in text], [])

    def test_env_keys_documented_in_readme(self):
        env = {line.split("=", 1)[0].strip() for line in blocks(".env.example")}
        self.assertEqual(env, ENV_KEYS)
        settings = read("README.md").split("## Settings", 1)[1].split("\n## ", 1)[0]
        documented = set(re.findall(r"^\|\s*`([A-Z_]+)`", settings, re.MULTILINE))
        self.assertEqual(env, documented, ".env.example and README Settings disagree")

    def test_no_secrets_committed(self):
        for name in (".env.example", "README.md"):
            for needle in ("AIza", "tsk_"):
                self.assertNotIn(needle, read(name), f"possible secret in {name}")
