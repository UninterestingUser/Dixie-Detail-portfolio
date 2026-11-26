"""Counting text parts by the encoding a text will use, and making curly
quotes and dashes plain (messaging.sms, decision 0134)."""

from django.test import SimpleTestCase

from . import sms


class PartsTests(SimpleTestCase):
    def test_gsm_7_is_160_in_one_part_then_153_a_part(self):
        self.assertEqual([sms.parts("a" * n).count for n in (1, 160, 161, 306, 307, 459, 460)], [1, 1, 2, 2, 3, 3, 4])
        self.assertEqual(sms.parts("a" * 160).encoding, "GSM-7")

    def test_gsm_accented_letters_stay_gsm_7(self):
        self.assertEqual(sms.parts("Café Zürich, Muñoz, Søren, Ångström").encoding, "GSM-7")

    def test_extension_characters_take_two_places(self):
        self.assertEqual(sms.parts("€" * 80).count, 1)
        self.assertEqual(sms.parts("€" * 80 + "a").count, 2)
        self.assertEqual(sms.parts("[a]").length, 5)

    def test_an_extension_pair_is_never_split_between_parts(self):
        # 152 plain characters, then a two-place one: it can't straddle the
        # end of part one, so it starts part two.
        self.assertEqual(sms.parts("a" * 152 + "{" + "a" * 152).count, 3)
        self.assertEqual(sms.parts("a" * 151 + "{" + "a" * 153).count, 2)

    def test_one_curly_apostrophe_makes_the_whole_text_ucs_2(self):
        text = "Dixie Detail: We’re booked." + " See you soon." * 9  # 153: one GSM-7 part, three UCS-2 parts
        counted = sms.parts(text)
        self.assertEqual((counted.encoding, counted.count), ("UCS-2", 3))
        self.assertEqual(sms.parts(text.replace("’", "'")).count, 1)

    def test_ucs_2_is_70_in_one_part_then_67_a_part(self):
        self.assertEqual([sms.parts("’" + "a" * n).count for n in (69, 70, 133, 134)], [1, 2, 2, 3])

    def test_an_emoji_takes_two_units_and_is_never_split(self):
        self.assertEqual(sms.parts("\U0001F697" * 35).count, 1)
        self.assertEqual(sms.parts("\U0001F697" * 35 + "a").count, 2)
        self.assertEqual(sms.parts("a" * 66 + "\U0001F697" + "a" * 66).count, 3)

    def test_what_makes_it_ucs_2(self):
        self.assertEqual(sms.not_gsm("Hi \U0001F697 ’ \U0001F697"), ["\U0001F697", "’"])
        self.assertEqual(sms.not_gsm("Plain {text}, 100%!"), [])


class PlainTests(SimpleTestCase):
    def test_curly_quotes_apostrophes_and_dashes_become_plain(self):
        text, changes = sms.plain("“We’re here” – 8–9 — ‘ok’")
        self.assertEqual(text, "\"We're here\" - 8-9 - 'ok'")
        found = {name: count for _, name, _, count in changes}
        self.assertEqual(found, {"curly opening apostrophe": 1, "curly apostrophe": 2, "curly opening quote": 1,
                                 "curly closing quote": 1, "en dash": 2, "em dash": 1})

    def test_emoji_and_other_characters_are_left_alone(self):
        self.assertEqual(sms.plain("Thanks \U0001F697 ™ …"), ("Thanks \U0001F697 ™ …", []))
