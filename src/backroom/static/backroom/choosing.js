// Choosing related objects: two lists, looking them up, and other pages in a pop-up. Loaded
// after forms.js.
(() => {
  const { Controller } = window.Stimulus;
  const { application, ComboboxController, changed, reveal } = window.Backroom;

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
      // The next choice slides under the second click of a double-click. Two quick taps are
      // meant for two choices.
      if (!button || (event.detail > 1 && event.pointerType !== "touch")) return;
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
  // The example shop uses this one, and projects may have copied that.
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
      // What the server said about it stays until the form is sent again.
      this.isRefused ??= this.inputTarget.getAttribute("aria-invalid") === "true";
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
      const { inputTarget: input, problemTarget: problem } = this;
      problem.hidden = !isWrong;
      if (isWrong || this.isRefused) input.setAttribute("aria-invalid", "true");
      else input.removeAttribute("aria-invalid");
      // Read out with the box, for someone who comes back to it.
      const notes = new Set((input.getAttribute("aria-describedby") ?? "").split(/\s+/));
      if (isWrong) notes.add(problem.id);
      else notes.delete(problem.id);
      const text = [...notes].filter(Boolean).join(" ");
      if (text) input.setAttribute("aria-describedby", text);
      else input.removeAttribute("aria-describedby");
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

  // Pop-ups: another admin page in a frame, which posts its outcome back. There's one at a
  // time. The browser's Back button takes it away with the page, without closing it.
  let popup = null;
  window.addEventListener("message", ({ origin, source, data }) => {
    const isOurs = origin === window.location.origin && source === popup?.frame.contentWindow;
    if (source && isOurs) popup.receive(data);
  });

  function openPopup(link, closeLabel, onResult) {
    const dialog = document.createElement("dialog");
    dialog.className = "br-dialog";
    const close = document.createElement("button");
    close.type = "button";
    close.className = "br-dialog-close";
    close.textContent = "×";
    close.setAttribute("aria-label", closeLabel);
    const frame = document.createElement("iframe");
    frame.src = link.href;
    // Until its page is there and has a title.
    const name = link.getAttribute("aria-label") ?? link.textContent.trim();
    frame.title = name;
    dialog.setAttribute("aria-label", name);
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
    popup = {
      frame,
      receive(data) {
        if (data?.backroom === "leave") leave();
        if (data?.backroom !== "popup") return;
        dialog.close();
        onResult(data);
      },
    };
    close.addEventListener("click", leave);
    dialog.addEventListener("cancel", (event) => {
      event.preventDefault();
      leave();
    });
    dialog.addEventListener("close", () => {
      dialog.remove();
      if (popup?.frame === frame) popup = null;
    });
    document.body.append(dialog);
    dialog.showModal();
  }

  class RelatedController extends Controller {
    static targets = ["one"];
    static values = { model: String, close: String };

    connect() {
      this.refresh();
      // Select2 fires no event of the browser's when something is chosen. But it writes the name.
      this.observer = new MutationObserver(() => this.refresh());
      this.observer.observe(this.element, { childList: true, subtree: true });
    }

    disconnect() {
      this.observer.disconnect();
    }

    get select() {
      return this.element.querySelector("select[name]");
    }

    refresh() {
      const value = this.select?.value;
      // While what was typed is being looked up, the links are there already. Otherwise
      // the number of times to press Tab would depend on the connection.
      const typed = this.element.querySelector("input[role=combobox]")?.value.trim();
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
      openPopup(event.currentTarget, this.closeValue, (result) => {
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

  // Some packages have a link of their own that opens a list, such as django-filer's to choose
  // a file. Django's script opens those in a window, which tells ours what was chosen. Without
  // one, the link would lead away from the form.
  let windows = 0;
  document.addEventListener("click", (event) => {
    const link = event.target.closest?.("a.related-lookup[id][href]");
    if (!link || event.defaultPrevented) return;
    event.preventDefault();
    const url = new URL(link.href);
    url.searchParams.set("_popup", "1");
    windows += 1;
    const name = `${link.id.replace(/^lookup_/, "")}__${windows}`;
    window.open(url, name, "height=768,width=1024,resizable=yes,scrollbars=yes")?.focus();
  });

  // For the list of ours that such a window may show.
  window.dismissRelatedLookupPopup ??= (popup, value) => {
    const input = document.getElementById(popup.name.replace(/__\d+$/, ""));
    if (!input) return;
    const isList = input.classList.contains("vManyToManyRawIdAdminField") && input.value;
    input.value = isList ? `${input.value},${value}` : value;
    changed(input);
    popup.close();
  };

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
      if (window.parent === window && opener?.dismissRelatedLookupPopup) {
        // Opened in a window, by a form of Django's own or by someone else's link.
        opener.dismissRelatedLookupPopup(window, value);
        return;
      }
      opener?.postMessage(
        { backroom: "popup", action: "pick", value: String(value), obj: String(text) },
        window.location.origin,
      );
    }
  }

  application.register("br-picker", PickerController);
  application.register("br-choose", ChooseController);
  application.register("br-related", RelatedController);
  application.register("br-raw-id", RawIdController);
  application.register("br-pick", PickController);
})();
