"""Everything people read has a translation, from us or from Django."""

import ast
import re
from pathlib import Path

from django.test import SimpleTestCase, override_settings
from django.utils import translation
from django.utils.translation.template import templatize

import backroom

from . import since

ROOT = Path(backroom.__file__).parent
FUNCTIONS = {"_", "gettext", "gettext_lazy", "pgettext", "pgettext_lazy"}
STRING = r"""u?('(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*")"""
SIMPLE = re.compile(rf"\bgettext\({STRING}\)")
CONTEXT = re.compile(rf"\bpgettext\({STRING}, {STRING}\)")
PLACEHOLDER = re.compile(r"%(?:\(\w+\))?s")
LANGUAGES = [path.name for path in (ROOT / "locale").iterdir()]


def strings_in_code(path):
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") in FUNCTIONS:
            values = [arg.value for arg in node.args if isinstance(arg, ast.Constant)]
            if len(values) == len(node.args):
                yield (None, values[0]) if len(values) == 1 else tuple(values)


def strings_in_template(path):
    text = templatize(path.read_text("utf-8"))
    for match in SIMPLE.finditer(text):
        yield None, ast.literal_eval(match[1])
    for match in CONTEXT.finditer(text):
        yield ast.literal_eval(match[1]), ast.literal_eval(match[2])


def all_strings():
    found = set()
    for path in ROOT.rglob("*.py"):
        found.update(strings_in_code(path))
    for path in (ROOT / "templates").rglob("*.html"):
        found.update(strings_in_template(path))
    return found


class TranslationTests(SimpleTestCase):
    # Django hadn't translated some of what we share with it.
    @since(5, 0)
    def test_nothing_is_missing(self):
        strings = all_strings()
        self.assertGreater(len(strings), 200)
        for language in LANGUAGES:
            with translation.override(language):
                catalog = translation.trans_real.translation(language)._catalog
                missing = [
                    text
                    for context, text in strings
                    if (f"{context}\x04{text}" if context else text) not in catalog
                ]
            with self.subTest(language=language):
                self.assertEqual(missing, [])

    def test_placeholders_survive(self):
        for language in LANGUAGES:
            with translation.override(language):
                for context, text in all_strings():
                    shown = (
                        translation.pgettext(context, text)
                        if context
                        else translation.gettext(text)
                    )
                    with self.subTest(language=language, text=text):
                        self.assertCountEqual(
                            PLACEHOLDER.findall(shown), PLACEHOLDER.findall(text)
                        )

    @override_settings(LANGUAGE_CODE="de")
    def test_short_words_do_not_reach_the_project(self):
        """A project's "Open" may be a status, not the name of a link."""
        self.assertEqual(translation.gettext("Open"), "Open")
        self.assertEqual(translation.pgettext("backroom", "Open"), "Öffnen")
