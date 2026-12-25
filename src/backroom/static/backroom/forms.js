// Behaviour of the form pages. Loaded after app.js.
(() => {
  const { Controller } = window.Stimulus;
  const { application, ComboboxController, own, remark } = window.Backroom;

  function changed(element) {
    element.dispatchEvent(new Event("change", { bubbles: true }));
  }

  // Which way the arrow keys go: towards the end of the line, or its start.
  function arrows(element) {
    const isRtl = getComputedStyle(element).direction === "rtl";
    return isRtl ? ["ArrowLeft", "ArrowRight"] : ["ArrowRight", "ArrowLeft"];
  }

  // Open whatever hides a field: a tab, or a section that's folded away.
  function reveal(element) {
    const panel = element.closest("[role=tabpanel]");
    if (panel) document.getElementById(panel.getAttribute("aria-labelledby"))?.click();
    let section = element.closest("details");
    while (section) {
      section.open = true;
      section = section.parentElement.closest("details");
    }
  }
  window.Backroom.reveal = reveal;

  // Date boxes read "26" as the year 26. Same rule as Django's own admin.
  function completeYear(input) {
    const [, year, rest] = /^00(\d\d)(-.*)$/.exec(input.value) ?? [];
    if (!year) return;
    input.value = `${year < 69 ? "20" : "19"}${year}${rest}`;
    changed(input);
  }

  document.addEventListener("focusout", ({ target }) => {
    if (target.type !== "date") return;
    useTyped(target);
    completeYear(target);
  });

  // Date boxes ignore what's pasted, so read it for them.
  document.addEventListener("paste", (event) => {
    const { target } = event;
    if (target.type !== "date" || target.readOnly) return;
    const text = event.clipboardData.getData("text").trim();
    const date = readDate(text);
    event.preventDefault();
    remark(target, date || !text ? "" : "badDate", text.slice(0, 40));
    if (!date) return;
    target.value = date;
    changed(target);
  });

  // Typing "1/5/2027" without zeros confuses some browsers, which move on to the next
  // part too early. So keep track of the keys, and read those once they're a whole date.
  const typed = { input: null, keys: "" };

  // Pressing the mouse elsewhere comes before this box is left, so it doesn't count.
  function startTyping({ target }) {
    if (target.type === "date") Object.assign(typed, { input: target, keys: "" });
  }

  for (const name of ["focusin", "pointerdown"]) {
    document.addEventListener(name, startTyping);
  }

  document.addEventListener("keydown", (event) => {
    if (event.target !== typed.input || event.ctrlKey || event.metaKey) return;
    if (/^[\d./-]$/.test(event.key)) typed.keys += event.key;
    // Anything else, such as an arrow, changes what the keys before it meant.
    else if (event.key !== "Enter" && event.key !== "Tab") typed.keys = "";
  });

  function useTyped(input) {
    if (typed.input !== input || input.readOnly) return;
    const isWhole = /\d{4}$|^\d{4}\D|^\d+([./-])\d+\1\d\d$/.test(typed.keys);
    const date = isWhole && readDate(typed.keys);
    typed.keys = "";
    if (!date || date === input.value) return;
    input.value = date;
    changed(input);
  }

  // A box holds one number. The browser would join the cells of a table: 10 and 120
  // would become 10120.
  document.addEventListener("paste", (event) => {
    const { target } = event;
    if (!target.matches?.("input:is(.br-number, [type=number])")) return;
    const isSeveral = /\S\s*[\t\r\n]\s*\S/.test(event.clipboardData.getData("text"));
    if (isSeveral) event.preventDefault();
    remark(target, isSeveral ? "severalCells" : "");
  });

  function readDate(text) {
    const match = /^\s*(\d{1,4})\s*([./-])\s*(\d{1,2})\s*\2\s*(\d{1,4})\.?\s*$/.exec(text);
    if (!match) return null;
    const [, first, separator, second, third] = match;
    let [year, month, day] = [first, second, third];
    if (first.length < 3) {
      // With slashes, in the order the box itself uses.
      const parts = new Intl.DateTimeFormat(navigator.language).formatToParts();
      const names = parts.map(({ type }) => type);
      const isMonthFirst = separator !== "." && names.indexOf("month") < names.indexOf("day");
      year = third.length < 3 ? `${third < 69 ? 20 : 19}${third.padStart(2, 0)}` : third;
      [month, day] = isMonthFirst ? [first, second] : [second, first];
    }
    const date = `${year}-${month.padStart(2, 0)}-${day.padStart(2, 0)}`;
    // Refuses 31 February, and a month of 13.
    const parsed = new Date(`${date}T00:00:00Z`);
    return !Number.isNaN(parsed.getTime()) && parsed.toISOString().startsWith(date) ? date : null;
  }

  // Browsers cut what's too long for a box without a word.
  document.addEventListener("beforeinput", (event) => {
    const { target, inputType } = event;
    if (!(target.maxLength > 0) || !inputType.startsWith("insert")) return;
    const text = event.data ?? event.dataTransfer?.getData("text") ?? "";
    const replaced = (target.selectionEnd ?? 0) - (target.selectionStart ?? 0);
    const isTooLong = target.value.length - replaced + text.length > target.maxLength;
    remark(target, isTooLong ? "tooLong" : "", target.maxLength);
  });

  // Browsers send a half-typed date as an empty one, which would be saved.
  document.addEventListener(
    "submit",
    (event) => {
      for (const input of event.target.querySelectorAll("input[type=date]")) {
        useTyped(input);
        completeYear(input);
      }
      const wrong = [...own(event.target).elements].find(
        (input) =>
          input.validity?.badInput &&
          !input.disabled &&
          // The server keeps the stored value of a field that isn't needed.
          !input.closest("[data-show-when][hidden]"),
      );
      if (!wrong) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      reveal(wrong);
      wrong.reportValidity();
    },
    true,
  );

  // Conditional fields. src/backroom/conditions.py applies the same rules.

  class ConditionsController extends Controller {
    connect() {
      this.update();
    }

    update() {
      for (const field of this.element.querySelectorAll("[data-show-when]")) {
        const rules = Object.entries(JSON.parse(field.dataset.showWhen));
        field.hidden = !(
          field.querySelector(".errorlist") ||
          rules.every(([name, wanted]) =>
            this.valuesOf(name).some((value) => wanted.includes(value)),
          )
        );
      }
    }

    valuesOf(name) {
      const inputs = this.element.querySelectorAll(`[name="${CSS.escape(name)}"]`);
      const values = [];
      for (const input of inputs) {
        // Several choices can be down to one, whose id still ends in its number.
        const isAlone = inputs.length === 1 && !input.id.endsWith(`${name}_0`);
        if (input.type === "checkbox" && isAlone) {
          values.push(String(input.checked));
        } else if (input.type === "checkbox" || input.type === "radio") {
          if (input.checked) values.push(input.value);
        } else if (input.multiple && input.options) {
          values.push(...[...input.selectedOptions].map((option) => option.value));
        } else {
          values.push(input.value);
        }
      }
      return values.length ? values : [""];
    }
  }

  // Slugs that follow another field until someone edits them.

  const LETTERS = Object.fromEntries(
    (
      "а:a б:b в:v г:g д:d ѓ:gj е:e ё:yo ж:zh з:z ѕ:dz и:i й:y ј:j к:k л:l љ:lj " +
      "м:m н:n њ:nj о:o п:p р:r с:s т:t ќ:kj ћ:c у:u ф:f х:h ц:c ч:ch џ:dzh ш:sh " +
      "щ:sch ъ: ы:y ь: э:e ю:yu я:ya ђ:dj є:ye і:i ї:yi ґ:g α:a β:b γ:g δ:d ε:e " +
      "ζ:z η:i θ:th ι:i κ:k λ:l μ:m ν:n ξ:x ο:o π:p ρ:r σ:s ς:s τ:t υ:y φ:f χ:ch " +
      "ψ:ps ω:o ß:ss æ:ae œ:oe ø:o đ:d ð:d þ:th ł:l ı:i"
    )
      .split(" ")
      .map((pair) => pair.split(":")),
  );

  // Some letters with an accent have a spelling of their own, such as "ё". The others go by
  // the letter without it.
  function spell(letter) {
    return LETTERS[letter] ?? LETTERS[letter.normalize("NFD")[0]] ?? letter;
  }

  function slugify(text, max, unicode) {
    let slug = text.toLowerCase().normalize("NFC");
    if (!unicode) {
      slug = [...slug].map(spell).join("");
      // Takes accents off letters. Symbols such as ™ are dropped, as in Django.
      slug = slug.normalize("NFD").replace(/[^\w\s-]/g, "");
    }
    return slug
      .replace(/[^\p{L}\p{N}\p{M}_\s-]/gu, "")
      .trim()
      .replace(/[\s-]+/g, "-")
      .slice(0, max)
      .replace(/^-+|-+$/g, "");
  }

  class PrepopulateController extends Controller {
    connect() {
      for (const field of this.fields) {
        const input = this.inputOf(field);
        if (input?.value) input.dataset.edited = "";
      }
    }

    get fields() {
      return this.element.querySelectorAll("[data-prepopulate]");
    }

    inputOf(field) {
      return field.querySelector("input, textarea");
    }

    update(event) {
      for (const field of this.fields) {
        const input = this.inputOf(field);
        if (event.target === input) {
          if (input.value) input.dataset.edited = "";
          else delete input.dataset.edited;
        }
        const rule = JSON.parse(field.dataset.prepopulate);
        if ("edited" in input.dataset || !rule.from.includes(event.target.name)) {
          continue;
        }
        const text = rule.from.map((name) => this.textOf(name)).filter(Boolean);
        input.value = slugify(text.join(" "), rule.max, rule.unicode);
      }
    }

    textOf(name) {
      const source = this.element.querySelector(`[name="${CSS.escape(name)}"]`);
      return source?.options
        ? source.value && source.selectedOptions[0]?.textContent
        : source?.value;
    }
  }

  class TabsController extends Controller {
    static targets = ["list", "tab", "panel"];

    connect() {
      this.element.classList.add("br-tabs-ready");
      this.listTarget.hidden = false;
      const invalid = this.tabTargets.find((tab) => "invalid" in tab.dataset);
      const last = this.tabTargets.find((tab) => tab.id === this.recall());
      const linked = this.linked();
      const tab = this.tabTargets[this.panelTargets.findIndex((panel) => panel.contains(linked))];
      this.select(invalid || tab || last || this.tabTargets[0]);
      if (tab && !invalid) linked.scrollIntoView();
    }

    // What the address leads to, such as a field or an inline.
    linked() {
      const id = window.location.hash.slice(1);
      return id ? document.getElementById(id) : null;
    }

    get storageKey() {
      return `backroom-tab:${window.location.pathname}`;
    }

    recall() {
      try {
        return sessionStorage.getItem(this.storageKey);
      } catch {
        return null;
      }
    }

    choose(event) {
      this.select(event.currentTarget);
      try {
        sessionStorage.setItem(this.storageKey, event.currentTarget.id);
      } catch {
        // The first tab opens next time.
      }
    }

    key(event) {
      const tabs = this.tabTargets;
      const index = tabs.indexOf(event.currentTarget);
      const [onward, back] = arrows(this.listTarget);
      const next = {
        [onward]: tabs[(index + 1) % tabs.length],
        [back]: tabs[(index - 1 + tabs.length) % tabs.length],
        Home: tabs[0],
        End: tabs[tabs.length - 1],
      }[event.key];
      if (!next) return;
      event.preventDefault();
      next.focus();
      next.click();
    }

    select(chosen) {
      this.tabTargets.forEach((tab, index) => {
        const active = tab === chosen;
        tab.setAttribute("aria-selected", active);
        tab.tabIndex = active ? 0 : -1;
        this.panelTargets[index].hidden = !active;
      });
    }
  }

  // The list of errors above a form. Its links open whatever hides the field.
  class ProblemsController extends Controller {
    static targets = ["link"];

    connect() {
      // Once Turbo has finished its own focus handling.
      requestAnimationFrame(() => this.linkTargets[0]?.focus());
    }

    go(event) {
      const id = event.currentTarget.getAttribute("href").slice(1);
      let target = document.getElementById(id);
      if (!target) return;
      event.preventDefault();
      reveal(target);
      const inputs = "input:not([type=hidden]), select, textarea, trix-editor";
      if (!target.matches(inputs)) {
        // The field, or a whole row of an inline.
        const place = target.closest("[data-field]") ?? target;
        const found = [...place.querySelectorAll(inputs)];
        target = found.find((input) => input.checkVisibility()) ?? target;
      }
      target.scrollIntoView({ block: "center" });
      target.focus({ preventScroll: true });
      // As with Tab, typing replaces what's there.
      target.select?.();
    }
  }

  class NowController extends Controller {
    static targets = ["zone"];
    static values = { offset: Number };

    connect() {
      // Only worth the space for people who are somewhere else.
      if (!this.hasZoneTarget) return;
      const isTime = this.element.querySelector("input").type === "time";
      const here = -new Date().getTimezoneOffset() * 60;
      this.zoneTarget.hidden = !isTime || here === this.offsetValue;
    }

    fill() {
      const input = this.element.querySelector("input");
      const now = new Date();
      // Seconds from UTC to the server's time zone, or the browser's own.
      const offset = this.hasOffsetValue ? this.offsetValue : -now.getTimezoneOffset() * 60;
      const local = new Date(now.getTime() + offset * 1000).toISOString();
      input.value = input.type === "date" ? local.slice(0, 10) : local.slice(11, 19);
      changed(input);
    }
  }

  class RichTextController extends Controller {
    static targets = ["value"];
    static values = { toolbar: String };

    connect() {
      this.original = this.valueTarget.defaultValue;
      const editor = this.element.querySelector("trix-editor");
      const label = this.element
        .closest("form")
        .querySelector(`label[for="${CSS.escape(editor.id)}"]`);
      // A label's "for" only names real form fields.
      if (label) editor.setAttribute("aria-label", label.textContent.trim());
      this.restore = () => {
        // The editor rewrites HTML it loads. Keep what was stored unless edited.
        if (this.valueTarget.value === this.loaded) {
          this.valueTarget.value = this.original;
        }
      };
      this.ready = () => (this.loaded = this.valueTarget.value);
      this.form = this.element.closest("form");
      this.form.addEventListener("submit", this.restore);
      this.element.addEventListener("trix-initialize", this.ready);
      this.element.addEventListener("trix-initialize", () => this.equip());
      if (editor.editor) {
        this.ready();
        this.equip();
      }
    }

    // Trix keeps its buttons away from the keyboard. Make them one stop for Tab,
    // with the arrow keys to move between them.
    equip() {
      const toolbar = this.element.querySelector("trix-toolbar");
      if (toolbar.role) return;
      toolbar.role = "toolbar";
      toolbar.setAttribute("aria-label", this.toolbarValue);
      const row = toolbar.querySelector(".trix-button-row");
      const usable = () =>
        [...row.querySelectorAll("button")].filter(
          (button) => !button.disabled && button.checkVisibility(),
        );
      // It may be in a tab that isn't open yet, where nothing is visible.
      row.querySelector("button:not(:disabled)")?.setAttribute("tabindex", "0");
      const editor = this.element.querySelector("trix-editor");
      this.element.addEventListener(
        "keydown",
        (event) => {
          if (event.target !== editor) return;
          const key = event.key.toLowerCase();
          // In a list, Tab would indent. There are buttons for that, and people who
          // use the keyboard have to be able to leave.
          if (key === "tab") event.stopImmediatePropagation();
          if (key === "y" && (event.ctrlKey || event.metaKey)) {
            event.preventDefault();
            editor.editor.redo();
          }
        },
        true,
      );
      row.addEventListener("keydown", (event) => {
        const buttons = usable();
        const index = buttons.indexOf(event.target);
        if (index < 0) return;
        const [onward, back] = arrows(row);
        const next = {
          [onward]: buttons[(index + 1) % buttons.length],
          [back]: buttons.at(index - 1),
          Home: buttons[0],
          End: buttons.at(-1),
        }[event.key];
        if (next) {
          event.preventDefault();
          event.target.tabIndex = -1;
          next.tabIndex = 0;
          next.focus();
        } else if (event.key === "Enter" || event.key === " ") {
          // Trix only listens for the mouse.
          event.preventDefault();
          event.target.dispatchEvent(new MouseEvent("mousedown", { bubbles: true }));
        }
      });
      this.stepPastLinks(editor);
      this.rememberCursor(editor);
      // "example.com" is refused without a word, so complete it first.
      const address = toolbar.querySelector("input[name=href]");
      const complete = () => {
        const text = address.value.trim();
        if (!text || /^([a-z][a-z\d+.-]*:|[/#?])/i.test(text)) return;
        address.value = text.includes("@") ? `mailto:${text}` : `https://${text}`;
      };
      address.addEventListener("change", complete);
      address.addEventListener("keydown", (event) => event.key === "Enter" && complete(), true);
    }

    // A link that was added where nothing was selected keeps the cursor in front of it,
    // and what's typed next would become part of it.
    stepPastLinks(editor) {
      let start = null;
      const lengthOf = () => editor.editor.getDocument().getLength();
      const contentOf = () => JSON.stringify(editor.editor.getDocument());
      editor.addEventListener("trix-toolbar-dialog-show", ({ dialogName }) => {
        const [from] = editor.editor.getSelectedRange() ?? [];
        start = dialogName === "href" ? { from, length: lengthOf(), content: contentOf() } : null;
      });
      editor.addEventListener("trix-toolbar-dialog-hide", () => {
        const opened = start;
        start = null;
        if (!opened) return;
        setTimeout(() => {
          if (contentOf() === opened.content) return;
          // Words that became a link, or whose link changed, are still selected.
          const added = lengthOf() - opened.length;
          const [, end] = editor.editor.getSelectedRange();
          editor.editor.setSelectedRange(added > 0 ? opened.from + added : end);
          editor.editor.deactivateAttribute("href");
        });
      });
    }

    // Coming back with the keyboard would put the cursor at the very start.
    rememberCursor(editor) {
      let last = null;
      let isMouse = false;
      let restore = null;
      editor.addEventListener("pointerdown", () => (isMouse = true));
      editor.addEventListener("blur", () => (last = editor.editor.getSelectedRange()));
      editor.addEventListener("focus", () => {
        const range = isMouse ? null : last;
        isMouse = false;
        if (!range) return;
        restore = () => {
          restore = null;
          editor.editor.setSelectedRange(range);
        };
        // The browser places the cursor after this event.
        setTimeout(() => restore?.());
      });
      // Someone may already be typing by then.
      editor.addEventListener("keydown", () => restore?.(), true);
    }

    // The editor has no tables, and would run their cells together.
    pasted(event) {
      const { paste } = event;
      if (!paste?.html?.includes("<table")) return;
      const page = new DOMParser().parseFromString(paste.html, "text/html");
      for (const table of page.querySelectorAll("table")) {
        const lines = [...table.rows].map((row) => {
          const line = page.createElement("div");
          line.textContent = [...row.cells]
            .map((cell) => cell.textContent.trim().replace(/\s+/g, " "))
            .join(" | ");
          return line;
        });
        table.replaceWith(...lines);
      }
      paste.html = page.body.innerHTML;
    }

    disconnect() {
      this.form.removeEventListener("submit", this.restore);
      this.element.removeEventListener("trix-initialize", this.ready);
    }

    changed() {
      if (this.loaded !== undefined && this.valueTarget.value !== this.loaded) {
        changed(this.valueTarget);
      }
    }

    refuse(event) {
      event.preventDefault();
      remark(event.target, "noFiles");
    }
  }

  // Two lists over a hidden <select multiple>, which holds the real value.
  class PickerController extends Controller {
    static targets = ["select", "search", "available", "chosen", "availableCount", "chosenCount"];

    connect() {
      this.refresh = () => this.render();
      this.selectTarget.addEventListener("backroom:options", this.refresh);
      this.render();
    }

    disconnect() {
      this.selectTarget.removeEventListener("backroom:options", this.refresh);
    }

    render() {
      const options = [...this.selectTarget.options];
      const chosen = options.filter((option) => option.selected);
      const available = options.filter((option) => !option.selected);
      this.fill(this.chosenTarget, chosen);
      this.fill(this.availableTarget, available);
      this.availableCountTarget.textContent = available.length;
      this.chosenCountTarget.textContent = chosen.length;
      this.filter();
    }

    fill(list, options) {
      list.replaceChildren(
        ...options.map((option, index) => {
          const item = document.createElement("li");
          const button = document.createElement("button");
          button.type = "button";
          button.textContent = option.textContent;
          button.tabIndex = index ? -1 : 0;
          button.option = option;
          button.disabled = this.searchTarget.disabled;
          item.append(button);
          return item;
        }),
      );
    }

    filter() {
      const term = this.searchTarget.value.trim().toLowerCase();
      let first = true;
      for (const button of this.availableTarget.querySelectorAll("button")) {
        const match = button.textContent.toLowerCase().includes(term);
        button.parentElement.hidden = !match;
        button.tabIndex = match && first ? 0 : -1;
        if (match) first = false;
      }
    }

    get shown() {
      return [...this.availableTarget.querySelectorAll("li:not([hidden]) button")];
    }

    set(options, selected) {
      if (!options.length || this.searchTarget.disabled) return;
      for (const option of options) option.selected = selected;
      this.render();
      changed(this.selectTarget);
    }

    move(event) {
      const button = event.target.closest("button");
      // The next choice slides under the second click of a double-click.
      if (!button || event.detail > 1) return;
      const list = event.currentTarget;
      const buttons = [...list.querySelectorAll("li:not([hidden]) button")];
      const index = buttons.indexOf(button);
      this.set([button.option], !button.option.selected);
      const left = list.querySelectorAll("li:not([hidden]) button");
      (left[Math.min(index, left.length - 1)] || this.searchTarget).focus();
    }

    key(event) {
      const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
      if (!step) return;
      event.preventDefault();
      const buttons = [...event.currentTarget.querySelectorAll("li:not([hidden]) button")];
      buttons[buttons.indexOf(document.activeElement) + step]?.focus();
    }

    addFirst(event) {
      event.preventDefault();
      if (!this.searchTarget.value.trim()) return;
      this.set(
        this.shown.slice(0, 1).map((button) => button.option),
        true,
      );
      this.searchTarget.select();
    }

    addAll() {
      this.set(
        this.shown.map((button) => button.option),
        true,
      );
    }

    removeAll() {
      this.set([...this.selectTarget.selectedOptions], false);
    }
  }

  // A message that appears while the mouse is down moves the page, so the button
  // being pressed isn't under the mouse any more and the click is lost.
  let isPressed = false;
  document.addEventListener("pointerdown", () => (isPressed = true), true);
  for (const name of ["pointerup", "pointercancel"]) {
    document.addEventListener(name, () => (isPressed = false), true);
  }

  function afterPress(callback) {
    if (!isPressed) callback();
    else document.addEventListener("pointerup", () => setTimeout(callback), { once: true });
  }
  window.Backroom.afterPress = afterPress;

  // As django-autocomplete-light reads the fields of a form.
  function sentValue(fields) {
    const [field] = fields;
    if (field.type === "select-multiple") return [...field.selectedOptions].map((o) => o.value);
    if (field.type === "radio") return fields.find((one) => one.checked)?.value ?? "";
    if (field.type !== "checkbox") return field.value;
    if (fields.length === 1 && !field.hasAttribute("value")) return field.checked;
    return fields.filter((one) => one.checked).map((one) => one.value);
  }

  // Autocomplete for one or several objects, over a hidden <select>.
  class ChooseController extends ComboboxController {
    static targets = ["select", "chips", "clear", "panel", "problem"];
    // The source is for the boxes of django-autocomplete-light. See light.py.
    static values = { remove: String, source: Object };

    connect() {
      this.form = this.element.closest("form");
      this.guard = (event) => this.refuseUnresolved(event);
      this.form?.addEventListener("submit", this.guard, true);
      this.refresh = () => this.render();
      this.place = () => this.position();
      this.selectTarget.addEventListener("backroom:options", this.refresh);
      // In the top layer, so a scrolling table can't cut the list off.
      this.panelTarget.popover = "manual";
      this.panelTarget.hidden = false;
      this.keepFocus = (event) => event.preventDefault();
      this.panelTarget.addEventListener("mousedown", this.keepFocus);
      this.render();
    }

    disconnect() {
      super.disconnect();
      this.close();
      this.form?.removeEventListener("submit", this.guard, true);
      this.selectTarget.removeEventListener("backroom:options", this.refresh);
      this.panelTarget.removeEventListener("mousedown", this.keepFocus);
    }

    get isMultiple() {
      return this.selectTarget.multiple;
    }

    get chosen() {
      return [...this.selectTarget.options].filter((option) => option.selected && option.value);
    }

    get isOpen() {
      return this.panelTarget.matches(":popover-open");
    }

    get term() {
      return this.typed ? this.inputTarget.value : "";
    }

    render() {
      const { chosen } = this;
      this.typed = false;
      this.complain(false);
      if (this.isMultiple) {
        this.inputTarget.value = "";
        this.chipsTarget.replaceChildren(...chosen.map((option) => this.chip(option)));
        this.chipsTarget.hidden = !chosen.length;
      } else {
        this.inputTarget.value = chosen[0]?.textContent ?? "";
      }
      if (this.hasClearTarget) this.clearTarget.hidden = !chosen.length;
    }

    chip(option) {
      const chip = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = "×";
      button.setAttribute("aria-label", `${this.removeValue} ${option.textContent}`);
      button.addEventListener("click", () => {
        option.remove();
        this.render();
        changed(this.selectTarget);
        this.inputTarget.focus();
      });
      chip.append(option.textContent, button);
      return chip;
    }

    open() {
      if (this.isOpen || this.isTyping) return;
      this.typed = false;
      if (!this.isMultiple) this.inputTarget.select();
      this.search();
    }

    type() {
      this.typed = true;
      this.isSaving = false;
      const { value } = this.inputTarget;
      if (this.sourceValue.tags && value.includes(",")) {
        this.addTags(value.split(","));
        return;
      }
      super.type();
    }

    key(event) {
      if (event.key === "ArrowDown" && !this.isOpen && !this.isSearching) {
        event.preventDefault();
        this.open();
      } else if (event.key === "Escape" && (this.isOpen || this.isTyping)) {
        event.stopPropagation();
        event.preventDefault();
        this.stop();
        this.close();
        this.render();
      } else if (event.key === "Backspace" && this.isMultiple) {
        if (!this.inputTarget.value && this.chosen.length) {
          this.chosen.at(-1).remove();
          this.render();
          changed(this.selectTarget);
        }
      } else if (event.key === "Enter" && this.isIdle && event.target.closest(".br-inline tr")) {
        // There's nothing to choose, so it goes to the next row. See InlineController.
        this.stop();
        this.close();
      } else {
        super.key(event);
      }
    }

    get isIdle() {
      return !this.isTyping && this.active < 0 && !this.waiting.length;
    }

    obvious() {
      return this.isTyping ? this.match() || super.obvious() : null;
    }

    get isTyping() {
      return Boolean(this.typed && this.inputTarget.value.trim());
    }

    // The option whose whole name was typed, if there's exactly one.
    match() {
      if (this.isSearching) return null;
      const typed = this.inputTarget.value.trim().toLowerCase();
      const found = [...this.listTarget.children].filter(
        (option) => option.textContent.trim().toLowerCase() === typed,
      );
      return found.length === 1 ? found[0] : null;
    }

    // Text that names nothing must not look like a choice.
    complain(isWrong) {
      this.problemTarget.hidden = !isWrong;
      this.inputTarget.toggleAttribute("aria-invalid", isWrong);
    }

    refuseUnresolved(event) {
      if (!this.isTyping) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      this.isSaving = this.isSearching;
      this.complain(!this.isSaving);
      reveal(this.element);
      this.inputTarget.focus();
      if (!this.isSaving) return;
      // The search is still running. Save once it has found what was typed.
      this.submitter = event.submitter;
      this.search();
    }

    // The answer may arrive after the user has moved on, or tried to save.
    settled() {
      const { isSaving } = this;
      this.isSaving = false;
      const hasLeft = document.activeElement !== this.inputTarget;
      if (this.isTyping && (isSaving || hasLeft || !this.problemTarget.hidden)) {
        const match = this.match();
        if (match) this.choose(match);
        else afterPress(() => this.complain(this.isTyping));
      }
      if (isSaving && !this.isTyping) this.form.requestSubmit(this.submitter);
    }

    addTags(texts) {
      this.stop();
      const taken = new Set(this.chosen.map((option) => option.value));
      for (const text of new Set(texts.map((one) => one.trim()))) {
        if (text && !taken.has(text)) {
          this.selectTarget.append(new Option(text, text, true, true));
        }
      }
      this.close();
      this.render();
      changed(this.selectTarget);
    }

    address(page) {
      if (!this.hasSourceValue) return super.address(page);
      const url = new URL(this.urlValue, document.baseURI);
      const query = { q: this.term, page, forward: JSON.stringify(this.forwarded()) };
      for (const [name, value] of Object.entries(query)) url.searchParams.set(name, value);
      return url;
    }

    async load(page) {
      if (this.urlValue) return super.load(page);
      this.show([]); // Tags that aren't looked up anywhere.
      return true;
    }

    // Values that the package's view gets to narrow its answers.
    forwarded() {
      const values = {};
      const own = this.selectTarget;
      for (const { type, src, dst, val } of this.sourceValue.forward ?? []) {
        if (type === "const") values[dst] = val;
        else if (type === "self") values[dst ?? "self"] = sentValue([own]);
        else {
          const found = this.neighbours(src);
          if (found.length) values[dst ?? src] = sentValue(found);
        }
      }
      return values;
    }

    // In the same row of an inline, or else in the form around it.
    neighbours(name) {
      const parts = this.selectTarget.name.split("-").slice(0, -1);
      for (; ; parts.pop()) {
        const full = [...parts, name].join("-");
        const found = this.form?.querySelectorAll(`[name="${CSS.escape(full)}"]`) ?? [];
        if (found.length || !parts.length) return [...found];
      }
    }

    understand(results) {
      const { html, tags } = this.sourceValue;
      const plain = (text) =>
        html ? new DOMParser().parseFromString(text, "text/html").body.textContent : text;
      const found = results
        .flatMap((result) => result.children ?? [result])
        .map(({ id, text, selected_text: label, create_id: isNew }) => ({
          id: tags ? plain(text) : id,
          text: plain(text),
          label: plain(label ?? text),
          isNew,
        }));
      const typed = this.term.trim();
      const isKnown = found.some(({ text }) => text.toLowerCase() === typed.toLowerCase());
      if (tags && typed && !isKnown) found.push({ id: typed, text: typed });
      return found;
    }

    // The package's view makes a new object of what was typed.
    async create(item) {
      const body = new FormData();
      body.set("text", item.dataset.value);
      body.set("forward", JSON.stringify(this.forwarded()));
      const token = this.form?.querySelector("[name=csrfmiddlewaretoken]")?.value;
      let answer;
      try {
        const response = await fetch(this.urlValue, {
          method: "POST",
          body,
          headers: { "X-CSRFToken": token },
        });
        answer = await response.json();
      } catch {
        answer = { error: this.failedValue };
      }
      if ("error" in answer) {
        this.statusTarget.textContent = answer.error;
        this.statusTarget.hidden = false;
      } else {
        this.pick(new Option(answer.text, answer.id, true, true));
      }
    }

    show(results, append) {
      if (this.hasSourceValue) results = this.understand(results);
      if (this.isMultiple) {
        const taken = new Set(this.chosen.map((option) => option.value));
        results = results.filter(({ id }) => !taken.has(String(id)));
      }
      super.show(results, append);
      if (document.activeElement !== this.inputTarget) return;
      if (!this.isOpen) {
        this.panelTarget.showPopover();
        window.addEventListener("scroll", this.place, true);
        window.addEventListener("resize", this.place);
      }
      this.position();
      this.more();
    }

    position() {
      const box = this.inputTarget.getBoundingClientRect();
      const { panelTarget: panel, listTarget: list } = this;
      list.style.maxHeight = "";
      // Stop above the Save buttons, so that they can be pressed while the list is open.
      const buttons = this.form?.querySelector(".br-form-buttons")?.getBoundingClientRect();
      const isInTheWay = buttons && buttons.top >= box.bottom;
      const bottom = Math.min(window.innerHeight, isInTheWay ? buttons.top : Infinity);
      const below = bottom - box.bottom - 8;
      const isAbove = below < panel.offsetHeight && box.top - 8 > below;
      // Zoomed in, there may not be room for all of it on either side.
      const room = (isAbove ? box.top - 8 : below) - (panel.offsetHeight - list.offsetHeight);
      if (list.offsetHeight > room) list.style.maxHeight = `${Math.max(room, 40)}px`;
      const top = isAbove ? box.top - panel.offsetHeight - 4 : box.bottom + 4;
      panel.style.minWidth = `${box.width}px`;
      const furthest = window.innerWidth - panel.offsetWidth - 4;
      panel.style.left = `${Math.max(4, Math.min(box.left, furthest))}px`;
      panel.style.top = `${top}px`;
    }

    close() {
      if (this.isOpen) this.panelTarget.hidePopover();
      this.active = -1;
      this.inputTarget.setAttribute("aria-expanded", false);
      this.inputTarget.removeAttribute("aria-activedescendant");
      window.removeEventListener("scroll", this.place, true);
      window.removeEventListener("resize", this.place);
    }

    choose(item) {
      this.stop();
      const { label, value, isNew } = item.dataset;
      if (isNew !== undefined) this.create(item);
      else this.pick(new Option(label ?? item.textContent, value, true, true));
    }

    pick(option) {
      if (this.isMultiple) {
        this.selectTarget.append(option);
        this.inputTarget.value = "";
      } else {
        this.replace(option);
      }
      this.close();
      this.render();
      changed(this.selectTarget);
    }

    replace(option) {
      for (const old of this.chosen) old.remove();
      if (option) this.selectTarget.append(option);
      else this.selectTarget.value = "";
    }

    clear() {
      this.replace(null);
      this.render();
      changed(this.selectTarget);
      this.inputTarget.focus();
    }

    left() {
      this.close();
      if (this.isTyping) {
        const match = this.match();
        if (match) this.choose(match);
        // If the search is still running, its answer decides.
        else if (!this.isSearching) afterPress(() => this.complain(this.isTyping));
        return;
      }
      // For a required field too: saving then asks for it.
      if (this.typed && !this.isMultiple && this.chosen.length) {
        this.replace(null);
        changed(this.selectTarget);
      }
      this.render();
    }
  }

  class ArrayController extends Controller {
    static targets = ["list", "blank", "add", "marker"];
    static values = { name: String };

    connect() {
      // As one value, because Django refuses a form with more than a thousand.
      this.join = ({ formData }) => {
        const [, ...items] = formData.getAll(this.nameValue);
        if (items.length) formData.set(this.nameValue, JSON.stringify(items));
      };
      this.form = this.element.closest("form");
      this.form?.addEventListener("formdata", this.join);
    }

    disconnect() {
      this.form?.removeEventListener("formdata", this.join);
    }

    add() {
      this.listTarget.append(this.blankTarget.content.cloneNode(true));
      this.listTarget.lastElementChild.querySelector("input, select").focus();
    }

    remove(event) {
      event.target.closest("li").remove();
      changed(this.markerTarget);
      this.addTarget.focus();
    }
  }

  // Pop-ups: another admin page in a frame, which posts its outcome back.

  function openPopup(url, closeLabel, onResult) {
    const dialog = document.createElement("dialog");
    dialog.className = "br-dialog";
    const close = document.createElement("button");
    close.type = "button";
    close.className = "br-dialog-close";
    close.textContent = "×";
    close.setAttribute("aria-label", closeLabel);
    const frame = document.createElement("iframe");
    frame.src = url;
    frame.addEventListener("load", () => {
      if (!frame.contentDocument) {
        // The browser says nothing but shows an empty box.
        const line = document.createElement("p");
        line.className = "p-4";
        line.role = "alert";
        line.textContent = document.getElementById("br-notice")?.dataset.blocked;
        frame.replaceWith(line);
        return;
      }
      const title = frame.contentDocument.querySelector("h1")?.textContent;
      if (!title) return;
      frame.title = title;
      dialog.setAttribute("aria-label", title);
    });
    const bar = document.createElement("div");
    bar.className = "br-dialog-bar";
    bar.append(close);
    dialog.append(bar, frame);

    const leave = () => {
      const form = frame.contentDocument?.querySelector("[data-br-unsaved-dirty-value=true]");
      if (form && !window.confirm(form.getAttribute("data-br-unsaved-message-value"))) return;
      // Asked already, so the browser needn't.
      form?.setAttribute("data-br-unsaved-dirty-value", "false");
      dialog.close();
    };
    const receive = (event) => {
      const isOurs =
        event.origin === window.location.origin && event.source === frame.contentWindow;
      if (isOurs && event.data?.backroom === "leave") leave();
      if (!isOurs || event.data?.backroom !== "popup") return;
      dialog.close();
      onResult(event.data);
    };
    window.addEventListener("message", receive);
    close.addEventListener("click", leave);
    dialog.addEventListener("cancel", (event) => {
      event.preventDefault();
      leave();
    });
    dialog.addEventListener("close", () => {
      window.removeEventListener("message", receive);
      dialog.remove();
    });
    document.body.append(dialog);
    dialog.showModal();
  }

  class RelatedController extends Controller {
    static targets = ["one"];
    static values = { model: String, close: String };

    connect() {
      this.refresh();
    }

    get select() {
      return this.element.querySelector("select[name]");
    }

    refresh() {
      const value = this.select?.value;
      // While what was typed is being looked up, the links are there already. Otherwise
      // the number of times to press Tab would depend on the connection.
      const typed = this.element.querySelector("[role=combobox]")?.value.trim();
      for (const link of this.oneTargets) {
        link.hidden = !value && !typed;
        link.tabIndex = 0;
        link.toggleAttribute("aria-disabled", !value);
        if (value) {
          link.href = link.dataset.url.replace("__id__", encodeURIComponent(value));
        } else {
          link.removeAttribute("href");
        }
      }
    }

    open(event) {
      if (!event.currentTarget.href) return;
      if (event.ctrlKey || event.metaKey || event.shiftKey) return;
      event.preventDefault();
      openPopup(event.currentTarget.href, this.closeValue, (result) => {
        this.dispatch("picked", { detail: result });
        this.apply(result);
      });
    }

    apply({ action = "add", value, new_value: newValue, obj }) {
      if (!this.modelValue) return;
      for (const { select, isHere } of this.everySelect()) {
        const option = [...select.options].find((o) => o.value === String(value));
        if (action === "add") {
          // An autocomplete only lists what it has chosen.
          if (isHere || !select.closest(".br-choose")) {
            if (isHere && !select.multiple && select.closest(".br-choose")) {
              for (const old of [...select.options]) if (old.value) old.remove();
            }
            select.append(new Option(obj, value, false, false));
            if (isHere) select.options[select.options.length - 1].selected = true;
          }
        } else if (action === "change" && option) {
          option.textContent = obj;
          option.value = newValue;
        } else if (action === "delete") {
          option?.remove();
        }
        select.dispatchEvent(new Event("backroom:options"));
      }
      if (this.select) changed(this.select);
      else if (action === "add") this.addChoice(value, obj);
    }

    // Other fields for the same kind of object, and the rows still to be added.
    *everySelect() {
      const selector = `[data-br-related-model-value="${this.modelValue}"]`;
      const templates = [...document.querySelectorAll("template")];
      for (const root of [document, ...templates.map((t) => t.content)]) {
        for (const element of root.querySelectorAll(selector)) {
          const select = element.querySelector("select[name]");
          if (select) yield { select, isHere: element === this.element };
        }
      }
    }

    // Radio buttons and checkboxes.
    addChoice(value, text) {
      const last = [...this.element.querySelectorAll("label:has(input)")].at(-1);
      if (!last) return;
      const row = last.parentElement.cloneNode(true);
      const input = row.querySelector("input");
      const label = row.querySelector("label");
      input.value = value;
      input.id = `${input.id}_${value}`;
      input.checked = true;
      label.htmlFor = input.id;
      label.replaceChildren(input, ` ${text}`);
      last.parentElement.after(row);
      changed(input);
    }
  }

  class RawIdController extends Controller {
    static targets = ["names", "lookup"];
    static values = { list: Boolean };

    connect() {
      this.input = this.element.querySelector("input");
      this.forget = () => (this.namesTarget.textContent = "");
      this.input.addEventListener("input", this.forget);
    }

    disconnect() {
      this.input.removeEventListener("input", this.forget);
    }

    picked({ detail: { value, obj } }) {
      const ids = this.input.value
        .split(",")
        .map((id) => id.trim())
        .filter(Boolean);
      if (this.listValue && ids.length) {
        if (ids.includes(value)) return;
        this.input.value = [...ids, value].join(",");
        const names = this.namesTarget.textContent;
        this.namesTarget.textContent = names ? `${names}, ${obj}` : obj;
      } else {
        this.input.value = value;
        this.namesTarget.textContent = obj;
      }
      changed(this.input);
      this.input.focus();
    }
  }

  // A row in a pop-up list.
  class PickController extends Controller {
    choose(event) {
      event.preventDefault();
      const { value, text } = event.params;
      const opener = window.parent !== window ? window.parent : window.opener;
      if (opener?.dismissRelatedLookupPopup) {
        // A form of Django's own, in a window.
        opener.dismissRelatedLookupPopup(window, value);
        return;
      }
      opener?.postMessage(
        { backroom: "popup", action: "pick", value: String(value), obj: String(text) },
        window.location.origin,
      );
    }
  }

  // Rows of related objects: add, remove and reorder.
  const FIELDS = "input:not([type=hidden]), select:not([hidden]), textarea:not([hidden])";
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

  // A new form starts with its first field ready to type in.
  class FirstFieldController extends Controller {
    connect() {
      requestAnimationFrame(() => {
        // A finger would bring up the keyboard before they've seen the form.
        if (!window.matchMedia("(pointer: fine)").matches) return;
        if (![document.body, null].includes(document.activeElement)) return;
        [...this.element.querySelectorAll(`[data-field] :is(${FIELDS})`)]
          .find((field) => !field.disabled && field.checkVisibility())
          ?.focus({ preventScroll: true });
      });
    }
  }

  // Picks the format that a file's name ends in.
  class GuessFormatController extends Controller {
    connect() {
      this.guess = ({ target }) => {
        const ending = target.files?.[0]?.name.split(".").pop().toLowerCase();
        // Before django-import-export 4, it had the second name.
        const { format: current, input_format } = this.element.elements;
        const format = current ?? input_format;
        if (!ending || !format?.options) return;
        for (const option of format.options) {
          if (option.text.trim().toLowerCase() === ending) format.value = option.value;
        }
      };
      this.element.addEventListener("change", this.guess);
    }

    disconnect() {
      this.element.removeEventListener("change", this.guess);
    }
  }

  class CheckAllController extends Controller {
    static targets = ["all"];

    toggle() {
      const group = this.allTarget.closest("[role='group']");
      for (const box of group.querySelectorAll("[type='checkbox']")) {
        box.checked = this.allTarget.checked;
      }
    }
  }

  // Puts back a field as it is with its default value, whatever kind it is.
  class DefaultController extends Controller {
    static targets = ["field", "template"];

    restore() {
      const copy = this.templateTarget.content.cloneNode(true);
      this.fieldTarget.replaceChildren(copy);
      const inputs = "input:not([type=hidden]), select, textarea, trix-editor";
      const input = this.fieldTarget.querySelector(inputs);
      this.fieldTarget.dispatchEvent(new Event("change", { bubbles: true }));
      input?.focus();
    }
  }

  // A box with a tick for "nothing", which what they type replaces.
  class ClearableController extends Controller {
    typed(event) {
      if (event.target.type === "checkbox") return;
      const boxes = this.element.querySelectorAll("[type='checkbox']");
      boxes[boxes.length - 1].checked = false;
    }
  }

  application.register("br-clearable", ClearableController);
  application.register("br-default", DefaultController);
  application.register("br-guess-format", GuessFormatController);
  application.register("br-check-all", CheckAllController);
  application.register("br-first-field", FirstFieldController);
  application.register("br-conditions", ConditionsController);
  application.register("br-prepopulate", PrepopulateController);
  application.register("br-tabs", TabsController);
  application.register("br-problems", ProblemsController);
  application.register("br-now", NowController);
  application.register("br-rich-text", RichTextController);
  application.register("br-picker", PickerController);
  application.register("br-choose", ChooseController);
  application.register("br-array", ArrayController);
  application.register("br-related", RelatedController);
  application.register("br-raw-id", RawIdController);
  application.register("br-pick", PickController);
  application.register("br-inline", InlineController);
  // pictures.js adds what it does with files.
  window.Backroom.InlineController = InlineController;
  application.register("br-later", LaterController);
})();
