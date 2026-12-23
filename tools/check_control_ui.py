#!/usr/bin/env python3
"""Guard the control app's screens while they are rebuilt (V2.0).

Two checks, from the templates and urls.py alone (no Django, no database):

1. Nothing lost. Every address, link, form, field, button, htmx call and
   script hook V1 had must still be on some screen. A thing may move to
   another screen; it may not vanish. V1's list is in
   tools/control-ui-baseline.json.
2. Few words. Headings, buttons, help text and the words behind an "i" stay
   within the limits in docs/guides/control-app-ui.md. tools/run-tests.sh
   runs this one too.

    tools/check_control_ui.py            check for anything lost (exit 1 if so)
    tools/check_control_ui.py --moved    also list what left each screen
    tools/check_control_ui.py --words    list wording over the limits (exit 1 if any)
    tools/check_control_ui.py --write    write the baseline (once, from V1)

Something removed on purpose goes in the baseline file's "retired" list, with
the reason. That list is for the owner to approve in the pull request.
"""
import argparse
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TEMPLATES = REPO / "app/control/templates/control"
URLS = REPO / "app/control/urls.py"
BASELINE = REPO / "tools/control-ui-baseline.json"
# Words allowed: heading, button or link styled as one, help text, behind an "i".
LIMITS = {"heading": 3, "button": 3, "help": 12, "info": 30}

COMMENT = re.compile(r"{#.*?#}|{%\s*comment.*?endcomment\s*%}", re.S)
TAG = re.compile(r"<(form|button|input|select|textarea|a|dialog|details)\b((?:{%.*?%}|{{.*?}}|[^>])*)>", re.S)
ATTR = re.compile(r"""([\w:.-]+)=("(?:{%.*?%}|{{.*?}}|[^"])*"|'(?:{%.*?%}|{{.*?}}|[^'])*')""", re.S)
URL = re.compile(r"""{%\s*url\s+['"]([\w-]+)['"]""")
# {% url 'x' as name %}, used later as {{ name }} or passed to an include.
URL_AS = re.compile(r"""{%\s*url\s+['"]([\w-]+)['"][^%]*?\sas\s+(\w+)\s*%}""")
FORM_FIELD = re.compile(r"\b((?:\w+_)?form)\.(?!non_field_errors|errors|media|groups)(\w+)")
HOOK = re.compile(r"\b(data-[a-z-]+)(?=[=\s>{])")


def clean(text):
    return COMMENT.sub("", text)


def things(text):
    """Every working part of one template, as "kind name" strings."""
    text = clean(text)
    found = {f"link {name}" for name in URL.findall(text)}
    named = {alias: name for name, alias in URL_AS.findall(text)}
    for tag, attrs in TAG.findall(text):
        values = {key: value[1:-1] for key, value in ATTR.findall(attrs)}
        name, value = values.get("name", ""), values.get("value", "")
        plain = "{" not in name
        if tag == "form" and values.get("method", "").lower() == "post":
            action = values.get("action", "")
            target = URL.search(action)
            alias = re.search(r"{{\s*(\w+)\s*}}", action)
            if target:
                found.add(f"post {target[1]}")
            elif alias and alias[1] in named:
                found.add(f"post {named[alias[1]]}")
        if tag == "button" and name and plain:
            found.add(f"button {name}={value}" if "{" not in value else f"button {name}")
        if tag in ("input", "select", "textarea") and name:
            found.add(f"field {name}" if plain else "field " + re.sub(r"{{.*?}}|{%.*?%}", "*", name))
        if tag == "dialog" and "id" in values:
            found.add(f"dialog {values['id']}")
        for key in ("hx-get", "hx-post"):
            target = URL.search(values.get(key, ""))
            if target:
                found.add(f"{key} {target[1]}")
    found |= {f"form-field {form}.{field}" for form, field in FORM_FIELD.findall(text)}
    found |= {f"hook {hook}" for hook in HOOK.findall(text)}
    return found


def screens(folder=TEMPLATES):
    return {path.name: sorted(things(path.read_text())) for path in sorted(folder.glob("*.html"))}


def addresses(urls=URLS):
    return sorted(set(re.findall(r"""name=["']([\w-]+)["']""", urls.read_text())))


