// Shows a picture in full size, and edits it. Loaded after pictures.js and cropping.js. The
// words are in templates/backroom/_pictures.html.
(() => {
  const { Controller } = window.Stimulus;
  const { application, changed } = window.Backroom;
  const {
    clamp,
    frameOf,
    isMoving,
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
    shapeOf,
    shift,
    START,
    turn,
    WHOLE,
    writeFocus,
  } = window.Backroom.cropping;
  const { words, sizeOf, sourceOf, apply, shapesFor } = window.Backroom.pictures;

  class ViewerController extends Controller {
    static targets = [
      "title",
      "facts",
      "looking",
      "editing",
      "previous",
      "next",
      "editor",
      "back",
      "again",
      "apply",
      "stage",
      "image",
      "frame",
      "canvas",
      "crop",
      "focus",
      "note",
      "texts",
      "tools",
      "ratios",
      "size",
      "slider",
      "tiltShown",
      "focusTools",
      "sample",
    ];

    connect() {
      this.resize = new ResizeObserver(() => this.isEditing && this.draw());
      this.resize.observe(this.stageTarget);
    }

    disconnect() {
      this.resize.disconnect();
      this.release();
    }

    open(controller, isEditing, { box, files } = {}) {
      this.returnTo = document.activeElement;
      const gallery = controller.element.closest(".br-gallery");
      const all = gallery ? [...gallery.querySelectorAll(".br-file")] : [controller.element];
      this.files = files ?? all.map(({ brFile }) => brFile).filter((file) => file?.address);
      this.wantsBox = box?.closest("[data-field]")?.dataset.field;
      this.startedEditing = isEditing;
      this.element.showModal();
      this.show(this.files.indexOf(controller));
      if (isEditing) this.edit();
    }

    get file() {
      return this.files[this.index];
    }

    say(name) {
      this.noteTarget.hidden = !name;
      this.noteTarget.textContent = name ? words(name) : "";
    }

    // Looking

    show(index) {
      this.stop();
      this.index = (index + this.files.length) % this.files.length;
      const { file } = this;
      const image = this.imageTarget;
      this.stageTarget.classList.remove("br-zoomed");
      image.onerror = () => {
        image.hidden = true;
        this.say("unreadable");
      };
      image.hidden = false;
      image.src = file.address;
      image.alt = this.textsHere().get(file.altValue)?.value || file.name;
      const count = this.files.length > 1 ? `${this.index + 1} / ${this.files.length}  ` : "";
      this.titleTarget.textContent = `${count}${file.name}`;
      this.factsTarget.textContent = "";
      for (const button of [this.previousTarget, this.nextTarget]) {
        button.hidden = this.files.length < 2;
      }
      this.editorTarget.hidden = !file.isEditable;
      this.drawTexts();
    }

    measure() {
      const { naturalWidth: width, naturalHeight: height } = this.imageTarget;
      const size = this.file.file ? [sizeOf(this.file.file.size)] : [];
      // Drawings may not have a size.
      const pixels = width ? [`${width} × ${height}`] : [];
      this.factsTarget.textContent = [...pixels, ...size].join(", ");
    }

    // The boxes for the texts of this picture, by their name.
    textsHere() {
      const { file } = this;
      if (!file.element.closest(".br-tile")) {
        const alt = file.altValue && document.getElementsByName(file.altValue)[0];
        return new Map(alt ? [[alt.name, alt]] : []);
      }
      const boxes = file.home.querySelectorAll(
        ":scope > .br-field :is(input[type=text], textarea):not([data-trix-input])",
      );
      return new Map([...boxes].map((box) => [box.name, box]));
    }

    // The same boxes again, beside the picture. What's typed goes into both.
    drawTexts() {
      const texts = [...this.textsHere().values()].filter((box) => box.checkVisibility?.() ?? true);
      const lines = texts.map((box) => {
        const label = document.createElement("label");
        const copy = document.createElement(box.localName);
        if (box.localName === "input") copy.type = "text";
        copy.value = box.value;
        copy.disabled = box.disabled;
        copy.readOnly = box.readOnly;
        if (box.maxLength > 0) copy.maxLength = box.maxLength;
        copy.dataset.field = box.closest("[data-field]")?.dataset.field ?? "";
        copy.addEventListener("input", () => {
          box.value = copy.value;
          box.dispatchEvent(new Event("input", { bubbles: true }));
        });
        copy.addEventListener("change", () => changed(box));
        label.append(box.labels?.[0]?.textContent.trim() ?? "", copy);
        return label;
      });
      this.textsTarget.replaceChildren(...lines);
      const wanted = this.textsTarget.querySelector(
        `[data-field="${CSS.escape(this.wantsBox ?? "")}"]`,
      );
      wanted?.focus();
    }

    previous() {
      this.show(this.index - 1);
    }

    next() {
      this.show(this.index + 1);
    }

    zoom({ offsetX, offsetY }) {
      const { imageTarget: image, stageTarget: stage } = this;
      const [x, y] = [offsetX / image.clientWidth, offsetY / image.clientHeight];
      const isLarge = stage.classList.toggle("br-zoomed");
      if (!isLarge) return;
      stage.scrollTo(
        x * image.clientWidth - stage.clientWidth / 2,
        y * image.clientHeight - stage.clientHeight / 2,
      );
    }

    key(event) {
      const { key, target } = event;
      const isTyping = target.matches("input[type=text], textarea");
      if (this.isEditing) return this.editKey(event);
      if (key === "Enter" && target.matches("input[type=text]")) {
        // On to the same text of the next picture.
        event.preventDefault();
        this.wantsBox = target.dataset.field;
        changed(target);
        if (this.index < this.files.length - 1) this.next();
        else this.element.close();
        return;
      }
      if (isTyping || event.ctrlKey || event.metaKey || event.altKey) return;
      const isRtl = getComputedStyle(this.element).direction === "rtl";
      const steps = { ArrowRight: isRtl ? -1 : 1, ArrowLeft: isRtl ? 1 : -1 };
      if (!(key in steps) || this.files.length < 2) return;
      event.preventDefault();
      this.show(this.index + steps[key]);
    }

    // Escape, "Close" and "Cancel". Leaving the editor goes back to the picture.
    leave(event) {
      event.preventDefault();
      // Escape is easily pressed by mistake.
      const isEscape = event.type === "cancel";
      if (isEscape && this.isEditing && this.past.length) {
        if (!window.confirm(words("discard"))) return;
      }
      if (this.isEditing && !this.startedEditing) {
        this.show(this.index);
        this.editorTarget.focus();
      } else {
        this.element.close();
      }
    }

    closed() {
      this.stop();
      this.imageTarget.removeAttribute("src");
      const { returnTo } = this;
      if (returnTo?.isConnected) returnTo.focus();
      if (!this.wantsBox) return;
      const boxes = [...this.textsHere().values()];
      const last = boxes.find((box) => box.closest("[data-field]").dataset.field === this.wantsBox);
      // The button that led here goes away with the last missing text.
      requestAnimationFrame(() => {
        if (!returnTo?.checkVisibility?.()) last?.focus();
      });
    }

    // Editing

    async edit() {
      const { file: controller } = this;
      this.stop();
      this.say("");
      let source;
      let bitmap;
      try {
        source = await sourceOf(controller);
        if (await isMoving(source.file)) return this.say("moving");
        bitmap = await createImageBitmap(source.file);
      } catch {
        return this.say("unreadable");
      }
      // Someone was quicker, and closed it or went on.
      if (!this.element.open || this.file !== controller) return bitmap.close();
      this.source = source;
      this.bitmap = bitmap;
      // Moving a slider draws the picture again each time, so do that with a small one.
      const scale = Math.min(1, 1400 / Math.max(bitmap.width, bitmap.height));
      this.small = document.createElement("canvas");
      this.small.width = Math.max(1, Math.round(bitmap.width * scale));
      this.small.height = Math.max(1, Math.round(bitmap.height * scale));
      const context = this.small.getContext("2d");
      context.imageSmoothingQuality = "high";
      context.drawImage(bitmap, 0, 0, this.small.width, this.small.height);
      const place = controller.focusInput ? controller.focusInput.value || "50% 50%" : "";
      this.state = {
        ...source.state,
        focus: readFocus(place, bitmap, source.state),
        shape: "free",
      };
      this.placeAtStart = place;
      this.focusAtStart = this.state.focus;
      this.past = [];
      this.future = [];
      this.isEditing = true;
      this.element.classList.add("br-editing");
      this.imageTarget.hidden = this.textsTarget.hidden = this.lookingTarget.hidden = true;
      this.frameTarget.hidden = this.toolsTarget.hidden = this.editingTarget.hidden = false;
      this.focusTarget.hidden = this.focusToolsTarget.hidden = !this.state.focus;
      this.drawRatios();
      const shapes = shapesFor(controller);
      const isFree = shapes.some(([_, shape]) => shape === "free");
      // The project wants one of these, so start with it.
      if (!isFree && isWhole(this.state.crop)) this.reshape(shapes[0][1]);
      else if (!isFree) this.state.shape = this.nearest(shapes);
      this.draw();
      this.cropTarget.focus();
    }

    // Which of the shapes the crop has already.
    nearest(shapes) {
      const { width, height } = outputSize(this.bitmap, this.state);
      const off = (shape) => Math.abs(Math.log(width / height / (shapeOf(shape) || 1)));
      return shapes.map(([_, shape]) => shape).sort((a, b) => off(a) - off(b))[0];
    }

    stop() {
      this.isEditing = false;
      this.dragging = null;
      this.say("");
      this.element.classList.remove("br-editing");
      this.frameTarget.hidden = this.toolsTarget.hidden = this.editingTarget.hidden = true;
      this.textsTarget.hidden = this.lookingTarget.hidden = false;
      this.release();
    }

    release() {
      this.bitmap?.close();
      if (this.small) this.small.width = this.small.height = 0;
      this.bitmap = this.small = this.source = null;
    }

    get frame() {
      return frameOf(this.bitmap, this.state);
    }

    // Every change goes through here, so that it can be undone.
    change(values, { isPassing = false } = {}) {
      const next = { ...this.state, ...values };
      if (!isPassing) this.remember();
      this.state = next;
      this.draw();
    }

    remember(state = this.state) {
      if (this.past.at(-1) === state) return;
      this.past.push(state);
      this.future = [];
    }

    back() {
      if (!this.past.length) return;
      this.future.push(this.state);
      this.state = this.past.pop();
      this.draw();
    }

    again() {
      if (!this.future.length) return;
      this.past.push(this.state);
      this.state = this.future.pop();
      this.draw();
    }

    reset() {
      const { focus } = this.state;
      const [[, shape]] = shapesFor(this.file);
      this.change({ ...START, focus, shape: "free" });
      if (shapeOf(shape)) this.reshape(shape);
    }

    drawRatios() {
      const { free, whole } = this.ratiosTarget.dataset;
      const shapes = [...shapesFor(this.file)];
      const names = { free, whole };
      if (shapes.some(([_, shape]) => shape === "free")) shapes.splice(1, 0, ["", "whole"]);
      const buttons = shapes.map(([label, shape]) => {
        const button = document.createElement("button");
        button.type = "button";
        button.dataset.shape = shape;
        button.textContent = label || names[shape] || shape;
        button.addEventListener("click", () => this.reshape(shape));
        return button;
      });
      this.ratiosTarget.replaceChildren(...buttons);
    }

    // The shape the crop has to keep, or 0.
    get shape() {
      const { shape } = this.state;
      if (shape === "whole") return this.frame.width / this.frame.height;
      return shapeOf(shape);
    }

    reshape(shape) {
      if (shape === "free") return this.change({ shape });
      const { focus, crop } = this.state;
      const middle = [crop.x + crop.w / 2, crop.y + crop.h / 2];
      const wanted = shape === "whole" ? this.frame.width / this.frame.height : shapeOf(shape);
      const around = focus && this.hasOwnFocus ? placeOf(focus, this.bitmap, this.state) : middle;
      this.change({ shape, crop: largest(this.frame, wanted, around) });
    }

    // Whether someone chose the point, rather than the middle we start with.
    get hasOwnFocus() {
      return Boolean(this.file.focusInput?.value) || this.state.focus !== this.focusAtStart;
    }

    turnRight() {
      this.change(this.keepShape(turn(this.state)));
    }

    turnLeft() {
      this.change(this.keepShape(turn(turn(turn(this.state)))));
    }

    // A turned 16:9 is 9:16, which isn't what was asked for.
    keepShape(state) {
      const wanted = shapeOf(state.shape);
      if (!wanted) return state;
      const { x, y, w, h } = state.crop;
      const crop = largest(frameOf(this.bitmap, state), wanted, [x + w / 2, y + h / 2]);
      return { ...state, crop };
    }

    flip() {
      this.change(mirrored(this.state));
    }

    slide({ target }) {
      this.before ??= this.state;
      this.change({ [target.name]: Number(target.value) }, { isPassing: true });
    }

    settle() {
      if (this.before) this.remember(this.before);
      this.before = null;
      this.draw();
    }

    editKey(event) {
      const { key, target } = event;
      if ((event.ctrlKey || event.metaKey) && ["z", "y"].includes(key.toLowerCase())) {
        event.preventDefault();
        if (key.toLowerCase() === "y" || event.shiftKey) this.again();
        else this.back();
        return;
      }
      const steps = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
      if (key === "Enter" && target === this.cropTarget) this.apply();
      if (!(key in steps)) return;
      const [dx, dy] = steps[key].map((step) => step / 100);
      if (target === this.cropTarget) {
        event.preventDefault();
        const { crop } = this.state;
        const next = event.shiftKey
          ? pull(
              crop,
              this.shape ? "se" : dx ? "e" : "s",
              ...this.pulled(dx, dy),
              this.frame,
              this.shape,
            )
          : shift(crop, dx, dy);
        this.change({ crop: next });
      } else if (target === this.focusTarget) {
        event.preventDefault();
        const [x, y] = placeOf(this.state.focus, this.bitmap, this.state);
        this.pointAt(x + dx, y + dy, false);
      }
    }

    // With a fixed shape, making it smaller takes both sides.
    pulled(dx, dy) {
      const step = dx || dy;
      return this.shape ? [step, step] : [dx, dy];
    }

    // Dragging

    grab(event) {
      if (event.button) return;
      event.preventDefault();
      this.cropTarget.focus();
      this.start(event, event.target.dataset.edge ?? "move");
    }

    grabFocus(event) {
      if (event.button) return;
      event.preventDefault();
      event.stopPropagation();
      this.focusTarget.focus();
      this.start(event, "focus");
    }

    start(event, kind) {
      const box = this.canvasTarget.getBoundingClientRect();
      this.element.setPointerCapture(event.pointerId);
      this.dragging = { kind, box, x: event.clientX, y: event.clientY, state: this.state };
    }

    drag({ clientX, clientY }) {
      const { dragging } = this;
      if (!dragging) return;
      const { kind, box, x, y, state } = dragging;
      const [dx, dy] = [(clientX - x) / box.width, (clientY - y) / box.height];
      if (kind === "focus") {
        this.pointAt((clientX - box.left) / box.width, (clientY - box.top) / box.height, true);
      } else if (kind === "move") {
        this.change({ crop: shift(state.crop, dx, dy) }, { isPassing: true });
      } else {
        const crop = pull(state.crop, kind, dx, dy, this.frame, this.shape);
        this.change({ crop }, { isPassing: true });
      }
    }

    drop() {
      const { dragging } = this;
      this.dragging = null;
      if (dragging && dragging.state !== this.state) this.remember(dragging.state);
      if (dragging) this.draw();
    }

    // Within the part that's kept.
    pointAt(x, y, isPassing) {
      const { crop } = this.state;
      const { width, height } = this.frame;
      const place = [clamp(x, crop.x, crop.x + crop.w), clamp(y, crop.y, crop.y + crop.h)];
      const [u, v] = moveBack(
        matrixOf(this.bitmap, this.state),
        place[0] * width,
        place[1] * height,
      );
      this.change({ focus: [u / this.bitmap.width, v / this.bitmap.height] }, { isPassing });
    }

    // Drawing

    draw() {
      cancelAnimationFrame(this.waiting);
      this.waiting = requestAnimationFrame(() => this.isEditing && this.redraw());
    }

    redraw() {
      const { state, frame, small } = this;
      const { crop } = state;
      const style = getComputedStyle(this.stageTarget);
      const room = {
        width: this.stageTarget.clientWidth - 2 * Number.parseFloat(style.paddingLeft),
        height: this.stageTarget.clientHeight - 2 * Number.parseFloat(style.paddingTop),
      };
      const scale = Math.min(room.width / frame.width, room.height / frame.height);
      const [width, height] = [frame.width * scale, frame.height * scale];
      const sharp = Math.min(window.devicePixelRatio || 1, 2);
      Object.assign(this.frameTarget.style, { width: `${width}px`, height: `${height}px` });
      const shown = { width: Math.round(width * sharp), height: Math.round(height * sharp) };
      if (shown.width < 1 || shown.height < 1) return;
      const look = JSON.stringify([shown, { ...state, crop: 0, focus: 0, shape: 0 }]);
      if (look !== this.look || this.lookOf !== small)
        paint(this.canvasTarget, small, state, shown, WHOLE);
      Object.assign(this, { look, lookOf: small });
      Object.assign(this.cropTarget.style, {
        left: `${crop.x * 100}%`,
        top: `${crop.y * 100}%`,
        width: `${crop.w * 100}%`,
        height: `${crop.h * 100}%`,
      });
      this.cropTarget.toggleAttribute("data-fixed", Boolean(this.shape));
      const made = outputSize(this.bitmap, state, this.file.maxValue);
      this.sizeTarget.textContent = `${made.width} × ${made.height}`;
      for (const button of this.ratiosTarget.children) {
        button.setAttribute("aria-pressed", button.dataset.shape === state.shape);
      }
      for (const slider of this.sliderTargets) {
        if (slider !== document.activeElement || !this.before) slider.value = state[slider.name];
      }
      this.tiltShownTarget.textContent = `${state.tilt.toFixed(1)}°`;
      const { activeElement: focused } = document;
      this.backTarget.disabled = !this.past.length;
      this.againTarget.disabled = !this.future.length;
      // A button that's switched off loses the focus, and the keyboard its place.
      if (focused === this.backTarget && focused.disabled) this.againTarget.focus();
      else if (focused === this.againTarget && focused.disabled) this.backTarget.focus();
      if (state.focus) this.drawFocus();
    }

    drawFocus() {
      const { state, frame, small, bitmap } = this;
      const { crop } = state;
      const [x, y] = placeOf(state.focus, bitmap, state);
      Object.assign(this.focusTarget.style, { left: `${x * 100}%`, top: `${y * 100}%` });
      // As "object-fit: cover" and "object-position" would show it.
      const [u, v] = writeFocus(state.focus, bitmap, state).split(" ").map(Number.parseFloat);
      const part = { width: crop.w * frame.width, height: crop.h * frame.height };
      for (const canvas of this.sampleTargets) {
        const { w, h } = largest(part, Number(canvas.dataset.ratio));
        const seen = {
          x: crop.x + ((1 - w) * u * crop.w) / 100,
          y: crop.y + ((1 - h) * v * crop.h) / 100,
          w: w * crop.w,
          h: h * crop.h,
        };
        const ratio = Number(canvas.dataset.ratio);
        const height = ratio > 1 ? 110 : 150;
        paint(canvas, small, state, { width: Math.round(height * ratio), height }, seen);
      }
    }

    async apply() {
      if (this.applyTarget.disabled) return;
      this.applyTarget.disabled = true;
      const { file: controller, source, bitmap, state } = this;
      const { file, isStored } = source;
      // Without the point, if the project has nowhere to put it or nobody chose one.
      const { focus: point, shape: _, ...edit } = state;
      const focus = point && this.hasOwnFocus ? point : null;
      try {
        const isDone = await apply(controller, { file, isStored, state: edit, bitmap, focus });
        if (!isDone) return this.say("noRoom");
      } finally {
        this.applyTarget.disabled = false;
      }
      if (this.startedEditing) this.element.close();
      else this.show(this.index);
    }
  }

  application.register("br-viewer", ViewerController);
})();
