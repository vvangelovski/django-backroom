// The editor for formatted text, over Trix. Loaded after forms.js.
(() => {
  const { Controller } = window.Stimulus;
  const { application, arrows, changed, remark } = window.Backroom;

  // Trix knows one level of heading, and would turn the others in a stored text into plain
  // lines once someone corrects a word. There are no buttons for these, but they stay.
  document.addEventListener("trix-before-initialize", () => {
    const { blockAttributes, textAttributes } = window.Trix.config;
    for (const level of [2, 3, 4, 5, 6]) {
      blockAttributes[`heading${level}`] ??= {
        ...blockAttributes.heading1,
        tagName: `h${level}`,
      };
    }
    for (const tagName of ["u", "sub", "sup"]) {
      textAttributes[tagName] ??= { tagName, inheritable: true };
    }
  });

  // What it can't show, and leaves out of a text that's changed.
  const LOST = "table, iframe, video, audio, object, embed, hr, dl";

  // An address as people type it, as one for a link. Empty if it can't be one.
  function linkFrom(text) {
    if (/^(mailto|tel):/i.test(text)) return text;
    if (/\s/.test(text)) return "";
    if (/^([a-z][a-z\d+.-]*:|[/#?])/i.test(text)) return text;
    if (/^[^@/]+@[^@/]+$/.test(text)) return `mailto:${text}`;
    return /^[^/]+[.:][^/]/.test(text) ? `https://${text}` : "";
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
      this.warn();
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
      this.completeLinks(toolbar.querySelector("input[name=href]"));
    }

    // "example.com" is refused without a word, so complete it first, and say what's wrong
    // with what can't be a link. As an address, "/parks/4/" would be refused too.
    completeLinks(address) {
      address.type = "text";
      address.inputMode = "url";
      const { badLink } = document.getElementById("br-notice")?.dataset ?? {};
      const complete = () => {
        const text = address.value.trim();
        const link = linkFrom(text);
        if (link) address.value = link;
        address.setCustomValidity(text && !link ? badLink || text : "");
      };
      address.addEventListener("change", complete);
      address.addEventListener("input", () => address.setCustomValidity(""));
      address.addEventListener("keydown", (event) => event.key === "Enter" && complete(), true);
      let isTelling = false;
      // Trix asks whether it's valid, and only colours it.
      address.addEventListener("invalid", () => {
        if (isTelling) return;
        setTimeout(() => {
          isTelling = true;
          address.reportValidity();
          isTelling = false;
        });
      });
    }

    warn() {
      const page = new DOMParser().parseFromString(this.original, "text/html");
      if (page.querySelector(LOST)) remark(this.element, "losesParts");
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

    // The editor has no tables, and would run their cells together. A picture from Word is
    // a file on their computer, which nobody else would see.
    pasted(event) {
      const { paste } = event;
      if (!/<(table|img)\b/i.test(paste?.html ?? "")) return;
      const page = new DOMParser().parseFromString(paste.html, "text/html");
      for (const picture of page.querySelectorAll("img")) {
        if (/^(https?|data):/i.test(picture.getAttribute("src") ?? "")) continue;
        picture.remove();
        remark(event.target, "noFiles");
      }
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

  application.register("br-rich-text", RichTextController);
})();
