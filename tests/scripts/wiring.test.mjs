// Templates name controllers, methods, targets and values as text, where a misspelled one
// does nothing and says nothing. This looks each of them up in the scripts.
import assert from "node:assert/strict";
import { globSync, readFileSync } from "node:fs";
import { test } from "node:test";
import { load } from "./load.mjs";

// The ones with what others extend come first.
const { controllers, Backroom } = load("app.js");
const base = Backroom.ComboboxController;
const inline = load("forms.js", [], { base }).Backroom.InlineController;
const ours = Object.keys(controllers);
for (const path of globSync(["src/backroom/static/backroom/*.js", "example/**/static/**/*.js"])) {
  if (path.endsWith("/app.js") || !readFileSync(path, "utf8").includes(".register(")) continue;
  const found = load(path, [], { base, inline }).controllers;
  if (path.startsWith("src/")) ours.push(...Object.keys(found));
  Object.assign(controllers, found);
}
// The one that pictures.js added to.
controllers["br-inline"] = inline;

// Registering a name again replaces the controller that had it. Projects have the other names.
test("ours have a prefix", () => {
  for (const name of ours) assert.match(name, /^br-/);
});

const markup = globSync(["{src,example,example_gis}/**/*.{html,py}"]).map((path) => {
  const text = readFileSync(path, "utf8");
  // What a tag of Django's prints can't be known here. What's between two of them can.
  return { path, text: text.replace(/\{%.*?%\}|\{\{.*?\}\}|\{#.*?#\}/g, " ") };
});

// The words in each attribute whose name matches, with the group in the pattern.
function* attributes(pattern) {
  const attribute = new RegExp(`\\sdata-${pattern}=(?<quote>["'])(?<value>.*?)\\k<quote>`, "gs");
  for (const { path, text } of markup) {
    for (const match of text.matchAll(attribute)) {
      yield { path, words: match.groups.value.split(/\s+/).filter(Boolean), name: match[1] };
    }
  }
}

// Also what a controller has from the one it extends.
function declared(controller, kind) {
  const names = [];
  for (let one = controller; one; one = Object.getPrototypeOf(one)) {
    const own = Object.hasOwn(one, kind) ? one[kind] : [];
    // Targets are a list, and values have a type each.
    names.push(...(kind === "targets" ? own : Object.keys(own)));
  }
  return names;
}

const camel = (name) => name.replace(/-(\w)/g, (_, letter) => letter.toUpperCase());

test("controllers", () => {
  let count = 0;
  for (const { path, words } of attributes("controller")) {
    for (const name of words) assert.ok(name in controllers, `${path}: ${name}`);
    count += words.length;
  }
  assert.ok(count > 40, `only ${count} found`);
});

test("actions", () => {
  let count = 0;
  for (const { path, words } of attributes("action")) {
    for (const word of words) {
      const [, name, method] = /^(?:[^\s>]+->)?([\w-]+)#(\w+)(?::!?\w+)*$/.exec(word) ?? [];
      // In Python, filled in later.
      if (word === "{}") continue;
      assert.ok(method, `${path}: ${word}`);
      assert.equal(typeof controllers[name]?.prototype[method], "function", `${path}: ${word}`);
      count++;
    }
  }
  assert.ok(count > 100, `only ${count} found`);
});

test("targets", () => {
  let count = 0;
  for (const { path, words, name } of attributes("([\\w-]+)-target")) {
    for (const word of words) {
      const known = declared(controllers[name], "targets");
      assert.ok(known.includes(word), `${path}: ${word} of ${name}`);
      count++;
    }
  }
  assert.ok(count > 50, `only ${count} found`);
});

test("values", () => {
  let count = 0;
  for (const { path, name } of attributes("([\\w-]+)-value")) {
    const isKnown = Object.entries(controllers).some(([prefix, controller]) => {
      const rest = name.startsWith(`${prefix}-`) && name.slice(prefix.length + 1);
      return rest && declared(controller, "values").includes(camel(rest));
    });
    assert.ok(isKnown, `${path}: data-${name}-value`);
    count++;
  }
  assert.ok(count > 40, `only ${count} found`);
});

test("everything a script offers is used", () => {
  const all = markup.map(({ text }) => text).join("\n");
  for (const [name, controller] of Object.entries(controllers)) {
    assert.match(all, new RegExp(`data-controller=["'][^"']*(?<![\\w-])${name}(?![\\w-])`), name);
    for (const target of Object.hasOwn(controller, "targets") ? controller.targets : []) {
      const pattern = `data-${name}-target=["'][^"']*\\b${target}\\b`;
      assert.match(all, new RegExp(pattern), `${name}: ${target}`);
    }
  }
});