def lost(baseline, now_screens, now_addresses):
    """What the baseline had and no screen has now, less what was retired."""
    retired = {row["thing"] for row in baseline.get("retired", [])}
    here = set().union(*now_screens.values()) if now_screens else set()
    gone = {f"address {name}" for name in set(baseline["addresses"]) - set(now_addresses)}
    where = {}
    for screen, parts in baseline["screens"].items():
        for part in parts:
            if part not in here:
                where.setdefault(part, []).append(screen)
    gone |= set(where)
    return {part: where.get(part, []) for part in sorted(gone - retired)}


def words(text):
    """[(kind, count, words)] over the limits in one template."""
    text = re.sub(r"<(script|svg)\b.*?</\1>", "", clean(text), flags=re.S)
    # A fold's current value, beside its name, isn't part of the heading.
    text = re.sub(r"<summary\b.*?</summary>", lambda found: re.sub(r'<span class="(?:sub|button)\b(?:{%.*?%}|[^>])*>.*?</span>', "", found[0], flags=re.S), text, flags=re.S)
    over = []
    patterns = (
        ("heading", r"<(h[1-3]|legend|summary)\b[^>]*>(.*?)</\1>"),
        ("button", r"<(button)\b(?:{%.*?%}|{{.*?}}|[^>])*>(.*?)</\1>"),
        ("button", r'<(a) class="button[^"]*"(?:{%.*?%}|{{.*?}}|[^>])*>(.*?)</\1>'),
        ("help", r'<(p) class="(?:help|hint)[^"]*"(?:{%.*?%}|{{.*?}}|[^>])*>(.*?)</\1>'),
        ("info", r"""{% include "control/_info\.html" with words=(["'])(.*?)\1 %}"""),
    )
    for kind, pattern in patterns:
        for _, inside in re.findall(pattern, text, re.S):
            # A choice between wordings counts its longest one.
            choices = re.split(r"{%\s*(?:elif|else|empty)[^%]*%}", inside)
            said = max((re.sub(r"\s+", " ", re.sub(r"<[^>]+>|{%.*?%}", " ", re.sub(r"{{.*?}}", "…", part))).strip() for part in choices),
                       key=lambda part: len(part.split()))
            if len(said.split()) > LIMITS[kind]:
                over.append((kind, len(said.split()), said))
    return over


def main():
    parser = argparse.ArgumentParser(description="Check the control app's screens against V1's working parts, and their wording.")
    parser.add_argument("--write", action="store_true", help="write the baseline from the templates as they are")
    parser.add_argument("--moved", action="store_true", help="also list what left each screen for another")
    parser.add_argument("--words", action="store_true", help="list wording over the limits")
    options = parser.parse_args()
    now, urls = screens(), addresses()
    if options.write:
        if BASELINE.exists():
            sys.exit(f"{BASELINE.name} exists. It is V1's list: delete it yourself if you mean to replace it.")
        BASELINE.write_text(json.dumps({"about": "What V1's control app screens could do. Checked by tools/check_control_ui.py.",
                                        "addresses": urls, "screens": now, "retired": []}, indent=1) + "\n")
        print(f"Wrote {len(urls)} addresses and {len(set().union(*now.values()))} working parts of {len(now)} templates.")
        return
    if options.words:
        rows = [(path.name, *row) for path in sorted(TEMPLATES.glob("*.html")) for row in words(path.read_text())]
        for name, kind, count, said in rows:
            print(f"{name}: {kind}, {count} words: {said[:110]}")
        print(f"{len(rows)} over the limits." if rows else "Wording is within the limits.")
        sys.exit(1 if rows else 0)
    baseline = json.loads(BASELINE.read_text())
    gone = lost(baseline, now, urls)
    for part, was_on in gone.items():
        print(f"LOST: {part}" + (f" (V1: {', '.join(was_on)})" if was_on else ""))
    if options.moved:
        for screen, parts in baseline["screens"].items():
            left = sorted(set(parts) - set(now.get(screen, [])) - set(gone))
            if left:
                print(f"{screen}: moved elsewhere: {', '.join(left)}")
    if gone:
        sys.exit(f"{len(gone)} working part{'s' if len(gone) != 1 else ''} of V1 missing. Put each back, or retire it with a reason in {BASELINE.name}.")
    print(f"Nothing lost: {len(urls)} addresses and every working part of V1 are still here.")


if __name__ == "__main__":
    main()
