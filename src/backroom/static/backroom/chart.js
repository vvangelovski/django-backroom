// Draws a chart from the table beneath it, which stays available to everyone.
(() => {
  const { Controller } = window.Stimulus;
  const NAMESPACE = "http://www.w3.org/2000/svg";
  const HEIGHT = 240;

  function svg(name, attributes = {}, parent = null) {
    const element = document.createElementNS(NAMESPACE, name);
    for (const [key, value] of Object.entries(attributes)) {
      element.setAttribute(key, value);
    }
    parent?.append(element);
    return element;
  }

  // Round numbers for the axis: 0, 20, 40, 60.
  function scaleOf(values, count = 4) {
    const low = Math.min(0, ...values);
    // All zeros still need an axis with some height.
    const high = Math.max(0, ...values) || (low ? 0 : 1);
    const rough = (high - low || 1) / count;
    const power = 10 ** Math.floor(Math.log10(rough));
    let step = [1, 2, 2.5, 5, 10].map((n) => n * power).find((n) => n >= rough);
    if (values.every(Number.isInteger)) step = Math.max(1, Math.ceil(step));
    const ticks = [];
    for (let tick = Math.floor(low / step); tick * step < high + step; tick++) {
      ticks.push(tick * step);
    }
    return ticks;
  }

  class ChartController extends Controller {
    static targets = ["plot", "table"];
    static values = { kind: String, title: String };

    connect() {
      const [head, ...rows] = [...this.tableTarget.rows];
      this.names = [...head.cells].slice(1).map((cell) => cell.textContent);
      this.labels = rows.map((row) => row.cells[0].textContent);
      this.numbers = this.names.map((_, index) =>
        rows.map((row) => {
          const { value } = row.cells[index + 1].dataset;
          return value === "" ? null : Number(value);
        }),
      );
      this.shown = this.names.map((_, index) =>
        rows.map((row) => row.cells[index + 1].textContent),
      );
      this.compact = new Intl.NumberFormat(document.documentElement.lang, {
        notation: "compact",
      });
      this.full = new Intl.NumberFormat(document.documentElement.lang);
      this.sizes = new ResizeObserver(() => this.draw());
      this.sizes.observe(this.plotTarget);
    }

    disconnect() {
      this.sizes.disconnect();
      this.plotTarget.replaceChildren();
    }

    get isBar() {
      return this.kindValue === "bar";
    }

    axisText(value) {
      return (Math.abs(value) < 10000 ? this.full : this.compact).format(value);
    }

    colour(index) {
      return this.names.length > 1 ? `var(--br-series-${index + 1})` : "var(--br-accent)";
    }

    draw() {
      const width = this.plotTarget.clientWidth;
      if (!width || width === this.width) return;
      this.width = width;
      const band = this.isBar ? this.names.length * 16 + 14 : 0;
      this.height = this.isBar ? this.labels.length * band + 28 : HEIGHT;
      this.plotTarget.replaceChildren();
      if (this.names.length > 1) this.drawLegend();
      this.root = svg("svg", {
        width,
        height: this.height,
        // On paper it's shrunk to fit.
        viewBox: `0 0 ${width} ${this.height}`,
        tabindex: 0,
        role: "img",
        "aria-label": this.titleValue,
      });
      this.plotTarget.append(this.root);
      const values = this.numbers.flat().filter((value) => value !== null);
      this.ticks = scaleOf(values.length ? values : [1]);
      if (this.isBar) this.drawBars(band);
      else this.drawColumnsOrLines();
      this.tooltip = document.createElement("div");
      this.tooltip.className = "br-tooltip";
      this.tooltip.hidden = true;
      this.tooltip.setAttribute("role", "status");
      this.plotTarget.append(this.tooltip);
      this.root.addEventListener("pointermove", (event) => this.hover(event));
      this.root.addEventListener("pointerleave", () => this.leave());
      this.root.addEventListener("blur", () => this.leave());
      this.root.addEventListener("keydown", (event) => this.key(event));
    }

    drawLegend() {
      const legend = document.createElement("ul");
      legend.className = "br-legend";
      this.names.forEach((name, index) => legend.append(this.keyed(name, index, "li")));
      this.plotTarget.append(legend);
    }

    keyed(text, index, tag) {
      const element = document.createElement(tag);
      const key = document.createElement("span");
      key.className = this.kindValue === "line" ? "br-key br-key-line" : "br-key";
      key.style.background = this.colour(index);
      element.append(key, text);
      return element;
    }

    text(value, attributes, parent = this.root) {
      const element = svg("text", attributes, parent);
      element.textContent = value;
      return element;
    }

    // Shortens a label until it fits, and keeps the whole of it as a title.
    fit(element, room) {
      const whole = element.textContent;
      let text = whole;
      while (text.length > 1 && element.getComputedTextLength() > room) {
        text = text.slice(0, -1);
        element.textContent = `${text.trimEnd()}…`;
      }
      if (text !== whole) svg("title", {}, element).textContent = whole;
    }

    drawColumnsOrLines() {
      const axis = svg("g", { class: "br-axis" }, this.root);
      const labels = this.ticks.map((tick) =>
        this.text(this.axisText(tick), { "text-anchor": "end" }, axis),
      );
      const left = Math.max(...labels.map((l) => l.getComputedTextLength())) + 10;
      const [top, bottom, right] = [10, this.height - 26, this.width - 12];
      const [low, high] = [this.ticks[0], this.ticks.at(-1)];
      const y = (value) => bottom - ((value - low) / (high - low)) * (bottom - top);
      this.ticks.forEach((tick, index) => {
        labels[index].setAttribute("x", left - 8);
        labels[index].setAttribute("y", y(tick) + 4);
        const grid = { x1: left, x2: right, y1: y(tick), y2: y(tick) };
        svg("line", { ...grid, class: tick === 0 ? "br-baseline" : "br-grid" }, axis);
      });
      const slot = (right - left) / this.labels.length;
      const x = (index) => left + slot * (index + 0.5);
      this.place = (event) => {
        const inside = event.clientX - this.root.getBoundingClientRect().left - left;
        return Math.floor(inside / slot);
      };
      this.anchor = (index) => [x(index), top];

      this.marks = this.labels.map(() => []);
      if (this.kindValue === "column") {
        const thick = Math.min(24, (slot * 0.7) / this.names.length - 2);
        const group = (thick + 2) * this.names.length - 2;
        this.eachValue((value, series, index) => {
          const start = x(index) - group / 2 + series * (thick + 2);
          this.marks[index].push(this.bar(start, y(0), thick, y(value) - y(0), series, false));
        });
      } else {
        this.crosshair = svg(
          "line",
          { y1: top, y2: bottom, class: "br-crosshair", visibility: "hidden" },
          this.root,
        );
        this.numbers.forEach((values, series) => this.line(values, series, x, y));
        this.eachValue((value, series, index) => {
          const dot = { cx: x(index), cy: y(value), r: 4.5, class: "br-dot" };
          const mark = svg("circle", { ...dot, fill: this.colour(series) }, this.root);
          // A value with none beside it has no line to show where it is.
          const values = this.numbers[series];
          const isAlone = values[index - 1] == null && values[index + 1] == null;
          if (isAlone) mark.dataset.alone = "";
          else mark.setAttribute("visibility", "hidden");
          this.marks[index].push(mark);
        });
      }

      // As many labels along the bottom as fit without touching.
      const bottomLabels = this.labels.map((label, index) =>
        this.text(label, { x: x(index), y: this.height - 6, "text-anchor": "middle" }, axis),
      );
      const widest = Math.max(...bottomLabels.map((l) => l.getComputedTextLength())) + 12;
      const room = Math.max(slot, Math.min(widest, 120));
      const every = Math.ceil(room / slot);
      bottomLabels.forEach((label, index) => {
        if (index % every) label.remove();
        else this.fit(label, room * (every > 1 ? 1 : 0.95));
        const half = label.isConnected ? label.getComputedTextLength() / 2 : 0;
        if (x(index) - half < 0) label.setAttribute("x", half);
        if (x(index) + half > this.width) label.setAttribute("x", this.width - half);
      });
    }

    eachValue(callback) {
      this.numbers.forEach((values, series) =>
        values.forEach((value, index) => {
          if (value !== null) callback(value, series, index);
        }),
      );
    }

    line(values, series, x, y) {
      // A missing value leaves a gap rather than a false zero.
      let path = "";
      values.forEach((value, index) => {
        if (value === null) return;
        const command = index && values[index - 1] !== null ? "L" : "M";
        path += `${command}${x(index)} ${y(value)}`;
      });
      svg("path", { d: path, class: "br-line", stroke: this.colour(series) }, this.root);
    }

    // Rounded at the end that carries the value, square at the baseline.
    bar(x, y, thick, length, series, isHorizontal) {
      const sign = Math.sign(length);
      const r = Math.min(4, Math.abs(length), thick / 2) * sign;
      const t = thick / 2 > 4 ? Math.abs(r) : thick / 2;
      const path = isHorizontal
        ? `M${x} ${y}h${length - r}q${r} 0 ${r} ${t}v${thick - 2 * t}q0 ${t} ${-r} ${t}h${r - length}z`
        : `M${x} ${y}v${length - r}q0 ${r} ${t} ${r}h${thick - 2 * t}q${t} 0 ${t} ${-r}v${r - length}z`;
      return svg("path", { d: path, class: "br-bar", fill: this.colour(series) }, this.root);
    }

    drawBars(band) {
      const axis = svg("g", { class: "br-axis" }, this.root);
      const most = this.width * 0.4;
      const names = this.labels.map((label, index) => {
        const y = index * band + band / 2 + 4;
        const text = this.text(label, { x: 0, y, class: "br-name" }, axis);
        this.fit(text, most);
        return text;
      });
      const left = Math.max(...names.map((n) => n.getComputedTextLength())) + 12;
      const right = this.width - 56;
      const values = this.numbers.flat().map((value) => value ?? 0);
      const [low, high] = [Math.min(0, ...values), Math.max(0, ...values) || 1];
      const x = (value) => left + ((value - low) / (high - low)) * (right - left);
      const line = { x1: x(0), x2: x(0), y1: 0, y2: this.height - 28 };
      svg("line", { ...line, class: "br-baseline" }, axis);
      this.place = (event) => {
        const inside = event.clientY - this.root.getBoundingClientRect().top;
        return Math.floor(inside / band);
      };
      this.anchor = (index) => [x(0), index * band + band];
      this.marks = this.labels.map(() => []);
      this.eachValue((value, series, index) => {
        const y = index * band + 7 + series * 16;
        this.marks[index].push(this.bar(x(0), y, 14, x(value) - x(0), series, true));
        const label = { x: Math.max(x(value), x(0)) + 6, y: y + 11 };
        this.text(this.shown[series][index], { ...label, class: "br-name" }, axis);
      });
    }

    hover(event) {
      this.point(this.place(event));
    }

    key(event) {
      const back = this.isBar ? "ArrowUp" : "ArrowLeft";
      const on = this.isBar ? "ArrowDown" : "ArrowRight";
      if (event.key !== back && event.key !== on) return;
      event.preventDefault();
      const last = this.labels.length - 1;
      const step = event.key === on ? 1 : -1;
      const next = this.index === undefined ? (step > 0 ? 0 : last) : this.index + step;
      this.point(Math.min(last, Math.max(0, next)));
    }

    point(index) {
      if (index === this.index) return;
      this.leave();
      if (!(index >= 0 && index < this.labels.length)) return;
      this.index = index;
      this.root.classList.add("br-pointing");
      for (const mark of this.marks[index]) {
        mark.classList.add("br-pointed");
        mark.setAttribute("visibility", "visible");
      }
      const [x, y] = this.anchor(index);
      if (this.crosshair) {
        this.crosshair.setAttribute("x1", x);
        this.crosshair.setAttribute("x2", x);
        this.crosshair.setAttribute("visibility", "visible");
      }
      const title = document.createElement("div");
      title.textContent = this.labels[index];
      const lines = this.names.map((name, series) => {
        const line = this.keyed("", series, "div");
        const strong = document.createElement("strong");
        strong.textContent = this.shown[series][index] || "–";
        line.append(strong, ` ${name}`);
        return line;
      });
      this.tooltip.replaceChildren(title, ...lines);
      this.tooltip.hidden = false;
      const { offsetWidth: wide } = this.tooltip;
      const beside = x + wide + 12 > this.width ? x - wide - 12 : x + 12;
      this.tooltip.style.left = `${Math.max(0, beside)}px`;
      this.tooltip.style.top = `${this.root.offsetTop + y}px`;
    }

    leave() {
      if (this.index === undefined) return;
      this.root.classList.remove("br-pointing");
      for (const mark of this.marks[this.index]) {
        mark.classList.remove("br-pointed");
        if (this.crosshair && !("alone" in mark.dataset)) {
          mark.setAttribute("visibility", "hidden");
        }
      }
      this.crosshair?.setAttribute("visibility", "hidden");
      this.tooltip.hidden = true;
      this.index = undefined;
    }
  }

  window.Backroom.application.register("br-chart", ChartController);
})();
