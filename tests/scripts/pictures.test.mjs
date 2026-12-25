import assert from "node:assert/strict";
import { test } from "node:test";
import { load, plain } from "./load.mjs";

const ours = {
  ...load("cropping.js", [
    "START",
    "WHOLE",
    "isUnchanged",
    "largest",
    "matrixOf",
    "mirrored",
    "move",
    "moveBack",
    "outputSize",
    "placeOf",
    "pull",
    "readFocus",
    "recolour",
    "renamed",
    "shapeOf",
    "shift",
    "turn",
    "writeFocus",
  ]),
  ...load("pictures.js", ["accepts", "sift", "takes"]),
};
const { START, WHOLE } = ours;
const SIZE = { width: 1600, height: 1000 };

function near(actual, expected, message) {
  const [values, wanted] = [Object.values(actual), Object.values(expected)];
  assert.equal(values.length, wanted.length, message);
  for (const [index, value] of values.entries()) {
    const text = `${message ?? ""} ${values} is not ${wanted}`;
    assert.ok(Math.abs(value - wanted[index]) < 1e-6, text);
  }
}

const file = (name, type = "image/jpeg", size = 10) => ({ name, type, size, lastModified: 1 });

test("what a box takes", () => {
  const cases = [
    ["", "a.exe", "", true],
    ["image/*", "a.jpg", "image/jpeg", true],
    ["image/*", "a.pdf", "application/pdf", false],
    [".PDF, image/png", "a.pdf", "", true],
    [".PDF, image/png", "a.png", "image/png", true],
    [".PDF, image/png", "a.jpg", "image/jpeg", false],
  ];
  for (const [accept, name, type, isFine] of cases) {
    assert.equal(ours.accepts(accept, { name, type }), isFine, `${accept}: ${name}`);
  }
});

test("what the server can't open", () => {
  const input = { accept: "image/*", dataset: { refuses: ".heic,.svg" } };
  assert.equal(ours.takes(input, file("IMG_1.HEIC", "image/heic")), false);
  assert.equal(ours.takes(input, file("a.jpg")), true);
  assert.equal(ours.takes(input, file("heic", "image/png")), true);
  assert.equal(ours.takes({ accept: "", dataset: {} }, file("a.heic", "")), true);
});

test("which of many files are used", () => {
  const files = [file("a.jpg"), file("b.jpg"), file("notes.txt", "text/plain"), file("a.jpg")];
  const sift = (options) => {
    const { use, left } = ours.sift(files, {
      fits: ({ type }) => type.startsWith("image/"),
      ...options,
    });
    return [use.map(({ name }) => name), plain(left)];
  };
  const none = { refused: ["notes.txt"], doubles: 1, full: 0, tooMany: 0 };
  assert.deepEqual(sift({}), [["a.jpg", "b.jpg"], none]);
  assert.deepEqual(sift({ taken: ["b.jpg/10/1"] }), [["a.jpg"], { ...none, doubles: 2 }]);
  assert.deepEqual(sift({ room: 1 }), [["a.jpg"], { ...none, full: 1 }]);
  assert.deepEqual(sift({ room: -1 }), [[], { ...none, full: 2 }]);
  assert.deepEqual(sift({ limit: 1 }), [["a.jpg"], { ...none, tooMany: 1 }]);
});

test("a name goes with what's in the file", () => {
  assert.equal(ours.renamed("a.JPEG", "image/jpeg"), "a.JPEG");
  assert.equal(ours.renamed("a.b.bmp", "image/jpeg"), "a.b.jpg");
  assert.equal(ours.renamed("photo", "image/png"), "photo.png");
  assert.equal(ours.renamed("a.webp", "image/png"), "a.png");
});

test("shapes", () => {
  near([ours.shapeOf("16:9"), ours.shapeOf("2.35:1")], [16 / 9, 2.35]);
  for (const text of ["free", "", undefined, "1:0"]) assert.equal(ours.shapeOf(text), 0);
});

// Every way to turn, mirror and tilt a picture.
function* states() {
  for (const turns of [0, 1, 2, 3]) {
    for (const flip of [false, true]) {
      for (const tilt of [-15, 0, 7.5]) yield { ...START, turns, flip, tilt };
    }
  }
}

test("a point goes to the frame and back", () => {
  for (const state of states()) {
    const matrix = ours.matrixOf(SIZE, state);
    near(ours.moveBack(matrix, ...ours.move(matrix, 300, 200)), [300, 200], JSON.stringify(state));
  }
});

test("a tilted picture has no empty corners", () => {
  for (const state of states()) {
    const matrix = ours.matrixOf(SIZE, state);
    const [width, height] = state.turns % 2 ? [1000, 1600] : [1600, 1000];
    for (const corner of [
      [0, 0],
      [width, 0],
      [0, height],
      [width, height],
    ]) {
      const [x, y] = ours.moveBack(matrix, ...corner);
      const isInside = x > -1e-6 && y > -1e-6 && x < 1600 + 1e-6 && y < 1000 + 1e-6;
      assert.ok(isInside, `${JSON.stringify(state)}: ${corner} shows ${x}, ${y}`);
    }
  }
});

