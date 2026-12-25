// Lists that are a tree: open a branch, and move a row by dragging it or by saying where.
// The other end is in treeview.py. Branches are ordinary rows of the table, each with how
// deep it is and what it's inside of.
(() => {
  const { Controller } = window.Stimulus;
  const { application, ComboboxController, say } = window.Backroom;

  const STEP = 100;
  // Which branches are open, for as long as this tab is.
  const OPEN = "backroom-tree";
  const MOST_OPEN = 100;
  // How far the pointer goes before a press becomes a drag.
  const SLACK = 5;
  const OPENS_AFTER = 700;

  const levelOf = (row) => Number(row.dataset.level);
  const isDetails = (row) => row?.matches(".br-details-row");

  // Of this list, without what narrows it.
  const listAddress = () => {
    const url = new URL(window.location.href);
    url.search = "";
    url.hash = "";
    return url;
  };

  class TreeController extends Controller {
    static values = { sorts: Boolean, page: Number };

    connect() {
      this.open = this.remembered();
      if (this.open.size && !this.element.querySelector("[aria-expanded=true][id^=branch-]")) {
        this.refresh();
      }
    }

    disconnect() {
      this.stopDrag?.();
    }

    // Which are open

    get storageKey() {
      return `${OPEN}:${window.location.pathname}`;
    }

    remembered() {
      try {
        return new Map(JSON.parse(sessionStorage.getItem(this.storageKey)) ?? []);
      } catch {
        return new Map();
      }
    }

    remember(key, shown) {
      this.open.delete(key);
      if (shown) this.open.set(key, shown);
      // The ones opened first are the first to be forgotten.
      while (this.open.size > MOST_OPEN) this.open.delete(this.open.keys().next().value);
      try {
        sessionStorage.setItem(this.storageKey, JSON.stringify([...this.open]));
      } catch {
        // They're closed the next time.
      }
    }

    // Rows

    get rows() {
      return [...this.element.querySelectorAll(":scope > tr[data-key]")];
    }

    rowOf(key) {
      return this.rows.find((row) => row.dataset.key === key);
    }

    // The row's own details, and everything inside it.
    under(row) {
      const own = isDetails(row.nextElementSibling) ? row.nextElementSibling : null;
      const inside = [];
      let next = (own ?? row).nextElementSibling;
      while (next && (isDetails(next) || levelOf(next) > levelOf(row))) {
        inside.push(next);
        next = next.nextElementSibling;
      }
      return { own, inside };
    }

    toggle({ currentTarget }) {
      const row = currentTarget.closest("tr");
      if (currentTarget.getAttribute("aria-expanded") === "true") this.close(row);
      else this.show(row);
    }

    close(row) {
      this.toggleOf(row)?.setAttribute("aria-expanded", "false");
      this.remember(row.dataset.key, 0);
      for (const one of this.under(row).inside) one.remove();
    }

    toggleOf(row) {
      return row.querySelector("[id^=branch-]");
    }

    async show(row, shown = STEP) {
      const { key } = row.dataset;
      const toggle = this.toggleOf(row);
      if (!toggle || toggle.ariaBusy === "true") return;
      toggle.ariaBusy = "true";
      this.remember(key, shown);
      const html = await this.fetchRows({ _tree_inside: key, _tree_level: levelOf(row) + 1 });
      toggle.ariaBusy = null;
      if (html === null) {
        if (toggle.getAttribute("aria-expanded") !== "true") this.remember(key, 0);
        return;
      }
      if (!row.isConnected) return;
      toggle.setAttribute("aria-expanded", "true");
      const { own, inside } = this.under(row);
      for (const one of inside) one.remove();
      const template = document.createElement("template");
      template.innerHTML = html;
      (own ?? row).after(template.content);
    }

    async more({ currentTarget }) {
      const { parent } = currentTarget.closest("tr").dataset;
      const last = currentTarget.closest("tr").previousElementSibling?.dataset.key;
      currentTarget.disabled = true;
      await this.show(this.rowOf(parent), Number(currentTarget.dataset.shown) + STEP);
      currentTarget.disabled = false;
      // Where they were, since the button is gone.
      this.rowOf(last)?.querySelector("a, button")?.focus();
    }

    address(params) {
      const url = new URL(window.location.href);
      for (const [name, value] of Object.entries(params)) url.searchParams.set(name, value);
      return url;
    }

    // Answers null if there's nothing to show.
    async fetchRows(params) {
      const open = [...this.open].map(([key, shown]) => `${quote(key)}:${shown}`).join(",");
      const asked = { _tree: "rows", _tree_open: open, ...params };
      if (asked._tree_inside) asked._tree_inside = quote(asked._tree_inside);
      try {
        const response = await fetch(this.address(asked), {
          cache: "no-store",
          redirect: "manual",
        });
        if (isLoggedOut(response)) say("loggedOut", "logIn");
        else if (response.ok) return await response.text();
        else say("part");
      } catch {
        say("part");
      }
      return null;
    }

    // Draw all of it again. Rows that are there already keep their ticks and the focus.
    async refresh() {
      const html = await this.fetchRows({});
      if (html === null || !this.element.isConnected) return;
      for (const row of this.element.querySelectorAll(".br-details-row")) {
        row.previousElementSibling
          ?.querySelector("[data-controller~=br-expand]")
          ?.setAttribute("aria-expanded", "false");
        row.remove();
      }
      const stream = document.createElement("turbo-stream");
      stream.setAttribute("action", "update");
      stream.setAttribute("method", "morph");
      stream.setAttribute("target", this.element.id);
      const template = document.createElement("template");
      template.innerHTML = html;
      stream.append(template);
      document.body.append(stream);
      await stream.renderPromise;
      for (const row of this.rows) {
        const { nextElementSibling: next } = row;
        const isOpen = next !== null && levelOf(next) > levelOf(row);
        this.toggleOf(row)?.setAttribute("aria-expanded", String(isOpen));
      }
    }

    // Moving

    // From the dialog. See below.
    asked({ detail }) {
      this.move(this.rowOf(detail.key), detail.place, detail.target);
    }

    move(row, place, target) {
      const sent = { _tree_move: row.dataset.key, place, target, was: row.dataset.parent };
      const other = target && this.rowOf(target);
      if (other) sent.target_was = other.dataset.parent;
      return this.send(sent);
    }

    async send(sent) {
      if (this.isSending) return;
      this.isSending = true;
      this.element.ariaBusy = "true";
      const body = new FormData();
      for (const [name, value] of Object.entries(sent)) body.set(name, value);
      const token = document.querySelector("[name=csrfmiddlewaretoken]")?.value;
      if (token) body.set("csrfmiddlewaretoken", token);
      try {
        const response = await fetch(listAddress(), {
          method: "POST",
          body,
          redirect: "manual",
        });
        if (isLoggedOut(response)) say("loggedOut", "logIn");
        else if (response.ok || response.status === 409) {
          this.tell(await response.text());
          // So that they see where it went.
          if (response.ok && sent.place === "inside" && sent.target) {
            this.remember(sent.target, this.open.get(sent.target) ?? STEP);
          }
          await this.refresh();
          const moved = this.rowOf(sent._tree_move);
          if (response.ok && moved) moved.dataset.news = "";
          // The row or the undo button that had it may be gone.
          if (document.activeElement === document.body) {
            moved?.querySelector(".br-handle")?.focus({ preventScroll: true });
          }
        } else say(response.status < 500 ? "refused" : "failed", null, { value: response.status });
      } catch {
        say("unsureAction");
      } finally {
        this.isSending = false;
        this.element.ariaBusy = null;
      }
    }

    tell(html) {
      document.querySelector("[data-notice=tree]")?.remove();
      const template = document.createElement("template");
      template.innerHTML = html.trim();
      const message = template.content.firstElementChild;
      document.getElementById("main").prepend(message);
      const undo = message.querySelector("[data-undo]");
      undo?.addEventListener("click", () => {
        const { undo: _, ...sent } = undo.dataset;
        this.send({ ...sent, undo: "1" });
      });
    }

    press({ currentTarget, detail }) {
      // The click at the end of a drag. One from the keyboard has no count.
      if (this.wasDragged && detail) return;
      const row = currentTarget.closest("tr");
      const name = currentTarget.dataset.name;
      this.dispatch("move", { target: window, detail: { key: row.dataset.key, name } });
    }

    // Dragging

    grab(event) {
      this.wasDragged = false;
      if (event.button || this.isSending) return;
      const handle = event.currentTarget;
      const row = handle.closest("tr");
      const start = event.clientY;
      handle.setPointerCapture(event.pointerId);
      let spot = null;
      let y = start;
      let isDragging = false;

      const look = () => {
        if (!isDragging) return;
        const found = this.spotAt(y, row);
        if (found?.row === spot?.row && found?.place === spot?.place) return;
        clearTimeout(this.opening);
        this.mark(spot, false);
        spot = found;
        this.mark(spot, true);
        const toggle = spot?.row && spot.place === "inside" && this.toggleOf(spot.row);
        if (toggle && toggle.getAttribute("aria-expanded") !== "true") {
          const { row: over } = spot;
          this.opening = setTimeout(() => this.show(over), OPENS_AFTER);
        }
      };
      // Near an edge of the window, the page goes on by itself.
      const scroll = () => {
        if (!isDragging) return;
        const edge = 60;
        const over = y < edge ? y - edge : Math.max(0, y - window.innerHeight + edge);
        if (over) {
          window.scrollBy(0, over / 4);
          look();
        }
        requestAnimationFrame(scroll);
      };
      const move = ({ clientY }) => {
        y = clientY;
        if (!isDragging && Math.abs(y - start) > SLACK) {
          isDragging = this.wasDragged = true;
          row.classList.add("br-dragging");
          requestAnimationFrame(scroll);
        }
        look();
      };
      const stop = () => {
        clearTimeout(this.opening);
        this.mark(spot, false);
        isDragging = false;
        row.classList.remove("br-dragging");
        handle.removeEventListener("pointermove", move);
        handle.removeEventListener("pointerup", drop);
        handle.removeEventListener("lostpointercapture", stop);
        window.removeEventListener("keydown", cancel, true);
        this.stopDrag = null;
      };
      const drop = () => {
        const chosen = isDragging && spot;
        stop();
        if (chosen) this.move(row, chosen.place, chosen.row?.dataset.key ?? "");
      };
      const cancel = (press) => {
        if (press.key !== "Escape") return;
        press.preventDefault();
        stop();
      };
      this.stopDrag = stop;
      handle.addEventListener("pointermove", move);
      handle.addEventListener("pointerup", drop);
      handle.addEventListener("lostpointercapture", stop);
      window.addEventListener("keydown", cancel, true);
    }

    // Where a row would go if it was let go at this height.
    spotAt(y, moving) {
      const inside = new Set([moving, ...this.under(moving).inside]);
      const rows = this.rows;
      for (const row of rows) {
        const { top, bottom, height } = row.getBoundingClientRect();
        if (y < top || y >= bottom) continue;
        if (inside.has(row)) return null;
        if (this.sortsValue) return { row, place: "inside" };
        const part = (y - top) / height;
        if (part < 0.28) return { row, place: "before" };
        const isOpen = this.toggleOf(row)?.getAttribute("aria-expanded") === "true";
        // Below an open one is above the first inside it.
        return { row, place: part > 0.72 && !isOpen ? "after" : "inside" };
      }
      const end = rows.at(-1).getBoundingClientRect().bottom;
      return y >= end && y < end + 60 ? { row: null, place: "inside" } : null;
    }

    mark(spot, isOn) {
      if (!spot) return;
      const place = spot.row ? spot.place : "end";
      (spot.row ?? this.element).classList.toggle(`br-drop-${place}`, isOn);
    }
  }

  // As compat.quote() has it in addresses, where a key may hold anything.
  function quote(key) {
    return key.replace(/[:/_#?;@&=+$,"[\]<>%\n\\]/g, (letter) => {
      return `_${letter.charCodeAt(0).toString(16).toUpperCase().padStart(2, "0")}`;
    });
  }

  function isLoggedOut(response) {
    return response.type === "opaqueredirect" || response.status === 401;
  }

  // Asks where a row should go. For the keyboard, for touch, and for places far away.
  class MoveController extends ComboboxController {
    static targets = ["title", "place", "search", "send"];

    connect() {
      this.opened = ({ detail }) => this.open(detail);
      window.addEventListener("br-tree:move", this.opened);
    }

    disconnect() {
      super.disconnect();
      window.removeEventListener("br-tree:move", this.opened);
      if (this.element.open) this.element.close();
    }

    open({ key, name }) {
      this.moving = key;
      this.titleTarget.textContent = this.titleTarget.dataset.text.replace("%s", name);
      this.placeTarget.value = "inside";
      this.element.showModal();
      this.choosePlace();
      this.placeTarget.focus();
    }

    choosePlace() {
      this.searchTarget.hidden = this.placeTarget.value === "top";
      this.inputTarget.value = this.valueTarget.value = "";
      this.show([]);
      this.statusTarget.hidden = true;
      this.ready();
    }

    ready() {
      this.sendTarget.disabled = !this.valueTarget.value && this.placeTarget.value !== "top";
    }

    type() {
      super.type();
      this.valueTarget.value = "";
      this.ready();
    }

    // Enter again, once a row is chosen, moves it there.
    key(event) {
      if (event.key === "Enter" && this.valueTarget.value) return;
      super.key(event);
    }

    choose(option) {
      super.choose(option);
      this.ready();
    }

    address(page) {
      const url = listAddress();
      const params = {
        _tree: "targets",
        _tree_row: quote(this.moving),
        _tree_term: this.term,
        _tree_page: page,
      };
      for (const [name, value] of Object.entries(params)) url.searchParams.set(name, value);
      return url;
    }

    send(event) {
      event.preventDefault();
      if (this.sendTarget.disabled) return;
      const isTop = this.placeTarget.value === "top";
      const detail = {
        key: this.moving,
        place: isTop ? "inside" : this.placeTarget.value,
        target: isTop ? "" : this.valueTarget.value,
      };
      this.close();
      // Not "chosen", which every search box says when something is picked.
      this.dispatch("asked", { target: window, detail });
    }

    close() {
      this.stop();
      this.element.close();
    }

    outside(event) {
      if (event.target === this.element) this.close();
    }
  }

  application.register("br-tree", TreeController);
  application.register("br-move", MoveController);
})();
