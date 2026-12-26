// Asks the server what others did since this page was opened, and shows the answer. See
// live.py. The page never moves: a row changes where it is, and new ones are offered.
(() => {
  const { Controller } = window.Stimulus;

  const RETRY = 60;
  // After an error of the server, each wait is twice as long as the one before.
  const LONGEST = 5 * 60;

  let lastSign = Date.now();
  for (const name of ["pointermove", "pointerdown", "keydown", "scroll"]) {
    window.addEventListener(
      name,
      () => {
        const wasIdle = isIdle();
        lastSign = Date.now();
        if (wasIdle) window.dispatchEvent(new Event("backroom:awake"));
      },
      { passive: true, capture: true },
    );
  }

  // After this long without a key or the mouse, nobody seems to be here. The setting
  // LIVE_IDLE, in seconds. Without one, pages never stop.
  function isIdle() {
    const limit = document.querySelector('meta[name="backroom-idle"]')?.content;
    return Boolean(limit) && Date.now() - lastSign > limit * 1000;
  }

  class LiveController extends Controller {
    static values = {
      url: String,
      note: String,
      page: String,
      stream: String,
      // Seconds until the first question. Less than 0 for never.
      after: { type: Number, default: 10 },
    };

    connect() {
      this.failures = 0;
      this.rest = 2;
      this.isOver = false;
      this.last = 0;
      this.wake = () => this.woken();
      // This also comes right after a page has loaded, when there's nothing new yet.
      this.back = ({ persisted }) => persisted && this.woken();
      this.leave = () => this.left();
      this.typed = () => this.type();
      document.addEventListener("visibilitychange", this.wake);
      window.addEventListener("backroom:awake", this.wake);
      window.addEventListener("pageshow", this.back);
      window.addEventListener("pagehide", this.leave);
      if (this.isForm) {
        document.addEventListener("input", this.typed);
        document.addEventListener("change", this.typed);
      }
      // A list was drawn just now. For a form, who else has it open is news.
      this.isOver = this.afterValue < 0;
      this.plan(this.isForm ? 0.2 : this.afterValue);
      this.listen();
    }

    disconnect() {
      document.removeEventListener("visibilitychange", this.wake);
      window.removeEventListener("backroom:awake", this.wake);
      window.removeEventListener("pageshow", this.back);
      window.removeEventListener("pagehide", this.leave);
      document.removeEventListener("input", this.typed);
      document.removeEventListener("change", this.typed);
      this.left();
      this.isOver = true;
    }

    get isForm() {
      return this.hasPageValue;
    }

    get isEditing() {
      return document.querySelector("#main form[data-br-unsaved-dirty-value=true]") !== null;
    }

    // Figures on a big screen, which nobody touches.
    get isOnTheWall() {
      return (
        this.element.matches(".br-dashboard") &&
        window.matchMedia("(display-mode: fullscreen)").matches
      );
    }

    // Others should still see that someone typed here and went to another tab.
    get isWanted() {
      if (this.isOver || (isIdle() && !this.isOnTheWall)) return false;
      return !document.hidden || (this.isForm && this.isEditing);
    }

    woken() {
      if (document.hidden) {
        this.hangUp();
        if (this.isForm && !this.isEditing) this.left();
        return;
      }
      this.listen();
      this.soon();
    }

    type() {
      // The form notes it down in a listener of its own.
      setTimeout(() => {
        if (this.isEditing !== this.saidEditing) this.soon();
      });
    }

    plan(seconds) {
      clearTimeout(this.timer);
      this.timer = setTimeout(() => this.ask(), seconds * 1000);
    }

    // At once, but not more than once in two seconds, or less often if the server says so.
    // Not all pages at the same moment.
    soon() {
      const wait = Math.max(0, this.rest - (Date.now() - this.last) / 1000);
      this.plan(wait + Math.random() * 0.3);
    }

    question(more) {
      const said = { note: this.noteValue, hidden: document.hidden, stream: this.isListening };
      if (this.isForm) return { ...said, page: this.pageValue, editing: this.isEditing, ...more };
      if (this.element.matches(".br-jobs")) return { ...said, ...more };
      if (this.element.matches(".br-dashboard")) {
        said.marks = {};
        for (const { id, dataset } of this.element.children) {
          said.marks[id.replace("part-", "")] = dataset.mark;
        }
        return said;
      }
      said.rows = {};
      for (const { dataset } of document.querySelectorAll("tr[data-key]")) {
        // One that left the list may come back as it was.
        said.rows[dataset.key] = "gone" in dataset ? "" : dataset.mark;
      }
      said.open = {};
      for (const { id, dataset } of document.querySelectorAll(".br-details")) {
        said.open[id.replace("details-body-", "")] = dataset.mark;
      }
      return said;
    }

    send(question, options) {
      return fetch(this.urlValue, {
        method: "POST",
        redirect: "manual",
        headers: { "Content-Type": "application/json", "X-Backroom-Live": "1" },
        body: JSON.stringify(question),
        ...options,
      });
    }

    async ask() {
      if (!this.isWanted) {
        this.hangUp();
        return;
      }
      if (this.isAsking) {
        this.isAskedAgain = true;
        return;
      }
      this.isAsking = true;
      this.last = Date.now();
      this.saidEditing = this.isEditing;
      this.isPresent = true;
      let wait = 30;
      try {
        const response = await this.send(this.question(), {
          signal: AbortSignal.timeout(20000),
        });
        if (response.ok) {
          this.failures = 0;
          wait = Number(response.headers.get("X-Backroom-Wait") ?? wait);
          this.rest = Number(response.headers.get("X-Backroom-Rest")) || this.rest;
          const html = await response.text();
          if (this.isOver || !this.element.isConnected) return;
          if (html !== this.shown) window.Turbo.renderStreamMessage(html);
          this.shown = html;
          if (wait === 0) this.isOver = true;
        } else if (response.status >= 500) {
          // Perhaps it's being restarted.
          wait = Math.min(wait * 2 ** this.failures++, LONGEST);
        } else {
          // Logged out, or not allowed any more. Not worth a message: the next thing
          // they do here says what's wrong.
          this.isOver = true;
          this.hangUp();
          return;
        }
      } catch {
        // No connection. Forms say so when it matters.
      } finally {
        this.isAsking = false;
      }
      this.plan(wait);
      if (this.isAskedAgain || this.isEditing !== this.saidEditing) this.soon();
      this.isAskedAgain = false;
    }

    // What they typed would be gone with the page.
    look({ target }) {
      const link = target.closest("a");
      if (link) link.target = this.isEditing ? "_blank" : "";
    }

    // One of the things they started, once it's over.
    close({ currentTarget }) {
      this.send(this.question({ close: currentTarget.dataset.key }), {
        keepalive: true,
      }).catch(() => {});
      currentTarget.closest("li").remove();
      if (!this.element.children.length) this.element.remove();
    }

    // So that others don't wait for this to run out.
    left() {
      clearTimeout(this.timer);
      this.hangUp();
      if (!this.isForm || !this.isPresent) return;
      this.isPresent = false;
      this.send(this.question({ leaves: true }), { keepalive: true }).catch(() => {});
    }

    // Only while in view, because a browser may allow just six of these for all its
    // tabs together.
    listen() {
      if (!this.streamValue || this.source || this.isOver || document.hidden) return;
      clearTimeout(this.retry);
      this.source = new EventSource(this.streamValue);
      this.source.addEventListener("ready", () => {
        // Something may have happened while it was closed.
        if (!this.isListening) this.soon();
        this.isListening = true;
      });
      this.source.addEventListener("look", () => this.soon());
      this.source.addEventListener("error", () => {
        // While it's connecting again by itself, ask as if there was none.
        if (this.isListening) this.plan(5);
        this.isListening = false;
        if (this.source?.readyState !== EventSource.CLOSED) return;
        this.hangUp();
        this.retry = setTimeout(() => this.listen(), RETRY * 1000);
      });
    }

    hangUp() {
      clearTimeout(this.retry);
      this.source?.close();
      this.source = null;
      this.isListening = false;
    }
  }

  window.Turbo.StreamActions.gone = function () {
    for (const row of this.targetElements) row.dataset.gone = "";
  };

  // A part of the home page, or what an open row shows. One that someone is using stays as it is.
  window.Turbo.StreamActions.part = function () {
    for (const part of this.targetElements) {
      const isUsed = [...part.querySelectorAll("input, select, textarea")].some(
        (field) =>
          field === document.activeElement ||
          (field.type !== "hidden" &&
            "defaultValue" in field &&
            field.value !== field.defaultValue),
      );
      if (isUsed) continue;
      const wasOpen = [...part.querySelectorAll("details")].map(({ open }) => open);
      const focused = [...part.querySelectorAll("a, button, summary")].indexOf(
        document.activeElement,
      );
      part.replaceChildren(this.templateContent);
      part.querySelectorAll("details").forEach((details, index) => {
        details.open = wasOpen[index] ?? details.open;
      });
      if (focused >= 0) part.querySelectorAll("a, button, summary")[focused]?.focus();
      part.dataset.mark = this.dataset.mark;
      part.dataset.news = "";
    }
  };

  // A row keeps its tick and stays open, whatever else about it changed.
  document.addEventListener("turbo:before-morph-element", (event) => {
    if (event.target.matches?.(".br-check, .br-expand")) event.preventDefault();
  });

  // Ready for the next time it changes.
  document.addEventListener("animationend", ({ target, animationName }) => {
    if (animationName === "br-news") target.closest("[data-news]")?.removeAttribute("data-news");
  });

  window.Backroom.application.register("br-live", LiveController);
})();
