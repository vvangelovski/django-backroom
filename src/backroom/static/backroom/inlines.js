// Rows of related objects in a form. Loaded after forms.js.
(() => {
  const { Controller } = window.Stimulus;
  const { application, arrows, changed, FIELDS } = window.Backroom;

  // Rows of related objects: add, remove and reorder.
  // Where Tab stops in a row.
  const STOPS = `a[href], button, [tabindex], trix-editor, ${FIELDS}`;

  class InlineController extends Controller {
    static targets = ["item", "blank", "end", "add", "many", "none", "status"];
    // "files" is the field that several files at once go to. See pictures.js.
    static values = { prefix: String, ordering: String, files: String };

    connect() {
      this.form = this.element.closest("form");
      this.beforeSubmit = () => this.number();
      // On the form, which runs before Turbo reads the values.
      this.form.addEventListener("submit", this.beforeSubmit);
      this.limit();
    }

    disconnect() {
      this.form.removeEventListener("submit", this.beforeSubmit);
    }

    setting(name) {
      return this.element.querySelector(`[name="${CSS.escape(`${this.prefixValue}-${name}`)}"]`);
    }

    // What gets the focus for a field.
    boxOf(name) {
      const input = this.setting(name);
      return input?.closest(".br-choose")?.querySelector("[role=combobox]") ?? input;
    }

    get total() {
      return Number(this.setting("TOTAL_FORMS").value);
    }

    limit() {
      if (!this.hasAddTarget) return;
      const max = this.setting("MAX_NUM_FORMS").value;
      this.addTarget.hidden = max !== "" && this.total >= Number(max);
      if (this.hasManyTarget) this.manyTarget.hidden = this.addTarget.hidden;
    }

    itemOf(event) {
      return this.itemTargets.find((item) => item.contains(event.target));
    }

    touched(event) {
      // Typing in a search box that ends in no choice isn't an edit.
      if (event.target.closest("[data-unsaved-ignore]")) return;
      const item = this.itemOf(event);
      if (item) item.dataset.touched = "";
    }

    // Django numbers the forms in a set: "lines-0-product", "lines-1-product".
    // "initial-lines-0-product" holds a computed default, to compare with.
    renumber(item, index) {
      const prefix = this.prefixValue.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      const pattern = new RegExp(
        `(?<![\\w-])((?:initial-)?(?:id_)?${prefix})-(?:\\d+|__prefix__)-`,
        "g",
      );
      for (const element of [item, ...item.querySelectorAll("*")]) {
        for (const { name, value } of [...element.attributes]) {
          if (name === "value" || !value.includes(this.prefixValue)) continue;
          const renamed = value.replace(pattern, `$1-${index}-`);
          if (renamed !== value) element.setAttribute(name, renamed);
        }
      }
    }

    indexOf(item) {
      const input = item.querySelector(`[name^="${CSS.escape(this.prefixValue)}-"]`);
      return Number(input.name.slice(this.prefixValue.length + 1).split("-")[0]);
    }

    add() {
      this.insert();
    }

    insert(field) {
      const item = this.append();
      const index = this.total - 1;
      // The same column as before, or else the first one with nothing in it yet.
      const fields = [...item.querySelectorAll(FIELDS)].filter((el) => !el.disabled);
      const isFree = (el) => el.matches("select, [type=checkbox], [type=radio]") || !el.value;
      const same = field && this.boxOf(`${index}-${field}`);
      (same || fields.find(isFree) || fields[0])?.focus();
    }

    // A new row at the end.
    append() {
      const item = this.blankTarget.content.firstElementChild.cloneNode(true);
      const index = this.total;
      this.renumber(item, index);
      this.endTarget.before(item);
      this.setting("TOTAL_FORMS").value = index + 1;
      if (this.hasNoneTarget) this.noneTarget.hidden = true;
      this.limit();
      // The same as Django's, for scripts that listen for it. Our own do too.
      const detail = { formsetName: this.prefixValue };
      item.dispatchEvent(new CustomEvent("formset:added", { bubbles: true, detail }));
      return item;
    }

    remove(event) {
      const item = this.itemOf(event);
      const removed = this.indexOf(item);
      const items = this.itemTargets;
      const next = items[items.indexOf(item) + 1] || items[items.indexOf(item) - 1];
      const name = this.nameOf(item);
      item.remove();
      for (const other of this.itemTargets) {
        const index = this.indexOf(other);
        if (index > removed) this.renumber(other, index - 1);
      }
      this.setting("TOTAL_FORMS").value = this.total - 1;
      if (this.hasNoneTarget) this.noneTarget.hidden = this.itemTargets.length > 0;
      this.limit();
      changed(this.setting("TOTAL_FORMS"));
      const detail = { formsetName: this.prefixValue };
      document.dispatchEvent(new CustomEvent("formset:removed", { detail }));
      this.statusTarget.textContent = this.statusTarget.dataset.removed.replace("%s", name);
      // Never the next Remove button, which a second press would set off.
      const { addTarget } = this;
      (addTarget.hidden ? next.querySelector(FIELDS) : addTarget)?.focus();
    }

    // What the user would call this row: its first filled-in field.
    nameOf(item) {
      for (const field of item.querySelectorAll("[data-field] :is(select, input, textarea)")) {
        if (field.files?.length) return field.files[0].name;
        const text = field.options ? field.selectedOptions[0]?.text : field.value;
        if (text?.trim() && field.type !== "hidden") return text.trim();
      }
      return (item.ariaLabel || item.firstElementChild.ariaLabel) ?? "";
    }

    // Says which row a Remove button belongs to, as it's reached.
    label({ target }) {
      if (!target.matches("[data-action*='br-inline#remove']")) return;
      const name = this.nameOf(this.itemOf({ target }));
      target.setAttribute("aria-label", `${target.textContent.trim()}: ${name}`);
    }

    // In a table, Tab goes from field to field, and reaches the links that add
    // or edit a related object once the fields are done.
    tab(event) {
      if (event.key !== "Tab" || event.altKey || event.ctrlKey || event.metaKey) return;
      const row = event.target.closest(".br-inline tbody > tr");
      if (!row || event.target.closest("[role=listbox], .trix-dialog")) return;
      const stops = [...row.querySelectorAll(STOPS)].filter(
        (stop) => stop.tabIndex >= 0 && !stop.disabled && stop.checkVisibility(),
      );
      const isLink = (stop) => Boolean(stop.closest(".br-related-actions"));
      const links = stops.filter(isLink);
      if (!links.length) return;
      const fields = stops.filter((stop) => !isLink(stop));
      const order = [...fields, ...links];
      const index = order.indexOf(event.target);
      if (index < 0) return;
      const next = order[index + (event.shiftKey ? -1 : 1)];
      if (next) {
        event.preventDefault();
        next.focus();
        if (next.matches("input")) next.select();
      } else {
        // Leave from the end the browser would leave from.
        (event.shiftKey ? stops[0] : stops.at(-1)).focus();
      }
    }

    // Fast typists press Enter to go to the next line. Elsewhere it saves.
    enter(event) {
      if (event.key !== "Enter" || event.defaultPrevented || event.isComposing) return;
      const { target } = event;
      if (!target.matches("tr input:not([type=button], [type=submit])")) return;
      const item = this.itemOf(event);
      if (!item || event.ctrlKey || event.metaKey) return;
      event.preventDefault();
      const items = this.itemTargets;
      const next = items[items.indexOf(item) + 1];
      const name = `${this.prefixValue}-${this.indexOf(item)}-`;
      // The box of an autocomplete has no name. Its hidden list does.
      const source = target.name || target.closest(".br-choose")?.querySelector("select").name;
      const field = source?.startsWith(name) && source.slice(name.length);
      if (next) {
        const below = this.boxOf(`${this.indexOf(next)}-${field}`);
        (below ?? next.querySelector(FIELDS))?.focus();
        if (below?.select) below.select();
      } else if ("saved" in item.dataset || "touched" in item.dataset) {
        if (this.hasAddTarget && !this.addTarget.hidden) this.insert(field);
      }
    }

    // Reordering

    grab(event) {
      if (event.button) return;
      event.preventDefault();
      const handle = event.currentTarget;
      const item = this.itemOf(event);
      handle.focus();
      handle.setPointerCapture(event.pointerId);
      item.classList.add("br-dragging");
      const move = ({ clientX, clientY }) => {
        this.scrollAt(clientY);
        if (this.isGrid) return this.dragInGrid(item, clientX, clientY);
        for (const other of this.itemTargets) {
          if (other === item) continue;
          const { top, height } = other.getBoundingClientRect();
          const isAfter = item.compareDocumentPosition(other) & 4;
          if (isAfter && clientY > top + height / 2) this.place(item, other, "after");
          if (!isAfter && clientY < top + height / 2) {
            this.place(item, other, "before");
            break;
          }
        }
      };
      const drop = () => {
        this.scrollAt(null);
        item.classList.remove("br-dragging");
        handle.removeEventListener("pointermove", move);
      };
      handle.addEventListener("pointermove", move);
      handle.addEventListener("lostpointercapture", drop, { once: true });
      // Moving the row in the page can end the capture, so listen for both.
      window.addEventListener("pointerup", drop, { once: true });
    }

    nudge(event) {
      const [forward, back] = this.isGrid ? arrows(this.element) : [];
      const step = { ArrowUp: -1, ArrowDown: 1, [forward]: 1, [back]: -1 }[event.key];
      if (!step) return;
      event.preventDefault();
      const handle = event.currentTarget;
      const item = this.itemOf(event);
      const other = this.itemTargets[this.itemTargets.indexOf(item) + step];
      if (!other) return;
      this.place(item, other, step > 0 ? "after" : "before");
      handle.focus();
      const position = this.itemTargets.indexOf(item) + 1;
      this.statusTarget.textContent = this.statusTarget.dataset.moved.replace("%s", position);
    }

    // Near the top or the bottom of the window, the page moves along.
    scrollAt(y) {
      cancelAnimationFrame(this.scrolling);
      if (y === null) return;
      const bottom = window.innerHeight - 90;
      const step = y < 60 ? (y - 60) / 5 : y > bottom ? (y - bottom) / 5 : 0;
      if (!step) return;
      const go = () => {
        window.scrollBy(0, step);
        this.scrolling = requestAnimationFrame(go);
      };
      this.scrolling = requestAnimationFrame(go);
    }

    // A gallery, whose rows stand beside each other.
    get isGrid() {
      return Boolean(this.element.querySelector(":scope > .br-gallery"));
    }

    // Past the middle of another picture, it takes that one's place.
    dragInGrid(item, x, y) {
      const other = document.elementFromPoint(x, y)?.closest(".br-tile");
      if (!other || other === item || !this.itemTargets.includes(other)) return;
      const { left, width } = other.getBoundingClientRect();
      const isRtl = getComputedStyle(this.element).direction === "rtl";
      const along = isRtl ? (left + width - x) / width : (x - left) / width;
      const isAfter = Boolean(item.compareDocumentPosition(other) & 4);
      if (isAfter ? along > 0.4 : along < 0.6)
        this.place(item, other, isAfter ? "after" : "before");
    }

    // Moves the neighbour, so the row being dragged stays in the page.
    place(item, other, side) {
      const items = this.itemTargets;
      const from = items.indexOf(item);
      const to = items.indexOf(other);
      if (side === "after") {
        item.before(...items.slice(from + 1, to + 1));
      } else {
        item.after(...items.slice(to, from));
      }
      this.isMoved = true;
      changed(item);
    }

    number() {
      if (!this.orderingValue) return;
      const kept = this.itemTargets.filter(
        (item) =>
          ("saved" in item.dataset || "touched" in item.dataset) &&
          !item.querySelector(".br-delete input:checked"),
      );
      const isNew = kept.some((item) => !("saved" in item.dataset));
      // Otherwise saving would record a change to every row.
      if (!this.isMoved && !isNew) return;
      kept.forEach((item, position) => {
        const input = this.setting(`${this.indexOf(item)}-${this.orderingValue}`);
        if (input) input.value = position + 1;
      });
    }
  }

  // The rows of an inline load by themselves when it comes into view. If that failed,
  // there's a link to try again.
  class LaterController extends Controller {
    load(event) {
      if (event.ctrlKey || event.metaKey || event.shiftKey) return;
      event.preventDefault();
      this.element.loading = "eager";
      this.element.reload();
    }
  }

  application.register("br-inline", InlineController);
  application.register("br-later", LaterController);
  // pictures.js adds what it does with files.
  window.Backroom.InlineController = InlineController;
})();
