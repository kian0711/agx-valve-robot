"""Real Studio handler and fragments. Never construct a ROS node or read login data."""
import ast
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

from test_camera_http import Host, PKG, ROOT, TREE, TREE_AST, make_node

PREFIX = "/studio/display-v1/"
FIELDS = [("Host", "studio.example"), ("Origin", "https://studio.example"),
          ("Sec-Fetch-Site", "same-origin"), ("Cookie", "test=viewer")]


def asset(name, package="agx_studio_web"):
    path = PKG.parent / package / "static" / name
    if TREE == "work":
        return path.read_bytes().decode()
    ref = "" if TREE == "index" else TREE
    return subprocess.check_output(["git", "show", ref + ":" + str(path.relative_to(ROOT))],
                                   cwd=ROOT).decode()


def build(enabled=False):
    # Use the real split and markup with device-dependent pose loaders omitted.
    with patch("agx_studio_common.static_resources.static_text", asset):
        from agx_studio_common.web_security import WebSecurity
        from agx_studio_web.console_theme import APP_STYLE, app_header
        from agx_studio_web import arm_camera_panel, studio_display_v1
    env = Host._handler.__globals__
    split = next(n for n in TREE_AST.body if getattr(n, "name", "") == "split_arm_panel")
    exec(compile(ast.Module([split], []), "<studio>", "exec"), env)
    head, controls, script = env["split_arm_panel"](asset("arm_ui-1.html"))
    env.update(INDEX_HTML=asset("web_camera_valve-1.html"), APP_STYLE=APP_STYLE,
               app_header=app_header, ARM_HEADER_HTML=head, ARM_CONTROL_HTML=controls,
               ARM_SCRIPT_HTML=script, PHOTO_HTML=asset("photo_ui-1.html"),
               XYZ_HTML=asset("xyz_ui-1.html"), HAND_EYE_CORRECTION_HTML=asset("web_camera_valve-2.html"))
    node = make_node(False)
    node.arm = NS(effector_type="fixture")
    security = node.security = WebSecurity.__new__(WebSecurity)
    security.allowed_origins = security.public_origins = ("https://studio.example",)
    security.mode = NS(mode="normal")
    security.control_port = 8083
    security.require_login = True
    security.authenticate = Mock(side_effect=AssertionError("legacy login renewal"))
    node.lookup = Mock(side_effect=lambda headers: headers.get("Cookie") == "test=viewer")
    if enabled:
        cls = next(n for n in TREE_AST.body if getattr(n, "name", "") == "ValveWebNode")
        init = next(n for n in cls.body if getattr(n, "name", "") == "__init__")
        setup = next(n for n in init.body if isinstance(n, ast.If)
                     and ast.unparse(n.test) == "display_v1 is True")
        exec(compile(ast.Module([setup], []), "<setup>", "exec"),
             dict(self=node, display_v1=True, display_login=node.lookup))
    node.handler = node._handler()
    return node


def get(node, path, fields=FIELDS):
    handler = node.handler.__new__(node.handler)
    lines = ["GET " + path + " HTTP/1.1", *(f"{k}: {v}" for k, v in fields), "Connection: close", "", ""]
    handler.rfile = BytesIO("\r\n".join(lines).encode())
    handler.wfile = BytesIO()
    handler.client_address = ("local", 0)
    handler.connection = NS(gettimeout=lambda: None, settimeout=lambda _: None)
    handler.handle_one_request()
    head, body = handler.wfile.getvalue().split(b"\r\n\r\n", 1)
    first, *headers = head.decode("ascii").split("\r\n")
    return int(first.split()[1]), dict(line.split(": ", 1) for line in headers), body


