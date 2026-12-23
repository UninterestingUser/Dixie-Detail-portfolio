#!/usr/bin/env python3
"""Tests tools/check_control_ui.py on a made-up screen: it passes while
everything is there, or moved to another screen, and fails when a form, a
field, a button's value or an address goes missing. Then a template is
measured for its wording. Run by tools/run-tests.sh, or on its own:
tools/test-check-control-ui.py"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_control_ui as checker  # noqa: E402

SCREEN = """{% extends "control/base.html" %}
<h1>Sample</h1>
<form method="post" action="{% url 'sample-save' %}" data-sample>
  <input type="text" name="note">
  <select name="crew"><option>1</option></select>
  {{ form.reason }}
  <button type="submit" name="status" value="booked">Save</button>
  <button type="submit" name="status" value="canceled">Cancel</button>
</form>
<a href="{% url 'sample' %}">Open</a>
"""
URLS = """urlpatterns = [
    path("sample/", views.sample, name="sample"),
    path("sample/save/", views.save, name="sample-save"),
]
"""


class CheckTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.templates = self.folder / "templates"
        self.templates.mkdir()
        self.screen = self.templates / "sample.html"
        self.screen.write_text(SCREEN)
        self.urls = self.folder / "urls.py"
        self.urls.write_text(URLS)
        self.baseline = self.folder / "baseline.json"
        for name, value in (("TEMPLATES", self.templates), ("URLS", self.urls), ("BASELINE", self.baseline)):
            patch = mock.patch.object(checker, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        # The folder and file are also the functions' defaults, set when they were defined.
        for function, value in ((checker.screens, self.templates), (checker.addresses, self.urls)):
            before = function.__defaults__
            function.__defaults__ = (value,)
            self.addCleanup(setattr, function, "__defaults__", before)
        self.assertEqual(self.run_checker("--write")[0], 0)

    def run_checker(self, *options):
        """(exit code, everything it printed)"""
        out = io.StringIO()
        code = 0
        with mock.patch.object(sys, "argv", ["check_control_ui.py", *options]), contextlib.redirect_stdout(out):
            try:
                checker.main()
            except SystemExit as stop:
                code = 0 if stop.code in (None, 0) else 1
                if isinstance(stop.code, str):
                    out.write(stop.code)
        return code, out.getvalue()

    def without(self, text, instead=""):
        self.assertEqual(self.screen.read_text().count(text), 1, text)
        self.screen.write_text(self.screen.read_text().replace(text, instead))

    def assertLost(self, part):
        code, said = self.run_checker()
        self.assertEqual(code, 1, said)
        self.assertIn(f"LOST: {part}", said)


class LostTests(CheckTestCase):
    def test_it_passes_with_everything_there(self):
        code, said = self.run_checker()
        self.assertEqual(code, 0, said)
        self.assertIn("Nothing lost: 2 addresses", said)

    def test_it_fails_without_a_form(self):
        self.without(""" action="{% url 'sample-save' %}\"""")
        self.assertLost("post sample-save")

    def test_it_fails_without_a_field(self):
        self.without('<input type="text" name="note">')
        self.assertLost("field note")

    def test_it_fails_without_a_menu(self):
        self.without('name="crew"', 'name="people"')
        self.assertLost("field crew")

    def test_it_fails_without_a_django_form_field(self):
        self.without("{{ form.reason }}")
        self.assertLost("form-field form.reason")

    def test_it_fails_without_a_buttons_value(self):
        self.without('value="canceled"', 'value="off"')
        self.assertLost("button status=canceled")

    def test_it_fails_without_a_script_hook(self):
        self.without(" data-sample")
        self.assertLost("hook data-sample")

    def test_it_fails_without_an_address(self):
        self.urls.write_text(URLS.replace('name="sample")', 'name="example")'))
        self.assertLost("address sample")

    def test_a_part_that_is_only_commented_out_is_lost(self):
        self.without('<input type="text" name="note">', '{# <input type="text" name="note"> #}')
        self.assertLost("field note")

    def test_a_part_may_move_to_another_screen(self):
        self.without('<input type="text" name="note">')
        (self.templates / "other.html").write_text('<input type="text" name="note">')
        code, said = self.run_checker("--moved")
        self.assertEqual(code, 0, said)
        self.assertIn("sample.html: moved elsewhere: field note", said)

    def test_a_part_retired_with_its_reason_passes(self):
        self.without('<input type="text" name="note">')
        baseline = json.loads(self.baseline.read_text())
        baseline["retired"] = [{"thing": "field note", "reason": "Not needed."}]
        self.baseline.write_text(json.dumps(baseline))
        self.assertEqual(self.run_checker()[0], 0)

    def test_the_baseline_is_never_written_over(self):
        before = self.baseline.read_text()
        self.assertEqual(self.run_checker("--write")[0], 1)
        self.assertEqual(self.baseline.read_text(), before)


class WordsTests(CheckTestCase):
    def test_it_lists_wording_over_the_limits(self):
        self.assertEqual(self.run_checker("--words")[0], 0)
        self.without(">Save<", ">Save this job right now<")
        code, said = self.run_checker("--words")
        self.assertEqual(code, 1)
        self.assertIn("sample.html: button, 5 words: Save this job right now", said)

    def test_it_counts_the_words_behind_an_i(self):
        info = """{% include "control/_info.html" with words='SAID' %}"""
        self.screen.write_text(SCREEN + info.replace("SAID", "word " * 30))
        self.assertEqual(self.run_checker("--words")[0], 0)
        self.screen.write_text(SCREEN + info.replace("SAID", 'the "word" ' * 16))
        code, said = self.run_checker("--words")
        self.assertEqual(code, 1)
        self.assertIn("sample.html: info, 32 words", said)


if __name__ == "__main__":
    unittest.main()
