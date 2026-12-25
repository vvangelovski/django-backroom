// Files and pictures in forms: dropping them, keeping them, and galleries. Loaded after
// forms.js, inlines.js and cropping.js. The words are in templates/backroom/_pictures.html.
(() => {
  const { Controller } = window.Stimulus;
  const { application, changed, own } = window.Backroom;
  const {
    fit,
    frameOf,
    isMoving,
    isUnchanged,
    largest,
    outputSize,
    paint,
    placeOf,
    readFocus,
    save,
    shapeOf,
    START,
    writeFocus,
  } = window.Backroom.cropping;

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
        const [alt] = this.altValue ? document.getElementsByName(this.altValue) : [];
        if (alt?.value.trim() && this.hasCurrentTarget) this.told(words("oldAlt"));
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

  // Opens the viewer, which is in viewer.js.
  function open(controller, isEditing, options) {
    const dialog = viewer();
    const found = application.getControllerForElementAndIdentifier(dialog, "br-viewer");
    found?.open(controller, isEditing, options);
  }

  application.register("br-file", FileController);
  application.register("br-gallery", GalleryController);
  // For viewer.js.
  window.Backroom.pictures = { words, sizeOf, sourceOf, apply, shapesFor };
})();
