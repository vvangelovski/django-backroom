// What a picture looks like after it was cropped, turned and straightened, and drawing that.
// Knows nothing about the page. Used by pictures.js.
(() => {
  // Shapes and places. A crop is a part of the frame: { x, y, w, h }, each from 0 to 1. The
  // frame is the picture as it was turned, before it was straightened.

  const WHOLE = { x: 0, y: 0, w: 1, h: 1 };
  const START = { turns: 0, flip: false, tilt: 0, crop: WHOLE, light: 0, contrast: 0, colour: 0 };

  // "16:9" as a number, or nothing for "free".
  function shapeOf(ratio) {
    const [, width, height] = /^([\d.]+):([\d.]+)$/.exec(ratio ?? "") ?? [];
    return width && Number(height) ? width / height : 0;
  }

  const clamp = (value, low, high) => Math.min(Math.max(value, low), high);

  function frameOf({ width, height }, { turns }) {
    return turns % 2 ? { width: height, height: width } : { width, height };
  }

  // From a point of the picture to one of the frame, both in pixels from the top left. As
  // in a canvas: x becomes a * x + c * y + e. A tilted picture grows until it has no
  // empty corners.
  function matrixOf(size, state) {
    const frame = frameOf(size, state);
    const tilt = (state.tilt * Math.PI) / 180;
    const [sin, cos] = [Math.sin(Math.abs(tilt)), Math.cos(tilt)];
    const long = Math.max(frame.width / frame.height, frame.height / frame.width);
    const scale = cos + sin * long;
    const [turnSin, turnCos] = [
      [0, 1],
      [1, 0],
      [0, -1],
      [-1, 0],
    ][state.turns];
    const mirror = state.flip ? -1 : 1;
    // Turned, then mirrored, then tilted.
    const [a, b, c, d] = [mirror * turnCos, turnSin, -mirror * turnSin, turnCos];
    const [s, t] = [Math.sin(tilt) * scale, Math.cos(tilt) * scale];
    const m = [a * t - b * s, a * s + b * t, c * t - d * s, c * s + d * t];
    const [x, y] = [size.width / 2, size.height / 2];
    return [...m, frame.width / 2 - m[0] * x - m[2] * y, frame.height / 2 - m[1] * x - m[3] * y];
  }

  function move([a, b, c, d, e, f], x, y) {
    return [a * x + c * y + e, b * x + d * y + f];
  }

  function moveBack([a, b, c, d, e, f], x, y) {
    const whole = a * d - b * c;
    return [(d * (x - e) - c * (y - f)) / whole, (a * (y - f) - b * (x - e)) / whole];
  }

  // The largest part with a shape, around a point of the frame.
  function largest(frame, shape, [x, y] = [0.5, 0.5]) {
    const wide = (shape * frame.height) / frame.width;
    const [w, h] = wide > 1 ? [1, 1 / wide] : [wide, 1];
    return { x: clamp(x - w / 2, 0, 1 - w), y: clamp(y - h / 2, 0, 1 - h), w, h };
  }

  const SMALLEST = 0.04;

  // Pulls an edge or a corner: "n", "se" and so on. With a shape, the crop keeps it.
  function pull(crop, edge, dx, dy, frame, shape) {
    let [left, top, right, bottom] = [crop.x, crop.y, crop.x + crop.w, crop.y + crop.h];
    if (edge.includes("w")) left = clamp(left + dx, 0, right - SMALLEST);
    if (edge.includes("e")) right = clamp(right + dx, left + SMALLEST, 1);
    if (edge.includes("n")) top = clamp(top + dy, 0, bottom - SMALLEST);
    if (edge.includes("s")) bottom = clamp(bottom + dy, top + SMALLEST, 1);
    let [w, h] = [right - left, bottom - top];
    if (shape) {
      const wide = (shape * frame.height) / frame.width;
      // The side that was pulled further decides, as far as there's room.
      const wanted = Math.max(w, h * wide);
      const roomX = edge.includes("w") ? right : 1 - left;
      const roomY = edge.includes("n") ? bottom : 1 - top;
      w = Math.min(wanted, roomX, roomY * wide);
      h = w / wide;
      if (edge.includes("w")) left = right - w;
      if (edge.includes("n")) top = bottom - h;
    }
    return { x: left, y: top, w, h };
  }

  function shift(crop, dx, dy) {
    const [x, y] = [clamp(crop.x + dx, 0, 1 - crop.w), clamp(crop.y + dy, 0, 1 - crop.h)];
    return { ...crop, x, y };
  }

  // A quarter to the right, as the person sees it.
  function turn(state) {
    const { x, y, w, h } = state.crop;
    const turns = (state.turns + (state.flip ? 3 : 1)) % 4;
    return { ...state, turns, crop: { x: 1 - y - h, y: x, w: h, h: w } };
  }

  function mirrored(state) {
    const { x, w } = state.crop;
    const crop = { ...state.crop, x: 1 - x - w };
    return { ...state, flip: !state.flip, tilt: -state.tilt || 0, crop };
  }

  const isWhole = ({ x, y, w, h }) => x < 1e-3 && y < 1e-3 && w > 0.999 && h > 0.999;

  function isUnchanged({ turns, flip, tilt, crop, light, contrast, colour }) {
    return !turns && !flip && !tilt && !light && !contrast && !colour && isWhole(crop);
  }

  // Pixels

  // Phones refuse a canvas with more pixels than this.
  const MOST_PIXELS = 4096 * 4096;

  // The size a crop comes out in.
  function outputSize(size, state, max = Infinity) {
    const frame = frameOf(size, state);
    const [width, height] = [frame.width * state.crop.w, frame.height * state.crop.h];
    const scale = Math.min(
      1,
      (max || Infinity) / Math.max(width, height),
      Math.sqrt(MOST_PIXELS / (width * height)),
    );
    return {
      width: Math.max(1, Math.round(width * scale)),
      height: Math.max(1, Math.round(height * scale)),
    };
  }

  // Changes the colours in place. Each setting goes from -100 to 100.
  function recolour(data, { light, contrast, colour }) {
    if (!light && !contrast && !colour) return;
    // Brightness bends the middle, so that black stays black and white stays white.
    const gamma = 2 ** (-light / 100);
    const steep = contrast < 0 ? 1 + contrast / 200 : 1 + contrast / 100;
    const levels = new Float32Array(256);
    for (let i = 0; i < 256; i++) {
      levels[i] = clamp(((i / 255) ** gamma - 0.5) * steep + 0.5, 0, 1) * 255;
    }
    const strength = 1 + colour / 100;
    for (let i = 0; i < data.length; i += 4) {
      const [red, green, blue] = [levels[data[i]], levels[data[i + 1]], levels[data[i + 2]]];
      const grey = 0.2126 * red + 0.7152 * green + 0.0722 * blue;
      // These arrays round and clamp by themselves.
      data[i] = grey + (red - grey) * strength;
      data[i + 1] = grey + (green - grey) * strength;
      data[i + 2] = grey + (blue - grey) * strength;
    }
  }

  // Draws the part that a crop keeps, or all of it, into a canvas of this size.
  function paint(canvas, bitmap, state, { width, height }, crop = state.crop) {
    canvas.width = width;
    canvas.height = height;
    const context = canvas.getContext("2d", { willReadFrequently: true });
    const frame = frameOf(bitmap, state);
    const [x, y] = [width / (crop.w * frame.width), height / (crop.h * frame.height)];
    context.imageSmoothingQuality = "high";
    context.setTransform(x, 0, 0, y, -crop.x * frame.width * x, -crop.y * frame.height * y);
    context.transform(...matrixOf(bitmap, state));
    context.drawImage(bitmap, 0, 0);
    if (state.light || state.contrast || state.colour) {
      const pixels = context.getImageData(0, 0, width, height);
      recolour(pixels.data, state);
      context.putImageData(pixels, 0, 0);
    }
  }

  // A picture that moves would come out as its first moment.
  async function isMoving(file) {
    if (file.type === "image/gif") return true;
    if (!["image/webp", "image/png"].includes(file.type)) return false;
    const start = new Uint8Array(await file.slice(0, 65536).arrayBuffer());
    const text = new TextDecoder("latin1").decode(start);
    return /ANIM|acTL/.test(text);
  }

  const TYPES = { "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp" };

  // Its name, with the ending that goes with what's in it.
  function renamed(name, type) {
    const [, stem, ending] = /^(.*?)(?:\.([^.]*))?$/s.exec(name);
    const isRight =
      type === "image/jpeg" ? /^jpe?g$/i.test(ending) : ending?.toLowerCase() === TYPES[type];
    return isRight ? name : `${stem || "picture"}.${TYPES[type]}`;
  }

  async function save(canvas, { name, type }) {
    const wanted = type in TYPES ? type : "image/jpeg";
    const blob = await new Promise((done) => canvas.toBlob(done, wanted, 0.92));
    // Give the memory back at once, which matters on phones.
    canvas.width = canvas.height = 0;
    if (!blob) return null;
    // Some browsers can't write every kind, and make a PNG instead.
    return new File([blob], renamed(name, blob.type), {
      type: blob.type,
      lastModified: Date.now(),
    });
  }

  async function fit(file, max) {
    if (!(file.type in TYPES) || (await isMoving(file))) return file;
    const bitmap = await createImageBitmap(file);
    try {
      if (Math.max(bitmap.width, bitmap.height) <= max) return file;
      const canvas = document.createElement("canvas");
      paint(canvas, bitmap, START, outputSize(bitmap, START, max));
      return (await save(canvas, file)) ?? file;
    } finally {
      bitmap.close();
    }
  }

  // The point that matters most: from what's stored to a point of the original, and back.

  function readFocus(text, size, state) {
    const [, x, y] = /^([\d.]+)% ([\d.]+)%$/.exec(text ?? "") ?? [];
    if (!x) return null;
    const frame = frameOf(size, state);
    const { crop } = state;
    const [left, top] = [
      (crop.x + (x / 100) * crop.w) * frame.width,
      (crop.y + (y / 100) * crop.h) * frame.height,
    ];
    const [u, v] = moveBack(matrixOf(size, state), left, top);
    return [u / size.width, v / size.height];
  }

  function placeOf(focus, size, state) {
    const frame = frameOf(size, state);
    const [x, y] = move(matrixOf(size, state), focus[0] * size.width, focus[1] * size.height);
    return [x / frame.width, y / frame.height];
  }

  function writeFocus(focus, size, state) {
    if (!focus) return "";
    const [x, y] = placeOf(focus, size, state);
    const { crop } = state;
    const share = (value) => `${Math.round(clamp(value, 0, 1) * 1000) / 10}%`;
    return `${share((x - crop.x) / crop.w)} ${share((y - crop.y) / crop.h)}`;
  }

  window.Backroom.cropping = {
    clamp,
    fit,
    frameOf,
    isMoving,
    isUnchanged,
    isWhole,
    largest,
    matrixOf,
    mirrored,
    moveBack,
    outputSize,
    paint,
    placeOf,
    pull,
    readFocus,
    save,
    shapeOf,
    shift,
    START,
    turn,
    WHOLE,
    writeFocus,
  };
})();
