// Asks for a frame again when a field of the form changes.
Backroom.application.register(
  "follow",
  class extends Stimulus.Controller {
    static values = { field: String, url: String };

    connect() {
      // Not there for someone who may only look.
      this.field = this.element.closest("form").elements[this.fieldValue];
      this.load = () => {
        const query = new URLSearchParams({ [this.fieldValue]: this.field.value });
        this.element.src = `${this.urlValue}?${query}`;
      };
      this.field?.addEventListener("change", this.load);
    }

    disconnect() {
      this.field?.removeEventListener("change", this.load);
    }
  },
);

// Opens a dialog once the frame inside it has something to show.
Backroom.application.register(
  "peek",
  class extends Stimulus.Controller {
    show() {
      if (!this.element.open) this.element.showModal();
    }
  },
);

// Sends a form when someone stops typing for a moment.
Backroom.application.register(
  "autosend",
  class extends Stimulus.Controller {
    later() {
      clearTimeout(this.timer);
      this.timer = setTimeout(() => this.element.requestSubmit(), 300);
    }

    disconnect() {
      clearTimeout(this.timer);
    }
  },
);

// Dropping a card on a column does what its own form does.
Backroom.application.register(
  "board",
  class extends Stimulus.Controller {
    drag(event) {
      event.dataTransfer.setData("text/plain", event.currentTarget.id);
    }

    allow(event) {
      event.preventDefault();
    }

    drop(event) {
      event.preventDefault();
      const card = document.getElementById(event.dataTransfer.getData("text/plain"));
      const form = card?.querySelector("form");
      if (!form) return;
      form.elements.status.value = event.currentTarget.dataset.status;
      form.requestSubmit();
    }
  },
);

// Adds up the rows of an inline.
Backroom.application.register(
  "total",
  class extends Stimulus.Controller {
    update() {
      const fields = this.element.closest("form").elements;
      let total = 0;
      for (const { name, value } of fields) {
        const [, row] = /^(lines-\d+-)quantity$/.exec(name) ?? [];
        if (!row || fields[`${row}DELETE`]?.checked) continue;
        total += Number(value) * Number(fields[`${row}unit_price`].value);
      }
      this.element.textContent = total.toFixed(2);
    }
  },
);

// Says how many characters are left.
Backroom.application.register(
  "counter",
  class extends Stimulus.Controller {
    static targets = ["input", "left"];

    connect() {
      this.count();
    }

    count() {
      const { maxLength, value } = this.inputTarget;
      this.leftTarget.textContent = `${maxLength - value.length} left`;
    }
  },
);

// Puts a text on the clipboard. Browsers only allow it on HTTPS and on localhost.
Backroom.application.register(
  "copy",
  class extends Stimulus.Controller {
    static values = { text: String };

    async copy() {
      await navigator.clipboard.writeText(this.textValue);
      this.element.textContent = "Copied";
    }
  },
);
