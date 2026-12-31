#!/usr/bin/env python3
"""Tests tools/gmail-sign-in.py with a fake Google and a fake browser: what
it asks for, that the token shows once, on the terminal's second screen,
that nothing is written to disk, and what it says when Google refuses. Run
by tools/run-tests.sh, or on its own: tools/test-gmail-sign-in.py"""
import base64
import builtins
import contextlib
import hashlib
import http.server
import importlib.util
import io
import json
import sys
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("gmail_sign_in", Path(__file__).resolve().parent / "gmail-sign-in.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)

CLIENT, SECRET, TOKEN = "made-up.apps.googleusercontent.com", "made-up-client-secret", "made-up-refresh-token"


class Terminal(io.StringIO):
    def isatty(self):
        return True


class FakeGoogle(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"])).decode()
        self.server.asked.append(dict(urllib.parse.parse_qsl(body)))
        status, answer = self.server.answer
        self.send_response(status)
        self.end_headers()
        self.wfile.write(json.dumps(answer).encode())

    def log_message(self, *args):
        pass


class SignInTests(unittest.TestCase):
    def setUp(self):
        self.google = http.server.HTTPServer(("127.0.0.1", 0), FakeGoogle)
        self.google.asked, self.google.answer = [], (200, {"refresh_token": TOKEN, "access_token": "x", "scope": tool.SCOPE})
        threading.Thread(target=self.google.serve_forever, daemon=True).start()
        self.addCleanup(self.google.server_close)
        self.addCleanup(self.google.shutdown)
        for patch in (mock.patch.object(tool, "TOKEN_URL", f"http://127.0.0.1:{self.google.server_port}/token"),
                      mock.patch.object(tool, "WAIT_SECONDS", 3), mock.patch.object(sys, "stdin", Terminal())):
            patch.start()
            self.addCleanup(patch.stop)
        self.out, self.err, self.opened, self.statuses = Terminal(), io.StringIO(), {}, []

    def browse(self, url, **changed):
        """The person allows it: Google sends the browser back."""
        self.opened = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        said = {"code": "made-up-code", "state": self.opened["state"], **changed}

        def go():
            for path in ("favicon.ico", "?" + urllib.parse.urlencode({**said, "state": "someone-elses"}), "?" + urllib.parse.urlencode(said)):
                try:
                    self.statuses.append(urllib.request.urlopen(f"{self.opened['redirect_uri']}/{path}").status)
                except urllib.error.HTTPError as error:
                    self.statuses.append(error.code)
                    error.close()

        threading.Thread(target=go, daemon=True).start()

    def run_it(self, browse=None, out=None):
        shown = []
        ask = lambda words: shown.append(self.out.getvalue()) or CLIENT  # noqa: E731
        with contextlib.redirect_stderr(self.err), mock.patch.object(builtins, "open", side_effect=AssertionError("it opened a file")):
            code = tool.main(ask=ask, ask_hidden=lambda words: SECRET, browse=browse or self.browse, out=out or self.out)
        self.at_enter = shown[-1] if shown else ""
        return code

    def test_it_asks_only_to_send_and_shows_the_token_once(self):
        self.assertEqual(self.run_it(), 0)
        self.assertEqual((self.opened["scope"], self.opened["access_type"], self.opened["prompt"], self.opened["client_id"]),
                         ("https://www.googleapis.com/auth/gmail.send", "offline", "consent", CLIENT))
        self.assertTrue(self.opened["redirect_uri"].startswith("http://127.0.0.1:"))
        [asked] = self.google.asked
        self.assertEqual((asked["code"], asked["client_secret"], asked["redirect_uri"]), ("made-up-code", SECRET, self.opened["redirect_uri"]))
        challenge = base64.urlsafe_b64encode(hashlib.sha256(asked["code_verifier"].encode()).digest()).decode().rstrip("=")
        self.assertEqual((self.opened["code_challenge"], self.opened["code_challenge_method"]), (challenge, "S256"))
        # Another request, or one with another state, isn't Google's answer.
        self.assertEqual(self.statuses[:2], [404, 404])
        said = self.out.getvalue()
        self.assertEqual(said.count(TOKEN), 1)
        self.assertIn(TOKEN, self.at_enter)
        self.assertLess(said.index(tool.SECOND_SCREEN), said.index(TOKEN))
        self.assertLess(said.index(TOKEN), said.index(tool.FIRST_SCREEN))
        for private in (SECRET, "made-up-code"):
            self.assertNotIn(private, said + self.err.getvalue())

    def test_what_it_says_when_there_is_no_token(self):
        for answer, words in (((400, {"error": "invalid_grant", "error_description": "Bad code"}), "Google refused: invalid_grant. Bad code"),
                              ((200, {"refresh_token": TOKEN, "scope": "openid"}), "one permission"),
                              ((200, {"scope": tool.SCOPE}), "no refresh token")):
            with self.subTest(words=words):
                self.google.answer = answer
                self.assertEqual(self.run_it(), 1)
                self.assertIn(words, self.err.getvalue())
        self.assertEqual(self.run_it(browse=lambda url: self.browse(url, code="", error="access_denied")), 1)
        self.assertIn("access_denied", self.err.getvalue())
        self.assertNotIn(TOKEN, self.out.getvalue() + self.err.getvalue())

    def test_nobody_signs_in(self):
        self.assertEqual(self.run_it(browse=lambda url: None), 1)
        self.assertIn("Nobody signed in", self.err.getvalue())

    def test_it_stops_when_its_output_goes_to_a_file(self):
        self.assertEqual(self.run_it(out=io.StringIO()), 1)
        self.assertEqual((self.opened, self.google.asked), ({}, []))


if __name__ == "__main__":
    unittest.main()
