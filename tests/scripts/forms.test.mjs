import assert from "node:assert/strict";
import { test } from "node:test";
import { load } from "./load.mjs";

test("a date is read in the order of the browser's language", () => {
  const cases = {
    "en-US": { "1/5/2027": "2027-01-05", "12/31/26": "2026-12-31", "31/12/2026": null },
    "en-GB": { "1/5/2027": "2027-05-01", "31/12/26": "2026-12-31", "12/31/2026": null },
    de: { "1.5.2027": "2027-05-01", "31.12.26": "2026-12-31" },
  };
  for (const [language, dates] of Object.entries(cases)) {
    const { readDate } = load("forms.js", ["readDate"], { language });
    for (const [text, date] of Object.entries(dates)) {
      assert.equal(readDate(text), date, `${text} in ${language}`);
    }
  }
});

test("a box shows which order it has by what it makes of the keys", () => {
  // The keys, and what Chromium and Firefox make of them with the day first and the month first.
  const cases = {
    "5/6/2027": ["2027-06-05", "2027-05-06"],
    "1/5/2027": ["0027-02-15", "0027-12-20"],
    "1/12/2027": ["2027-02-11", "0027-11-22"],
    "2/3/2027": ["0027-02-23", ""],
    "3/2/2027": ["", "0027-03-22"],
    "5/6/27": ["0027-06-05", "0027-05-06"],
  };
  for (const [keys, [dayFirst, monthFirst]] of Object.entries(cases)) {
    // Where a script would think otherwise.
    for (const [language, value, date] of [
      ["en-US", dayFirst, "2027-08-07"],
      ["en-GB", monthFirst, "2027-07-08"],
    ]) {
      const { learnOrder, readDate } = load("forms.js", ["learnOrder", "readDate"], { language });
      learnOrder(keys, value);
      assert.equal(readDate("7/8/2027"), date, `${keys} became ${value}`);
    }
  }
  // Nothing to learn from these.
  const { learnOrder, readDate } = load("forms.js", ["learnOrder", "readDate"]);
  learnOrder("12/1/2027", "0027-12-12");
  learnOrder("5.6.2027", "2027-06-05");
  learnOrder("2027-05-06", "2027-05-06");
  assert.equal(readDate("7/8/2027"), "2027-07-08");
});

test("some dates read the same everywhere", () => {
  const { readDate } = load("forms.js", ["readDate"]);
  const dates = {
    "2027-05-01": "2027-05-01",
    " 2027/5/1 ": "2027-05-01",
    "1.5.2027": "2027-05-01",
    "24. 12. 2026.": "2026-12-24",
    // As in Django: up to 68 is this century.
    "1.5.68": "2068-05-01",
    "1.5.69": "1969-05-01",
    "29.2.2028": "2028-02-29",
  };
  for (const [text, date] of Object.entries(dates)) assert.equal(readDate(text), date, text);
  for (const text of ["", "31.2.2027", "29.2.2027", "1.13.2027", "1.5/2027", "1.5.202", "soon"]) {
    assert.equal(readDate(text), null, text);
  }
});

test("a slug", () => {
  const { slugify } = load("forms.js", ["slugify"]);
  const slugs = {
    "Crème Brûlée": "creme-brulee",
    "  Salt & pepper -- 2 for 1! ": "salt-pepper-2-for-1",
    "Straße in København": "strasse-in-kobenhavn",
    "Ќерамика Ѓорѓи": "kjeramika-gjorgji",
    "Йод ёлка": "yod-yolka",
    Ελληνικά: "ellinika",
    "Backroom™": "backroom",
    under_score: "under_score",
  };
  for (const [text, slug] of Object.entries(slugs)) assert.equal(slugify(text, 50), slug, text);
  assert.equal(slugify("one two three", 8), "one-two");
  assert.equal(slugify("Ќерамика & Crème", 50, true), "ќерамика-crème");
});

// conditions.py decides the same on the server, and tests/test_forms.py tests it there.
test("the values that decide whether a field shows", () => {
  const { valuesOf } = load("forms.js").controllers["br-conditions"].prototype;
  const box = (value, checked, isGroup) => ({
    type: "checkbox",
    id: isGroup ? "id_name_0" : "id_name",
    value,
    checked,
  });
  const cases = [
    [[], [""]],
    [[{ type: "text", id: "id_name", value: "a" }], ["a"]],
    [[box("on", true)], ["true"]],
    [[box("on", false)], ["false"]],
    [
      [box("3", true, true), box("4", false, true), box("5", true, true)],
      ["3", "5"],
    ],
    [[box("3", false, true), box("4", false, true)], [""]],
    // A group that happens to have one choice.
    [[box("3", true, true)], ["3"]],
    [[{ type: "radio", id: "id_name_0", value: "x", checked: true }], ["x"]],
    [
      [
        {
          id: "id_name",
          multiple: true,
          options: [],
          selectedOptions: [{ value: "1" }, { value: "2" }],
        },
      ],
      ["1", "2"],
    ],
  ];
  for (const [inputs, values] of cases) {
    const form = { element: { querySelectorAll: () => inputs } };
    assert.deepEqual([...valuesOf.call(form, "name")], values);
  }
});
