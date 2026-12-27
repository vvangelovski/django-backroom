"""What ``Forms`` reads from a page is what a browser sends. A browser gets the same tests."""

from django.test import SimpleTestCase

from tests.e2e.browser import BrowserTestCase
from tests.round_trips import Forms

A_AND_B = '<option value="a">A</option><option value="b">B</option>'
CHOSEN = '<option selected value="old">Old</option>'


class WhatIsSent:
    def sent(self, html):
        """The names and values of the first form in ``html``, in their order."""
        raise NotImplementedError

    def assert_sent(self, fields, expected):
        with self.subTest(fields=fields):
            html = f'<form method="post">{fields}</form>'
            self.assertEqual(self.sent(html), expected)

    def assert_shown(self, kind, values):
        """``{value in the page: value that's sent}`` for an input of this kind."""
        for value, expected in values.items():
            field = f'<input type="{kind}" name="x" value="{value}">'
            self.assert_sent(field, [("x", expected)])

    def test_together(self):
        self.assert_sent(
            """
            <select name="role" size="3">
              <option value="a">A</option><option value="b">B</option>
            </select>
            <select name="tags" multiple>
              <optgroup disabled><option selected value="old">Old</option></optgroup>
              <option selected value="live">Live</option>
              <option selected value="new">New</option>
            </select>
            <input type="date" name="day" value="2025-02-29">
            <input type="number" name="qty" value=" 12 ">
            <input type="datetime-local" name="at" value="2026-12-27 09:30:00">
            """,
            [
                ("tags", "live"),
                ("tags", "new"),
                ("day", ""),
                ("qty", ""),
                ("at", "2026-12-27T09:30"),
            ],
        )

    def test_first_option_of_a_select(self):
        """Only a closed select chooses it by itself. A list has nothing chosen."""
        for size in ["", 'size="1"', 'size="0"', 'size=""', 'size="x"', 'size="-3"']:
            self.assert_sent(
                f'<select name="x" {size}>{A_AND_B}</select>', [("x", "a")]
            )
        for size in ['size="3"', 'size=" +3px"', "multiple", 'multiple size="1"']:
            self.assert_sent(f'<select name="x" {size}>{A_AND_B}</select>', [])
            chosen = f'<select name="x" {size}>{A_AND_B}{CHOSEN}</select>'
            self.assert_sent(chosen, [("x", "old")])

    def test_disabled_options(self):
        off = '<option disabled value="off">Off</option>'
        off_and_chosen = '<option disabled selected value="off">Off</option>'
        self.assert_sent(f'<select name="x">{off}{A_AND_B}</select>', [("x", "a")])
        self.assert_sent(f'<select name="x">{off_and_chosen}{A_AND_B}</select>', [])
        self.assert_sent(
            f'<select name="x"><optgroup>{off}{A_AND_B}</optgroup></select>',
            [("x", "a")],
        )

    def test_disabled_groups(self):
        off = f"<optgroup disabled>{A_AND_B}"
        c = '<option value="c">C</option>'
        for rest in [
            f"</optgroup>{c}",
            f"</optgroup><optgroup>{c}</optgroup>",
            f"<optgroup>{c}",  # Ends the group before it.
        ]:
            self.assert_sent(f'<select name="x">{off}{rest}</select>', [("x", "c")])
        self.assert_sent(f'<select name="x">{off}</optgroup></select>', [])
        # Chosen, but not sent. The first one that can be isn't chosen instead.
        chosen = f"<optgroup disabled>{CHOSEN}</optgroup>"
        for kind in ["", 'size="3"', "multiple"]:
            self.assert_sent(f'<select name="x" {kind}>{chosen}{A_AND_B}</select>', [])
        # An option without an end is over where a group starts or ends.
        self.assert_sent(
            '<select name="x"><option>One<optgroup disabled><option>Two</optgroup>'
            "<option selected>Three</select>",
            [("x", "Three")],
        )

    def test_select_after_a_disabled_group(self):
        self.assert_sent(
            f'<select name="x"><optgroup disabled>{A_AND_B}</select>'
            f'<select name="y">{A_AND_B}</select>',
            [("y", "a")],
        )

    def test_dates(self):
        real = ["2024-02-29", "2000-02-29", "2026-04-30", "0900-01-01", "12024-02-29"]
        self.assert_shown("date", {day: day for day in real})
        unreal = ["2025-02-29", "1900-02-29", "2026-04-31", "0000-01-01", "12025-02-29"]
        self.assert_shown("date", dict.fromkeys(unreal, ""))

    def test_numbers(self):
        valid = ["12", "-1.5", ".5", "-.5", "1e5", "1E+5", "-1e-3", "-0", "007", ""]
        self.assert_shown("number", {number: number for number in valid})
        invalid = [" 12", "12 ", "&#9;12", "12&#10;", "1&#10;2", "&#13;12", "+5", "1."]
        self.assert_shown("number", dict.fromkeys(invalid, ""))

    def test_other_boxes_with_blanks(self):
        self.assert_shown("text", {" a&#10;b ": " ab "})
        self.assert_shown("email", {" a@example.com&#10;": "a@example.com"})

    def test_dates_with_times(self):
        self.assert_shown(
            "datetime-local",
            {
                "2026-12-27T09:30": "2026-12-27T09:30",
                "2026-12-27 09:30": "2026-12-27T09:30",
                "2026-12-27 09:30:00": "2026-12-27T09:30",
                "2026-12-27T09:30:00.000": "2026-12-27T09:30",
                "2026-12-27 09:30:05": "2026-12-27T09:30:05",
                "2026-12-27 09:30:10": "2026-12-27T09:30:10",
                "2026-12-27T09:30:05.0": "2026-12-27T09:30:05",
                "2026-12-27 09:30:05.120": "2026-12-27T09:30:05.12",
                "2026-12-27T09:30:00.050": "2026-12-27T09:30:00.05",
                "2026-12-27T00:00:00": "2026-12-27T00:00",
                "2024-02-29 23:59:59": "2024-02-29T23:59:59",
                "0900-01-01 09:30": "0900-01-01T09:30",
                "12026-12-27 09:30": "12026-12-27T09:30",
                "02026-12-27 09:30": "2026-12-27T09:30",
                "2025-02-29T09:30": "",
                "2026-04-31 09:30:00": "",
                "2026-12-27T24:00": "",
                "2026-12-27": "",
            },
        )


class FormsTests(WhatIsSent, SimpleTestCase):
    def sent(self, html):
        return Forms(html).forms[0]["entries"]


# ``Forms`` does as Chromium and WebKit do. Firefox keeps what these boxes hold as written,
# and takes one number more. Django reads the first two as the same time.
FIREFOX = {
    "2026-12-27 09:30:05.120": "2026-12-27T09:30:05.120",
    "2026-12-27T09:30:00.050": "2026-12-27T09:30:00.050",
    "02026-12-27 09:30": "02026-12-27T09:30",
    "1.": "1",
}


class BrowserFormsTests(WhatIsSent, BrowserTestCase):
    def assert_shown(self, kind, values):
        if self.browser.browser_type.name == "firefox":
            values = {value: FIREFOX.get(value, values[value]) for value in values}
        super().assert_shown(kind, values)

    def sent(self, html):
        # Firefox may never say that such a page has loaded, and it has nothing to load.
        self.page.set_content(html, wait_until="domcontentloaded")
        entries = self.page.evaluate("Array.from(new FormData(document.forms[0]))")
        return [tuple(entry) for entry in entries]
