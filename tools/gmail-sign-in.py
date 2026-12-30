#!/usr/bin/env python3
"""Get the token that lets the control app email receipts (decision 0203).
Run it on the workstation, in a terminal, when connecting Gmail or
replacing the token:

  tools/gmail-sign-in.py

It asks for the OAuth client's ID and secret, opens Google's sign-in in the
browser, and shows the refresh token once, to save in Bitwarden as
GMAIL_SEND_REFRESH_TOKEN (project "Dixie Detail"). Press Enter and the token
is gone from the screen, and from the terminal's scrollback.

It writes nothing to disk and prints no secret but that token. The only
permission asked for is gmail.send: to send email, not to read any. Google
answers on 127.0.0.1, at a port open only while this waits, with PKCE and a
state value, so no other program can use the answer.

The steps around it are in docs/operations/connecting-gmail-for-receipts.md.
Needs only Python. tools/test-gmail-sign-in.py tests it with a fake Google.
"""
import base64
import getpass
import hashlib
import http.server
import json
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPE = "https://www.googleapis.com/auth/gmail.send"
WAIT_SECONDS = 300
# The terminal's second screen, which keeps no scrollback.
SECOND_SCREEN, FIRST_SCREEN = "\033[?1049h\033[H\033[2J", "\033[2J\033[?1049l"


class SignInError(Exception):
    """Why there is no token, said plainly."""


def b64url(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


class Answer(http.server.BaseHTTPRequestHandler):
    """Google's redirect back, with the code or why there is none."""

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        said = {name: values[0] for name, values in urllib.parse.parse_qs(url.query).items()}
        ours = url.path == "/" and secrets.compare_digest(said.get("state", "").encode(), self.server.state.encode())
        if ours:
            self.server.said = said
        body = b"Done. Go back to the terminal." if ours else b"Not found."
        self.send_response(200 if ours else 404)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        """Nothing: the address holds the code."""


def exchange(fields):
    """Google's answer to the code: its JSON, or SignInError."""
    request = urllib.request.Request(TOKEN_URL, data=urllib.parse.urlencode(fields).encode(), method="POST")
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        try:
            said = json.loads(error.read())
        except ValueError:
            said = {}
        raise SignInError(f"Google refused: {said.get('error', error.code)}. {said.get('error_description', '')}".strip()) from None
    except (OSError, ValueError) as error:
        raise SignInError(f"No answer from Google ({type(error).__name__}).") from None


def sign_in(client_id, client_secret, browse, say):
    """Take the person through Google's sign-in. Returns the refresh token."""
    verifier = secrets.token_urlsafe(64)
    with http.server.HTTPServer(("127.0.0.1", 0), Answer) as server:
        server.state, server.said, server.timeout = secrets.token_urlsafe(32), None, 1
        back = f"http://127.0.0.1:{server.server_port}"
        url = AUTH_URL + "?" + urllib.parse.urlencode({
            "client_id": client_id, "redirect_uri": back, "response_type": "code", "scope": SCOPE,
            "state": server.state, "code_challenge": b64url(hashlib.sha256(verifier.encode()).digest()),
            "code_challenge_method": "S256",
            # A refresh token, and a new one each time this is run.
            "access_type": "offline", "prompt": "consent",
        })
        say(f"Opening Google's sign-in. If no browser opens, open this address:\n\n{url}\n")
        browse(url)
        until = time.monotonic() + WAIT_SECONDS
        while server.said is None:
            if time.monotonic() > until:
                raise SignInError("Nobody signed in within 5 minutes.")
            server.handle_request()
        said = server.said
    if "code" not in said:
        raise SignInError(f"Google said: {said.get('error', 'no code')}.")
    answer = exchange({"client_id": client_id, "client_secret": client_secret, "code": said["code"], "code_verifier": verifier,
                       "grant_type": "authorization_code", "redirect_uri": back})
    if answer.get("scope", "").split() != [SCOPE]:
        raise SignInError("Google didn't give the one permission asked for, to send email. Run this again and allow it.")
    if not answer.get("refresh_token"):
        raise SignInError("Google gave no refresh token. Run this again.")
    return answer["refresh_token"]


def main(ask=input, ask_hidden=getpass.getpass, browse=webbrowser.open, out=None):
    out = out or sys.stdout

    def say(text, end="\n"):
        out.write(text + end)
        out.flush()

    if not (sys.stdin.isatty() and out.isatty()):
        # Into a file or a pipe, the token would be kept somewhere.
        print("gmail-sign-in: run it in a terminal, with nothing redirected", file=sys.stderr)
        return 1
    client_id = ask("OAuth client ID: ").strip()
    client_secret = ask_hidden("OAuth client secret (not shown): ").strip()
    if not client_id or not client_secret:
        print("gmail-sign-in: both are needed", file=sys.stderr)
        return 1
    try:
        token = sign_in(client_id, client_secret, browse, say)
    except SignInError as error:
        print(f"gmail-sign-in: {error}", file=sys.stderr)
        return 1
    say(SECOND_SCREEN, end="")
    try:
        say("In Bitwarden Secrets Manager, project \"Dixie Detail\", save this as\nGMAIL_SEND_REFRESH_TOKEN. It is shown only now:\n")
        say(token + "\n")
        ask("Press Enter once it is saved, to clear it. ")
    finally:
        say(FIRST_SCREEN, end="")
    say("Cleared. If you copied the token, copy something else now.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):
        sys.exit("\ngmail-sign-in: stopped")
