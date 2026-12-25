import assert from "node:assert/strict";
import { test } from "node:test";
import { load, plain } from "./load.mjs";

const { shapesFrom, geometryFrom, positionFrom, geometryFromWKT, combine, unwrap, flatten } = load(
  "maps.js",
  ["shapesFrom", "geometryFrom", "positionFrom", "geometryFromWKT", "combine", "unwrap", "flatten"],
);

const POINT = { type: "Point", coordinates: [9.98, 53.54] };
const LINE = {
  type: "LineString",
  coordinates: [
    [0, 0],
    [1, 2],
  ],
};
const RING = [
  [0, 0],
  [4, 0],
  [4, 4],
  [0, 0],
];
const HOLE = [
  [2, 1],
  [3, 1],
  [3, 2],
  [2, 1],
];
const AREA = { type: "Polygon", coordinates: [RING, HOLE] };

test("a position copied from a map", () => {
  for (const text of ["53.54, 9.98", " 53.54 9.98 ", "53.54;9.98"]) {
    assert.deepEqual(plain(positionFrom(text)), POINT, text);
  }
  assert.deepEqual(plain(positionFrom("-33.9,-70")).coordinates, [-70, -33.9]);
  for (const text of ["", "53.54", "91, 0", "0, 181", "53,54, 9,98", "Hamburg"]) {
    assert.equal(positionFrom(text), null, text);
  }
});

test("WKT", () => {
  const shapes = {
    "POINT (9.98 53.54)": POINT,
    "SRID=4326;Point(9.98 53.54)": POINT,
    "LINESTRING (0 0, 1 2)": LINE,
    "POLYGON ((0 0, 4 0, 4 4, 0 0), (2 1, 3 1, 3 2, 2 1))": AREA,
    "MULTIPOINT (0 0, 1 2)": { type: "MultiPoint", coordinates: LINE.coordinates },
    "MULTIPOINT ((0 0), (1 2))": { type: "MultiPoint", coordinates: LINE.coordinates },
    "MULTILINESTRING ((0 0, 1 2))": { type: "MultiLineString", coordinates: [LINE.coordinates] },
    "MULTIPOLYGON (((0 0, 4 0, 4 4, 0 0)))": { type: "MultiPolygon", coordinates: [[RING]] },
  };
  for (const [text, geometry] of Object.entries(shapes)) {
    assert.deepEqual(plain(geometryFromWKT(text)), geometry, text);
  }
  for (const text of ["", "POINT", "POINT (1 2 3)", "CIRCLE (1 2)", "SRID=3857;POINT (1 2)"]) {
    assert.equal(geometryFromWKT(text), null, text);
  }
});

test("a shape stays the same when it's drawn and read again", () => {
  for (const geometry of [POINT, LINE, AREA]) {
    const [shape] = shapesFrom(geometry);
    assert.deepEqual(plain(geometryFrom(shape)), geometry);
  }
  const all = { type: "GeometryCollection", geometries: [POINT, LINE, AREA] };
  assert.deepEqual(plain(combine(shapesFrom(all), "GEOMETRY")), all);
  assert.deepEqual(plain(shapesFrom(null)), []);
});

test("shapes are stored as the kind that the field holds", () => {
  const [point] = shapesFrom(POINT);
  assert.equal(combine([point], "POINT").type, "Point");
  assert.equal(combine([point], "MULTIPOINT").type, "MultiPoint");
  assert.equal(combine([point, point], "GEOMETRY").type, "MultiPoint");
  assert.equal(combine([point], "GEOMETRYCOLLECTION").type, "GeometryCollection");
});

test("a whole file, and heights", () => {
  const high = { type: "Point", coordinates: [9.98, 53.54, 12] };
  const feature = { type: "Feature", properties: {}, geometry: high };
  assert.deepEqual(plain(flatten(shapesFrom(unwrap(feature)))), plain(shapesFrom(POINT)));
  const all = { type: "FeatureCollection", features: [feature, feature] };
  assert.equal(shapesFrom(unwrap(all)).length, 2);
  assert.throws(() => flatten(shapesFrom({ type: "Point", coordinates: ["a", 1] })));
});
