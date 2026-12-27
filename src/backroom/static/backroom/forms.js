// Behaviour of the form pages: dates, numbers, conditional fields, tabs and the like. Loaded
// after app.js. What needs more room has a script of its own: choosing.js, editor.js,
// inlines.js and pictures.js.
(() => {
  const { Controller } = window.Stimulus;
  const { application, own, remark } = window.Backroom;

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

  // Boxes that someone can type in or choose from.
  const FIELDS = "input:not([type=hidden]), select:not([hidden]), textarea:not([hidden])";

  // For the scripts after this one.
  Object.assign(window.Backroom, { arrows, changed, FIELDS, reveal });

  // Date boxes read "26" as the year 26. Same rule as Django's own admin. Only for a year
  // they've just typed that way: a stored 0026 looks the same, and stays.
  function completeYear(input) {
    if (typed.input !== input || !typed.short || typed.short !== input.value) return;
    typed.short = "";
    const [, year, rest] = /^00(\d\d)(-.*)$/.exec(input.value);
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
    // Firefox says that it goes to the page around the box.
    const target = event.target.type === "date" ? event.target : document.activeElement;
    if (target?.type !== "date" || target.readOnly) return;
    const text = event.clipboardData.getData("text").trim();
    const date = readDate(text);
    event.preventDefault();
    remark(target, date || !text ? "" : "badDate", text.slice(0, 40));
    if (!date) return;
    target.value = date;
    // What they typed before no longer counts.
    startTyping(target);
    changed(target);
  });

  // Typing "1/5/2027" without zeros confuses some browsers, which move on to the next
  // part too early. So keep track of the keys, and read those once they're a whole date.
  const typed = { input: null };

  function startTyping(input) {
    Object.assign(typed, {
      input,
      keys: "",
      // All digits since they came to the box, with a space where they went to another part.
      digits: "",
      // The last key, until the box has changed because of it.
      key: "",
      year: yearOf(input),
      // The box's value, if its year was typed with two digits.
      short: "",
    });
  }

  function yearOf(input) {
    return input.value.split("-")[0];
  }

  document.addEventListener("focusin", ({ target }) => {
    if (target.type === "date") startTyping(target);
  });

  document.addEventListener("pointerdown", ({ target }) => {
    // Pressing the mouse elsewhere comes before this box is left, so it doesn't count.
    if (target === typed.input) {
      Object.assign(typed, { keys: "", digits: `${typed.digits} ` });
    }
  });

  document.addEventListener("reset", ({ target }) => {
    if (typed.input?.form === target) typed.input = null;
  });

  document.addEventListener("keydown", (event) => {
    const { target, key } = event;
    // Shift changes nothing yet: it may be for a slash, or for Tab.
    if (target.type !== "date" || event.ctrlKey || event.metaKey || key === "Shift") return;
    if (target !== typed.input) startTyping(target);
    // The keys that change a date. With Alt, or others, the calendar opens.
    const isEdit = /^(\d|ArrowUp|ArrowDown|Backspace|Delete)$/.test(key) && !event.altKey;
    // Firefox reads a year only as they go on from it, so until then the key before counts.
    const isNext = /^([./-]|ArrowLeft|ArrowRight|Tab|Enter)$/.test(key) && !event.altKey;
    if (!isNext) typed.key = isEdit ? key : "";
    typed.digits += /^\d$/.test(key) ? key : " ";
    if (/^[\d./-]$/.test(key)) typed.keys += key;
    // Anything else, such as an arrow, changes what the keys before it meant.
    else if (key !== "Enter" && key !== "Tab") typed.keys = "";
  });

  document.addEventListener("input", ({ target, isTrusted }) => {
    if (target !== typed.input) return;
    const { key } = typed;
    // As they leave, Chromium turns a year of 0 into 1. That's no edit of theirs.
    if (!key && target !== document.activeElement) return;
    // From the calendar, or a script.
    if (!key || !isTrusted) return startTyping(target);
    typed.key = "";
    const year = yearOf(target);
    // Empty while a part is missing.
    if (!year) return;
    if (year !== typed.year) typed.short = /\d/.test(key) && isShort(year) ? target.value : "";
    else if (typed.short) typed.short = target.value;
    typed.year = year;
  });

  // Whether they typed "26" for 0026, and not "0026". A day before it, or a month, may
  // run into it: "122226" or "121026".
  function isShort(year) {
    const isTyped = new RegExp(`(^|[ 1-9]|[1-3]0)${year.slice(2)}( |$)`).test(typed.digits);
    return year.startsWith("00") && isTyped && !typed.digits.includes(year);
  }

  function useTyped(input) {
    if (typed.input !== input || input.readOnly) return;
    const isWhole = /\d{4}$|^\d{4}\D|^\d+([./-])\d+\1\d\d$/.test(typed.keys);
    if (isWhole) learnOrder(typed.keys, input.value);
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

  // Whether the month comes first in a date box. Pages aren't told. It goes by the browser's own
  // language, which isn't always navigator.language, the one that pages are asked for in. On
  // Windows and macOS the system's settings count too, so also see what a box makes of the keys.
  const names = new Intl.DateTimeFormat().formatToParts().map(({ type }) => type);
  const order = { isMonthFirst: names.indexOf("month") < names.indexOf("day") };

  function learnOrder(keys, value) {
    const [first, second, year] = keys.split(/[/-]/);
    if (!year || first.length > 2) return;
    const fits = [true, false].filter((isMonthFirst) => {
      const [month, day] = isMonthFirst ? [first, second] : [second, first];
      const read = `-${month.padStart(2, 0)}-${day.padStart(2, 0)}`;
      return value.endsWith(read) || value === misread(keys, isMonthFirst);
    });
    if (fits.length === 1) [order.isMonthFirst] = fits;
  }

  // Chromium and Firefox go on to the next part once no other digit fits, whatever is typed
  // between them. So 1/5/2027 becomes 15/2/0027, or 12/20/0027 with the month first. There's no
  // value if that's no day: 3/2/2027 becomes 31/2/0027.
  function misread(keys, isMonthFirst) {
    let digits = keys.replace(/\D/g, "");
    const take = (most) => {
      const length = digits[0] * 10 > most ? 1 : 2;
      const number = Math.min(digits.slice(0, length), most);
      digits = digits.slice(length);
      return String(number).padStart(2, 0);
    };
    const [first, second] = isMonthFirst ? [take(12), take(31)] : [take(31), take(12)];
    const [month, day] = isMonthFirst ? [first, second] : [second, first];
    const date = `${digits.padStart(4, 0)}-${month}-${day}`;
    return isDay(date) ? date : "";
  }

  function readDate(text) {
    const match = /^\s*(\d{1,4})\s*([./-])\s*(\d{1,2})\s*\2\s*(\d{1,4})\.?\s*$/.exec(text);
    if (!match) return null;
    const [, first, separator, second, third] = match;
    let [year, month, day] = [first, second, third];
    if (first.length < 3) {
      // With slashes, in the order the box itself uses.
      const isMonthFirst = separator !== "." && order.isMonthFirst;
      year = third.length < 3 ? `${third < 69 ? 20 : 19}${third.padStart(2, 0)}` : third;
      [month, day] = isMonthFirst ? [first, second] : [second, first];
    }
    const date = `${year}-${month.padStart(2, 0)}-${day.padStart(2, 0)}`;
    return isDay(date) ? date : null;
  }

  // Not 31 February, or a month of 13.
  function isDay(date) {
    const parsed = new Date(`${date}T00:00:00Z`);
    return !Number.isNaN(parsed.getTime()) && parsed.toISOString().startsWith(date);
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
        // With Enter, Firefox would send the date from before the year was typed.
        if (input === typed.input && typed.key && input === document.activeElement) {
          input.blur();
          input.focus();
        }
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
      // Rows get another number when one before them is removed, so remember the places
      // themselves.
      this.places = new Map(this.linkTargets.map((link) => [link, this.named(link)]));
      this.forget = ({ detail }) => this.removed(detail.formsetName);
      document.addEventListener("formset:removed", this.forget);
      // Once Turbo has finished its own focus handling.
      requestAnimationFrame(() => this.linkTargets[0]?.focus());
    }

    disconnect() {
      document.removeEventListener("formset:removed", this.forget);
      this.places.clear();
    }

    named(link) {
      return document.getElementById(link.getAttribute("href").slice(1));
    }

    // A row that's gone took its mistakes along.
    removed(prefix) {
      for (const [link, place] of this.places) {
        const isInRow = link.getAttribute("href").includes(`${prefix}-`);
        if (!isInRow || !place || place.isConnected) continue;
        this.places.delete(link);
        link.closest("li").remove();
        if (!this.places.size) this.element.remove();
      }
    }

    go(event) {
      const link = event.currentTarget;
      const known = this.places.get(link);
      let target = known?.isConnected ? known : this.named(link);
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
      this.listTarget.lastElementChild.querySelector("input, select, textarea").focus();
    }

    remove(event) {
      event.target.closest("li").remove();
      changed(this.markerTarget);
      this.addTarget.focus();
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
  application.register("br-array", ArrayController);
})();
