// Files and pictures in forms: dropping them, keeping them, and the editor. Loaded after
// forms.js. The words are in templates/backroom/_pictures.html.
(() => {
  const { Controller } = window.Stimulus;
  const { application, own } = window.Backroom;

  const changed = (element) => element.dispatchEvent(new Event("change", { bubbles: true }));
  const viewer = () => document.getElementById("br-pictures");
  const words = (name, value) => (viewer()?.dataset[name] ?? "").replace("%s", () => value);

  // Says something in a line below an element. Without words, takes the line away.
  function tell(element, lines) {
    element.querySelector(":scope > [data-told]")?.remove();
    const text = [lines].flat().filter(Boolean).join(" ");
    if (!text) return;
    const line = document.createElement("p");
    line.className = "br-problem";
    line.role = "status";
    line.dataset.told = "";
    line.textContent = text;
    element.append(line);
  }

  // Files

  function put(input, ...files) {
    const holder = new DataTransfer();
    for (const file of files) holder.items.add(file);
    input.files = holder.files;
  }

  // Whether a box takes this file, by its "accept": "image/*,.pdf".
  function accepts(accept, { name, type }) {
    const kinds = (accept ?? "").toLowerCase().split(",");
    const wanted = kinds.map((kind) => kind.trim()).filter(Boolean);
    if (!wanted.length) return true;
    return wanted.some((kind) => {
      if (kind.startsWith(".")) return name.toLowerCase().endsWith(kind);
      if (kind.endsWith("/*")) return type.startsWith(kind.slice(0, -1));
      return type === kind;
    });
  }

  // The same for a box, which also knows what the server can't open: a photo from an iPhone is
  // "image/heic", and without this, it would only be refused after everything was sent.
  function takes(input, file) {
    const ending = /\.[^.]*$/.exec(file.name.toLowerCase())?.[0];
    return accepts(input.accept, file) && !input.dataset.refuses?.split(",").includes(ending);
  }

  function sizeOf(bytes) {
    const [size, unit] = bytes < 1e6 ? [bytes / 1e3, "kilobyte"] : [bytes / 1e6, "megabyte"];
    const format = { style: "unit", unit, maximumFractionDigits: size < 10 ? 1 : 0 };
    return new Intl.NumberFormat(document.documentElement.lang || undefined, format).format(
      Math.max(size, 0.1),
    );
  }

  const hasFiles = (event) => event.dataTransfer?.types.includes("Files");

  // The files of a drop, also those in folders. The browser takes them away once this
  // event is over, so ask for all of them at once.
  function dropped({ dataTransfer }) {
    const entries = [...dataTransfer.items].map((item) => item.webkitGetAsEntry?.());
    if (!entries.some((entry) => entry?.isDirectory))
      return Promise.resolve([...dataTransfer.files]);
    return Promise.all(entries.filter(Boolean).map(filesIn)).then((found) => found.flat());
  }

  async function filesIn(entry) {
    if (entry.isFile) {
      return new Promise((done) =>
        entry.file(
          (file) => done([file]),
          () => done([]),
        ),
      );
    }
    const reader = entry.createReader();
    const found = [];
    // It hands out a hundred at a time.
    for (;;) {
      const some = await new Promise((done) => reader.readEntries(done, () => done([])));
      if (!some.length) break;
      found.push(...some);
    }
    const files = await Promise.all(found.map(filesIn));
    const shown = files.flat().filter(({ name }) => !name.startsWith("."));
    return shown.sort(byName);
  }

  const collator = new Intl.Collator(undefined, { numeric: true });
  const byName = (a, b) => collator.compare(a.name, b.name);

  // The same file chosen again, which is easily done with a folder full of them. What we made
  // of one still counts as that one.
  const marks = new WeakMap();
  function markOf(file) {
    const { name, size, lastModified } = file;
    return marks.get(file) ?? `${name}/${size}/${lastModified}`;
  }

  // Of the files someone chose, those that a form has room for, and why not the others.
  function sift(files, { fits, taken = [], room = Infinity, limit = Infinity }) {
    const seen = new Set(taken);
    const left = { refused: [], doubles: 0, full: 0, tooMany: 0 };
    const fitting = files.filter((file) => {
      if (!fits(file)) return void left.refused.push(file.name);
      const mark = markOf(file);
      if (seen.has(mark)) return void left.doubles++;
      seen.add(mark);
      return true;
    });
    const inRoom = fitting.slice(0, Math.max(room, 0));
    left.full = fitting.length - inRoom.length;
    const use = inRoom.slice(0, Math.max(limit, 0));
    left.tooMany = inRoom.length - use.length;
    return { use, left };
  }

  function chosenIn(form) {
    const inputs = [...own(form).elements].filter((element) => element.type === "file");
    return inputs.flatMap((input) => [...input.files]);
  }

  // Making pictures smaller takes a moment, and the form waits for it.

  const working = new Set();
  let queue = Promise.resolve();

  // One after the other: thirty photos at once are more than a phone can hold.
  function later(work) {
    const job = queue.then(work).catch(() => {});
    queue = job;
    working.add(job);
    job.finally(() => working.delete(job));
    return job;
  }

  document.addEventListener(
    "submit",
    async (event) => {
      const { target: form, submitter } = event;
      if (!working.size || own(form).method !== "post") return;
      event.preventDefault();
      event.stopImmediatePropagation();
      while (working.size) {
        showProgress(form, words("preparing", working.size));
        await Promise.race(working);
      }
      showProgress(form, "");
      if (form.isConnected) form.requestSubmit(submitter?.isConnected ? submitter : null);
    },
    true,
  );

  function showProgress(form, text) {
    let line = form.querySelector("[data-progress]");
    if (!text) return line?.remove();
    if (!line) {
      line = document.createElement("span");
      line.role = "status";
      line.className = "br-sending";
      line.dataset.progress = "";
      form.querySelector(".br-form-buttons")?.append(line);
    }
    line.textContent = text;
  }

  // A form that comes back with a mistake is a new page, whose file boxes are empty. Turbo
  // draws it without leaving this one, so the files are still here to put back.

  let kept = null;

  document.addEventListener("turbo:before-fetch-request", ({ target, detail }) => {
    if (!(target instanceof HTMLFormElement) || own(target).method !== "post") return;
    detail.fetchOptions.headers["X-Backroom-Keeps-Files"] = "1";
  });

  document.addEventListener("turbo:submit-start", ({ target }) => {
    kept = new Map();
    for (const input of own(target).elements) {
      if (input.type === "file" && input.files.length) kept.set(input.name, [...input.files]);
    }
    const files = [...kept.values()].flat();
    const total = files.reduce((sum, { size }) => sum + size, 0);
    if (total < 2e6) return;
    const count = files.length > 1 ? [words("files", files.length)] : [];
    showProgress(target, words("sending", [...count, sizeOf(total)].join(", ")));
  });

  document.addEventListener("turbo:submit-end", ({ target, detail }) => {
    showProgress(target, "");
    if (detail.success) kept = null;
  });

  document.addEventListener("turbo:render", () => {
    for (const line of document.querySelectorAll("[data-kept]")) putBack(line);
    kept = null;
    forgetAddresses();
  });

  function putBack(line) {
    const { kept: name, file, size } = line.dataset;
    const input = document.getElementsByName(name)[0];
    // A box for several files gives Django the last one.
    const fits = (files) => files?.at(-1).name === file && files.at(-1).size === Number(size);
    // Rows get other numbers if someone else deleted one meanwhile.
    const files = [kept?.get(name), ...(kept?.values() ?? [])].find(fits);
    if (!files || !input) {
      line.hidden = false;
      return;
    }
    line.remove();
    put(input, ...files);
    changed(input);
  }

  // What the editor did to a file, so that it can start from the original again.
  const edits = new WeakMap();

  // Files that were made small enough, or are being made so.
  const fitted = new WeakSet();

  // Files whose point is known: what we made of another, and what someone chose before.
  const settled = new WeakSet();

  // For what we make of a file, so that it's still taken for the same picture.
  function follows(made, file) {
    marks.set(made, markOf(file));
    fitted.add(made);
    settled.add(made);
  }

  // The picture of a file, once for each. The browser holds on to it until it's told.
  const addresses = new Map();
  function addressOf(file) {
    if (!addresses.has(file)) addresses.set(file, URL.createObjectURL(file));
    return addresses.get(file);
  }

  function forgetAddresses() {
    const inputs = [...document.querySelectorAll("input[type=file]")];
    const inUse = new Set(inputs.flatMap((input) => [...input.files]));
    for (const [file, address] of addresses) {
      if (inUse.has(file)) continue;
      URL.revokeObjectURL(address);
      addresses.delete(file);
    }
  }

  class FileController extends Controller {
    static targets = [
      "picture",
      "current",
      "stored",
      "storedName",
      "chosen",
      "preview",
      "name",
      "input",
      "open",
      "edit",
      "remove",
      "undo",
    ];
    static values = {
      image: Boolean,
      edit: Boolean,
      max: Number,
      ratios: String,
      alt: String,
      focus: String,
      // What's stored for it, or nothing.
      point: String,
    };

    connect() {
      this.element.brFile = this;
      const { storedTarget: image } = this.hasStoredTarget ? this : {};
      if (image?.complete && !image.naturalWidth && image.src) this.hide(image);
      // A new row gets its file before this is there to hear of it.
      if (this.file) this.choose();
      this.focusPicture();
    }

    get file() {
      return this.hasInputTarget ? this.inputTarget.files[0] : undefined;
    }

    // Where the picture can be read from. Not the small version.
    get address() {
      if (this.file) return addressOf(this.file);
      return this.hasCurrentTarget ? this.currentTarget.href : "";
    }

    get name() {
      if (this.file) return this.file.name;
      return this.hasStoredNameTarget ? this.storedNameTarget.textContent.trim() : "";
    }

    get isEditable() {
      return this.editValue && this.hasInputTarget && !this.inputTarget.disabled;
    }

    get focusInput() {
      return this.focusValue && document.getElementsByName(this.focusValue)[0];
    }

    // The row or form that this file belongs to.
    get home() {
      return this.element.closest("[data-br-inline-target=item], form") ?? this.element;
    }

    ask() {
      this.inputTarget.click();
    }

    choose() {
      const { file } = this;
      this.told(file && !takes(this.inputTarget, file) && words("refused", file.name));
      if (file && !settled.has(file)) {
        // Another picture, so what mattered in the last one says nothing about it.
        settled.add(file);
        setFocus(this, "");
      }
      this.draw();
      if (file && this.maxValue && !fitted.has(file)) this.shrink(file);
    }

    told(text) {
      tell(this.element, text);
    }

    // Takes a file from anywhere: dropped, pasted or made by the editor.
    take(file) {
      put(this.inputTarget, ...(file ? [file] : []));
      changed(this.inputTarget);
    }

    undo() {
      this.take(null);
      setFocus(this, this.pointValue);
      this.leaveRow();
      this.openTarget.focus();
      if (this.hasInputTarget) this.inputTarget.focus();
    }

    // A new row with nothing in it any more isn't sent, as if nobody had touched it.
    leaveRow() {
      const row = this.element.closest("[data-br-inline-target=item]:not([data-saved])");
      const isAsItWas = (box) => {
        if (box.options)
          return [...box.options].every((one) => one.selected === one.defaultSelected);
        return box.type === "file"
          ? !box.files.length
          : box.value === box.defaultValue && box.checked === box.defaultChecked;
      };
      if ([...(row?.querySelectorAll("input, select, textarea") ?? [])].every(isAsItWas)) {
        delete row?.dataset.touched;
      }
    }

    draw() {
      const { file } = this;
      const isPicture = Boolean(this.imageValue && file?.type.startsWith("image/"));
      if (this.hasChosenTarget) {
        this.chosenTarget.hidden = !isPicture;
        this.previewTarget.hidden = false;
        if (isPicture) this.previewTarget.src = addressOf(file);
        else this.previewTarget.removeAttribute("src");
        this.pictureTarget.hidden = !isPicture && !this.hasCurrentTarget;
      }
      if (this.hasCurrentTarget) this.currentTarget.hidden = Boolean(file);
      if (this.hasStoredNameTarget) this.storedNameTarget.hidden = Boolean(file);
      if (this.hasRemoveTarget) this.removeTarget.hidden = Boolean(file);
      this.nameTarget.hidden = !file;
      if (file) this.nameTarget.textContent = `${file.name}, ${sizeOf(file.size)}`;
      if (this.hasEditTarget) this.editTarget.hidden = !viewer() || !this.address;
      // A new picture in a gallery has another button, which takes away its texts too.
      const tile = this.element.closest(".br-tile");
      this.undoTarget.hidden = !file || Boolean(tile && !("saved" in tile.dataset));
      const { choose, replace } = this.openTarget.dataset;
      this.openTarget.textContent = this.address || file ? replace : choose;
      this.focusPicture();
      this.checkShape();
    }

    // Large photos are made to fit before they're sent.
    shrink(file) {
      fitted.add(file);
      const limit = this.maxValue;
      later(async () => {
        const smaller = await fit(file, limit);
        // Someone may have chosen another one meanwhile.
        if (smaller === file || this.file !== file) return;
        follows(smaller, file);
        this.take(smaller);
      });
    }

    get ratios() {
      return this.ratiosValue ? JSON.parse(this.ratiosValue) : null;
    }

    // Says so if the project asked for certain shapes and this isn't one of them.
    async checkShape() {
      const { file, ratios } = this;
      if (!file || !ratios || !this.isEditable || ratios.some(([_, shape]) => shape === "free")) {
        return this.shapeButton?.remove();
      }
      const image = this.previewTarget;
      await image.decode().catch(() => {});
      this.shapeButton?.remove();
      if (this.file !== file || !image.naturalWidth) return;
      const shape = image.naturalWidth / image.naturalHeight;
      if (ratios.some(([_, wanted]) => Math.abs(shape / shapeOf(wanted) - 1) < 0.02)) return;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "br-link-button br-file-shape";
      button.textContent = words(
        "shape",
        ratios.map(([label, wanted]) => label || wanted).join(", "),
      );
      button.addEventListener("click", () => this.edit());
      this.shapeButton = button;
      this.element.append(button);
    }

    // The part that matters is what a small preview shows.
    focusPicture() {
      const place = this.focusInput?.value || "";
      for (const image of this.element.querySelectorAll(".br-file-picture img")) {
        image.style.objectPosition = /^[\d.]+% [\d.]+%$/.test(place) ? place : "";
      }
    }

    // A stored picture that's gone, or of a kind this browser doesn't know.
    broken({ target }) {
      if (target.getAttribute("src")) this.hide(target);
    }

    hide(image) {
      image.hidden = true;
      this.element.toggleAttribute("data-broken", true);
      image.closest("a, button")?.setAttribute("data-name", this.name);
    }

    show(event) {
      if (event.ctrlKey || event.metaKey || event.shiftKey || !viewer()) return;
      event.preventDefault();
      open(this, false);
    }

    edit() {
      open(this, true);
    }

    // Dropping and pasting. An inline that takes many files answers for its rows.

    get isOwnDrop() {
      return this.hasInputTarget && !this.inputTarget.disabled;
    }

    over(event) {
      if (!hasFiles(event) || !this.isOwnDrop) return;
      if (event.dataTransfer.items.length > 1 && inlineOf(this.element)) return;
      if (this.element.closest(".br-gallery")) return;
      event.preventDefault();
      event.stopPropagation();
      event.dataTransfer.dropEffect = "copy";
      this.element.classList.add("br-dropping");
      this.element.closest(".br-inline")?.classList.remove("br-dropping");
    }

    leave() {
      this.element.classList.remove("br-dropping");
    }

    drop(event) {
      this.leave();
      if (!hasFiles(event) || !this.isOwnDrop || this.element.closest(".br-gallery")) return;
      if (event.dataTransfer.items.length > 1 && inlineOf(this.element)) return;
      event.preventDefault();
      event.stopPropagation();
      this.receive(event.dataTransfer.files);
    }

    paste(event) {
      if (!event.clipboardData?.files.length || !this.isOwnDrop) return;
      event.preventDefault();
      event.stopPropagation();
      this.receive(event.clipboardData.files);
    }

    receive([file]) {
      if (!file) return;
      if (takes(this.inputTarget, file)) this.take(file);
      else this.told(words("refused", file.name));
    }
  }

  // The inline around an element, if it takes many files.
  function inlineOf(element) {
    return element.closest("[data-br-inline-files-value]");
  }

  // A file dropped beside a box would otherwise replace the page, and what was typed.
  for (const name of ["dragover", "drop"]) {
    document.addEventListener(name, (event) => {
      if (!hasFiles(event) || event.defaultPrevented) return;
      if (event.target.closest?.("input[type=file]") || !viewer()) return;
      // An editor of a project's own may take it.
      if (event.target.isContentEditable) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = "none";
    });
  }

  // Many files at once, with a row for each. Mixed into the controller of inlines.

  const ManyFiles = {
    over(event) {
      if (!hasFiles(event)) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = "copy";
      this.element.classList.add("br-dropping");
    },

    leave(event) {
      if (!this.element.contains(event.relatedTarget)) this.element.classList.remove("br-dropping");
    },

    drop(event) {
      this.element.classList.remove("br-dropping");
      if (!hasFiles(event)) return;
      event.preventDefault();
      dropped(event).then((files) => this.addFiles(files));
    },

    paste(event) {
      if (event.defaultPrevented || !event.clipboardData?.files.length) return;
      event.preventDefault();
      this.addFiles([...event.clipboardData.files]);
    },

    askFiles() {
      const input = document.createElement("input");
      input.type = "file";
      input.multiple = true;
      input.accept = this.fileInput(this.blankTarget.content).accept;
      input.addEventListener("change", () => this.addFiles([...input.files]));
      input.click();
    },

    fileInput(item) {
      return [...item.querySelectorAll("input[type=file]")].find(({ name }) =>
        name.endsWith(`-${this.filesValue}`),
      );
    },

    // How many more rows a form can have before Django refuses it for its many fields.
    roomFor(limit) {
      const count = (elements) =>
        [...elements].filter(
          ({ name, type }) => name && !["file", "submit", "button"].includes(type),
        ).length;
      const each = count(this.blankTarget.content.querySelectorAll("input, select, textarea"));
      return Math.max(Math.floor((limit - count(own(this.form).elements)) / (each || 1)), 0);
    },

    addFiles(files) {
      const chosen = chosenIn(this.form);
      // Rows that nobody has filled in yet come first.
      const free = this.itemTargets.filter(
        (item) => !("saved" in item.dataset || "touched" in item.dataset),
      );
      const max = this.setting("MAX_NUM_FORMS").value;
      const { filesLimit, fieldsLimit } = viewer()?.dataset ?? {};
      const blank = this.fileInput(this.blankTarget.content);
      const { use, left } = sift(files, {
        fits: (file) => takes(blank, file),
        taken: chosen.map(markOf),
        room: max === "" ? Infinity : Number(max) - this.total + free.length,
        limit: Math.min(
          filesLimit ? Number(filesLimit) - chosen.length : Infinity,
          fieldsLimit ? free.length + this.roomFor(Number(fieldsLimit)) : Infinity,
        ),
      });
      for (const file of use) {
        const input = this.fileInput(free.shift() ?? this.append());
        put(input, file);
        changed(input);
      }
      const [refused] = left.refused;
      tell(this.element, [
        left.refused.length === 1 && words("refused", refused),
        left.refused.length > 1 && words("refusedMany", left.refused.length),
        left.doubles && words("doubles", left.doubles),
        left.full && words("full", left.full),
        left.tooMany && words("tooMany", left.tooMany),
      ]);
      if (use.length) this.statusTarget.textContent = words("added", use.length);
    },
  };

  const { prototype } = window.Backroom.InlineController;
  Object.defineProperties(prototype, Object.getOwnPropertyDescriptors(ManyFiles));

  // A gallery: the rows of an inline as pictures.

  class GalleryController extends Controller {
    static targets = [
      "tile",
      "tick",
      "bar",
      "all",
      "count",
      "tools",
      "missing",
      "ask",
      "cropper",
      "filler",
      "remover",
    ];

    connect() {
      this.update();
    }

    get inline() {
      const element = this.element.closest(".br-inline");
      return application.getControllerForElementAndIdentifier(element, "br-inline");
    }

    get ticked() {
      return this.tileTargets.filter((tile) => tile.querySelector(".br-tile-tick")?.checked);
    }

    // The boxes of a tile for its texts, by the name of their field.
    textsOf(tile) {
      const boxes = tile.querySelectorAll("[data-field] :is(input[type=text], textarea)");
      return new Map(
        [...boxes]
          .filter((box) => !box.disabled && !box.readOnly && !box.closest(".br-file"))
          .map((box) => [box.closest("[data-field]").dataset.field, box]),
      );
    }

    altOf(tile) {
      const name = tile.querySelector(".br-file")?.brFile?.altValue;
      return name ? tile.querySelector(`[name="${CSS.escape(name)}"]`) : null;
    }

    isGone(tile) {
      return Boolean(tile.querySelector(".br-delete input:checked"));
    }

    // Tiles come and go with their controllers, so wait until those are done.
    update() {
      cancelAnimationFrame(this.waiting);
      this.waiting = requestAnimationFrame(() => this.redraw());
    }

    redraw() {
      if (!this.hasBarTarget) return;
      const tiles = this.tileTargets;
      const { ticked } = this;
      this.allTarget.checked = ticked.length > 0 && ticked.length === tiles.length;
      this.allTarget.indeterminate = ticked.length > 0 && ticked.length < tiles.length;
      const { one, many, ticked: chosen } = this.countTarget.dataset;
      const text = ticked.length ? chosen : tiles.length === 1 ? one : many;
      this.countTarget.textContent = text.replace("%s", ticked.length || tiles.length);
      this.toolsTarget.hidden = !ticked.length;
      this.cropperTarget.hidden = !ticked.some((tile) => this.fileOf(tile)?.isEditable);
      this.fillerTarget.hidden = !ticked.some((tile) => this.textsOf(tile).size);
      this.removerTarget.hidden = !ticked.some((tile) => this.removerOf(tile));
      if (!ticked.length) this.askTarget.hidden = true;
      const missing = tiles.filter((tile) => this.lacksAlt(tile)).length;
      const { one: single, many: several } = this.missingTarget.dataset;
      this.missingTarget.hidden = !missing;
      this.barTarget.hidden = tiles.length < 2 && !missing;
      this.missingTarget.textContent = (missing === 1 ? single : several).replace("%s", missing);
      for (const tile of tiles) {
        tile.toggleAttribute("data-no-alt", this.lacksAlt(tile));
        // Otherwise all the new ones would have the same name.
        const { name } = this.fileOf(tile)?.file ?? {};
        if (name && !("saved" in tile.dataset)) tile.setAttribute("aria-label", name);
      }
    }

    lacksAlt(tile) {
      const box = this.altOf(tile);
      return Boolean(box && !box.value.trim() && !this.isGone(tile) && this.fileOf(tile)?.address);
    }

    fileOf(tile) {
      return tile.querySelector(".br-file")?.brFile;
    }

    // Ticking

    // With Shift, everything since the last one.
    tick(event) {
      const tile = event.target.closest(".br-tile");
      const tiles = this.tileTargets;
      if (event.shiftKey && tiles.includes(this.last)) {
        const ends = [tiles.indexOf(this.last), tiles.indexOf(tile)].sort((a, b) => a - b);
        for (const one of tiles.slice(ends[0], ends[1] + 1)) {
          one.querySelector(".br-tile-tick").checked = event.target.checked;
        }
      }
      this.last = tile;
      this.update();
    }

    tickAll() {
      for (const box of this.tickTargets) box.checked = this.allTarget.checked;
      this.update();
    }

    // What to do with those that are ticked

    toStart() {
      const { ticked, tileTargets: tiles } = this;
      this.arrange([...ticked, ...tiles.filter((tile) => !ticked.includes(tile))]);
    }

    sort() {
      const names = new Map(this.tileTargets.map((tile) => [tile, this.fileOf(tile)?.name ?? ""]));
      this.arrange([...names.keys()].sort((a, b) => collator.compare(names.get(a), names.get(b))));
    }

    arrange(tiles) {
      const { inline } = this;
      inline.endTarget.before(...tiles);
      inline.isMoved = true;
      changed(tiles[0]);
    }

    // The box to delete a stored one, or the button to take away a new one.
    removerOf(tile) {
      return tile.querySelector(".br-delete input, [data-action*='br-inline#remove']");
    }

    remove() {
      for (const tile of this.ticked) {
        tile.querySelector(".br-tile-tick").checked = false;
        const remover = this.removerOf(tile);
        if (!remover?.checked) remover?.click();
      }
      this.update();
    }

    crop() {
      const files = this.ticked.map((tile) => this.fileOf(tile)).filter((file) => file?.isEditable);
      const shapes = shapesFor(files[0]).filter(([_, shape]) => shapeOf(shape));
      this.askFor(
        shapes.map(([label, shape]) => [label || shape, shape]),
        null,
        (shape) => {
          for (const file of files) later(() => cropAlike(file, shapeOf(shape)));
        },
      );
    }

    // The same photographer for thirty photos.
    fill() {
      const { ticked } = this;
      const fields = new Map();
      for (const tile of ticked) {
        for (const [name, box] of this.textsOf(tile)) {
          fields.set(name, box.labels?.[0]?.textContent.trim() || name);
        }
      }
      this.askFor(
        [...fields].map(([name, label]) => [label, name]),
        "text",
        (name, text) => {
          for (const tile of ticked) {
            const box = this.textsOf(tile).get(name);
            if (!box) continue;
            box.value = text;
            box.dispatchEvent(new Event("input", { bubbles: true }));
            changed(box);
          }
        },
      );
    }

    // A small form below the bar: something to choose, and maybe a text.
    askFor(choices, kind, use) {
      const { askTarget: place } = this;
      const select = document.createElement("select");
      const title = kind ? this.fillerTarget : this.cropperTarget;
      select.setAttribute("aria-label", title.textContent.trim());
      select.append(...choices.map(([label, value]) => new Option(label, value)));
      const input = document.createElement("input");
      input.type = "text";
      const button = document.createElement("button");
      button.type = "button";
      button.className = "br-button";
      button.textContent = title.textContent;
      const go = () => {
        place.hidden = true;
        use(select.value, input.value);
        title.focus();
        this.update();
      };
      const name = () => input.setAttribute("aria-label", select.selectedOptions[0]?.text ?? "");
      select.addEventListener("change", name);
      name();
      button.addEventListener("click", go);
      place.onkeydown = (event) => {
        if (event.key === "Escape") place.hidden = true;
        if (event.key !== "Enter" || event.target === button) return;
        event.preventDefault();
        go();
      };
      place.replaceChildren(select, ...(kind ? [input] : []), button);
      place.hidden = false;
      select.focus();
    }

    // Goes through the pictures without a text, one after the other.
    showMissing() {
      const tiles = this.tileTargets.filter((one) => this.lacksAlt(one));
      if (!tiles.length) return;
      const files = tiles.map((tile) => this.fileOf(tile));
      open(files[0], false, { box: this.altOf(tiles[0]), files });
    }
  }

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

  // What the editor starts from: the picture before anything was done to it.
  async function sourceOf(controller) {
    const { file } = controller;
    const edit = file && edits.get(file);
    if (edit) return { file: edit.source, state: edit.state, isStored: edit.isStored };
    if (file) return { file, state: START };
    // From another site, the browser may have kept it without the permission to read it.
    const isOurs = new URL(controller.address, location.href).origin === location.origin;
    const response = await fetch(controller.address, { cache: isOurs ? "default" : "no-store" });
    if (!response.ok) throw new Error(response.statusText);
    const blob = await response.blob();
    const stored = new File([blob], controller.name, { type: blob.type });
    return { file: stored, state: START, isStored: true };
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

  function setFocus(controller, text) {
    const input = controller.focusInput;
    if (!input || input.value === text) return;
    input.value = text;
    changed(input);
    controller.focusPicture();
  }

  // Puts what was done to a picture into its box, and says if that didn't work.
  async function apply(controller, { file, state, isStored, bitmap, focus }) {
    const point = focus && writeFocus(focus, bitmap, state);
    const before = controller.file;
    if (isUnchanged(state)) {
      // Back to the original, or it was never touched. Then don't write it anew.
      if (edits.has(before)) controller.take(isStored ? null : file);
    } else {
      const canvas = document.createElement("canvas");
      paint(canvas, bitmap, state, outputSize(bitmap, state, controller.maxValue));
      const made = await save(canvas, file);
      if (!made) return false;
      // Someone may have chosen another one meanwhile.
      if (controller.file !== before) return true;
      edits.set(made, { source: file, state, isStored });
      follows(made, before ?? file);
      controller.take(made);
    }
    if (focus) setFocus(controller, point);
    return true;
  }

  // Several pictures to one shape, each around the point that matters.
  async function cropAlike(controller, shape) {
    controller.told("");
    const before = controller.file;
    let bitmap;
    try {
      const { file, state, isStored } = await sourceOf(controller);
      if (await isMoving(file)) return controller.told(words("moving"));
      bitmap = await createImageBitmap(file);
      if (controller.file !== before) return;
      const focus = readFocus(controller.focusInput?.value, bitmap, state);
      const { crop: old } = state;
      const middle = focus ? placeOf(focus, bitmap, state) : [old.x + old.w / 2, old.y + old.h / 2];
      const crop = largest(frameOf(bitmap, state), shape, middle);
      const next = { ...state, crop };
      const done = await apply(controller, { file, state: next, isStored, bitmap, focus });
      if (!done) controller.told(words("noRoom"));
    } catch {
      controller.told(words("unreadable"));
    } finally {
      bitmap?.close();
    }
  }

  const USUAL = ["free", "1:1", "4:3", "3:2", "16:9"].map((shape) => ["", shape]);
  const shapesFor = (controller) => controller?.ratios ?? USUAL;

  // The viewer, which is also the editor

  function open(controller, isEditing, options) {
    const dialog = viewer();
    const found = application.getControllerForElementAndIdentifier(dialog, "br-viewer");
    found?.open(controller, isEditing, options);
  }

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

  application.register("br-file", FileController);
  application.register("br-gallery", GalleryController);
  application.register("br-viewer", ViewerController);
})();