def modules(node):
    page = get(node, "/studio")[2].decode()
    entry, = re.findall(r"import { mountStudioDisplay } from '([^']+)'", page)
    todo, sources = [entry], {}
    while todo:
        url = todo.pop()
        if url in sources:
            continue
        status, headers, data = get(node, url)
        assert status == 200 and headers["Content-Type"] == "text/javascript; charset=utf-8"
        assert headers["X-Content-Type-Options"] == "nosniff" and headers["Cache-Control"] == "no-store"
        assert int(headers["Content-Length"]) == len(data) and "Set-Cookie" not in headers
        sources[url] = data.decode()
        todo.extend(PREFIX + name for name in re.findall(r"from '\./([\w.]+)'", sources[url]))
    return dict(entry=entry, sources=sources)


def digest():
    data = get(build(), "/studio")[2]
    print("disabled", len(data), hashlib.sha256(data).hexdigest())


class Studio(unittest.TestCase):
    def test_default_and_additive_page(self):
        from inspect import signature
        self.assertIs(signature(Host.__init__).parameters["display_v1"].default, False)
        old = build()
        original = get(old, "/studio")[2]
        self.assertNotIn(b"studio-display-v1", original)
        self.assertEqual(get(old, PREFIX + "state_v1.mjs")[0], 404)
        node = build(True)
        from agx_studio_web.studio_display_v1 import _SECTION
        actual = get(node, "/studio")[2]
        self.assertEqual(actual.count(_SECTION), 1)
        self.assertEqual(actual.replace(_SECTION, b""), original)
        self.assertEqual(node.studio_display.attach(actual), actual)
        self.assertIn(b"agx-web-login", actual)
        self.assertIn(b"refresh()", actual)
        self.assertIn(b"arm-live-panel", actual)
        self.assertEqual(get(node, "/")[0], 302)
        if TREE == "work" and (PKG / "agx_studio_web/gripper_panel.py").exists():
            old.arm.effector_type = node.arm.effector_type = "agx_gripper"
            self.assertEqual(get(node, "/studio")[2].replace(_SECTION, b""), get(old, "/studio")[2])

    def test_modules_only(self):
        node = build(True)
        graph = modules(node)
        self.assertEqual(set(graph["sources"]), {PREFIX + name + ".mjs" for name in
                         ("studio_display_v1", "display_panel_v1", "watched_tasks_v1", "state_v1")})
        for other in ("", "product_console.js", "state_v1.mjs?x=1", "../state_v1.mjs",
                      "%2e%2e/state_v1.mjs", "state_v1.mjs/extra", "state_v1.mjs;extra"):
            self.assertEqual(get(node, PREFIX + other)[0], 404)
        node.security.authenticate.assert_not_called()

    def test_fail_closed_before_read(self):
        node = build(True)
        from agx_studio_web.studio_display_v1 import StudioDisplay
        with self.assertRaises(ValueError):
            StudioDisplay(node.security, None)
        url = PREFIX + "studio_display_v1.mjs"
        with patch("agx_studio_web.studio_display_v1.static_text") as read:
            for headers in (FIELDS + [FIELDS[0]], FIELDS + [FIELDS[1]], FIELDS + [FIELDS[3]],
                            [FIELDS[0], FIELDS[3]], [("Host", "other")] + FIELDS[1:],
                            [FIELDS[0], ("Origin", "https://other"), *FIELDS[2:]],
                            [*FIELDS[:2], ("Sec-Fetch-Site", "cross-site"), FIELDS[3]]):
                self.assertEqual(get(node, url, headers)[0], 403)
            node.lookup.assert_not_called()
            self.assertEqual(get(node, url, FIELDS[:-1])[0], 401)
            node.lookup.side_effect = RuntimeError("unavailable")
            self.assertEqual(get(node, url)[0], 503)
            read.assert_not_called()
        node = build(True)
        self.assertEqual(get(node, url, [FIELDS[0], *FIELDS[2:]])[0], 200)


if __name__ == "__main__":
    if sys.argv[1:] == ["--digest"]:
        digest()
    elif sys.argv[1:] == ["--modules"]:
        print(json.dumps(modules(build(True))))
    else:
        unittest.main()