test("turning and mirroring", () => {
  // The top left corner of the picture, as a part of the frame.
  const corner = (state) => ours.placeOf([0, 0], SIZE, state);
  near(corner(START), [0, 0]);
  near(corner(ours.turn(START)), [1, 0]);
  near(corner(ours.turn(ours.turn(START))), [1, 1]);
  near(corner(ours.mirrored(START)), [1, 0]);
  // "To the right" is what the person sees, also in a mirror.
  near(corner(ours.turn(ours.mirrored(START))), [1, 1]);
});

test("the crop keeps what it shows", () => {
  const state = { ...START, tilt: 4, crop: { x: 0.1, y: 0.2, w: 0.3, h: 0.4 } };
  // What's at a corner of the crop stays at the edge of it.
  for (const change of [ours.turn, ours.mirrored]) {
    const matrix = ours.matrixOf(SIZE, state);
    const point = ours.moveBack(matrix, 0.1 * 1600, 0.2 * 1000);
    const next = change(state);
    const place = ours.placeOf([point[0] / 1600, point[1] / 1000], SIZE, next);
    const { x, y, w } = next.crop;
    near(place, [x + w, y], change.name);
  }
  const { turn, mirrored } = ours;
  assert.ok(ours.isUnchanged(turn(turn(turn(turn(START))))));
  assert.ok(ours.isUnchanged(mirrored(mirrored(START))));
  assert.ok(!ours.isUnchanged(state));
});

test("the largest crop of a shape", () => {
  const frame = { width: 1600, height: 1000 };
  near(ours.largest(frame, 1), { x: 0.1875, y: 0, w: 0.625, h: 1 });
  near(ours.largest(frame, 3.2), { x: 0, y: 0.25, w: 1, h: 0.5 });
  // Around a point, as far as the edge allows.
  near(ours.largest(frame, 1, [0.9, 0.5]), { x: 0.375, y: 0, w: 0.625, h: 1 });
});

test("pulling and moving a crop", () => {
  const frame = { width: 1000, height: 1000 };
  const crop = { x: 0.2, y: 0.2, w: 0.4, h: 0.4 };
  near(ours.pull(crop, "e", 0.1, 0.5, frame), { x: 0.2, y: 0.2, w: 0.5, h: 0.4 });
  near(ours.pull(crop, "nw", -0.5, 0.1, frame), { x: 0, y: 0.3, w: 0.6, h: 0.3 });
  // Not through the other side.
  assert.ok(ours.pull(crop, "w", 0.9, 0, frame).w > 0);
  for (const edge of ["nw", "ne", "se", "sw"]) {
    for (const [dx, dy] of [
      [0.1, 0],
      [-0.7, 0.3],
      [0.9, 0.9],
      [-0.9, -0.9],
    ]) {
      const { x, y, w, h } = ours.pull(crop, edge, dx, dy, frame, 2);
      const text = `${edge} ${dx} ${dy}`;
      near([w / h], [2], text);
      assert.ok(x > -1e-9 && y > -1e-9 && x + w < 1 + 1e-9 && y + h < 1 + 1e-9, text);
    }
  }
  near(ours.shift(crop, 0.9, -0.9), { x: 0.6, y: 0, w: 0.4, h: 0.4 });
});

test("the size it comes out in", () => {
  assert.deepEqual(plain(ours.outputSize(SIZE, START)), SIZE);
  assert.deepEqual(plain(ours.outputSize(SIZE, START, 800)), { width: 800, height: 500 });
  const state = { ...START, turns: 1, crop: { ...WHOLE, h: 0.5 } };
  assert.deepEqual(plain(ours.outputSize(SIZE, state)), { width: 1000, height: 800 });
  // Never larger than it was, and never more than a phone can hold.
  assert.deepEqual(plain(ours.outputSize(SIZE, START, 9000)), SIZE);
  const { width, height } = ours.outputSize({ width: 12000, height: 9000 }, START);
  assert.ok(width * height < 16.8e6 && width > 4700);
});

test("the point that matters stays where it is", () => {
  for (const state of states()) {
    const cropped = { ...state, crop: { x: 0.1, y: 0.1, w: 0.8, h: 0.8 } };
    const focus = ours.readFocus("30% 62.5%", SIZE, cropped);
    assert.equal(ours.writeFocus(focus, SIZE, cropped), "30% 62.5%");
  }
  assert.equal(ours.readFocus("center", SIZE, START), null);
  // Cut off, so as near to it as there still is a picture.
  const right = { ...START, crop: { x: 0.5, y: 0, w: 0.5, h: 1 } };
  assert.equal(ours.writeFocus([0.1, 0.25], SIZE, right), "0% 25%");
});

test("light and colour", () => {
  const recolour = (pixel, settings) => {
    const data = Uint8ClampedArray.from([...pixel, 255]);
    ours.recolour(data, { light: 0, contrast: 0, colour: 0, ...settings });
    return [...data].slice(0, 3);
  };
  const pixel = [200, 100, 50];
  assert.deepEqual(recolour(pixel, {}), pixel);
  assert.ok(recolour(pixel, { light: 50 }).every((value, index) => value > pixel[index]));
  // Black stays black, and white stays white.
  assert.deepEqual(recolour([0, 0, 0], { light: 100 }), [0, 0, 0]);
  assert.deepEqual(recolour([255, 255, 255], { light: -100 }), [255, 255, 255]);
  const grey = recolour(pixel, { colour: -100 });
  assert.ok(grey[0] === grey[1] && grey[1] === grey[2]);
  const strong = recolour(pixel, { contrast: 100 });
  assert.ok(strong[0] > 200 && strong[2] < 50);
});
