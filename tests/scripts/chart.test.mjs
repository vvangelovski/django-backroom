import assert from "node:assert/strict";
import { test } from "node:test";
import { load, plain } from "./load.mjs";

const { scaleOf } = load("chart.js", ["scaleOf"]);

test("the axis has round numbers", () => {
  assert.deepEqual(plain(scaleOf([3, 58])), [0, 20, 40, 60]);
  assert.deepEqual(plain(scaleOf([1, 2])), [0, 1, 2]);
  assert.deepEqual(plain(scaleOf([0, 0])), [0, 1]);
  assert.deepEqual(plain(scaleOf([-5, 5])), [-6, -3, 0, 3, 6]);
});

test("the axis holds every value, with few lines", () => {
  const several = [[0.02, 0.07], [0.5], [7], [99, 100], [101], [-40, -3], [-1, 900], [123456789]];
  for (const values of several) {
    const ticks = scaleOf(values);
    const text = `${values}: ${ticks}`;
    assert.ok(ticks[0] <= Math.min(0, ...values), text);
    assert.ok(ticks.at(-1) >= Math.max(0, ...values), text);
    assert.ok(ticks.includes(0), text);
    assert.ok(ticks.length >= 2 && ticks.length <= 7, text);
  }
});
