// A map to draw on. The shape is kept as GeoJSON in the text box beneath it.
(() => {
  const { Controller } = window.Stimulus;
  const KINDS = ["Point", "LineString", "Polygon"];
  // Corners a line or area needs at least.
  const LEAST = { Point: 1, LineString: 2, Polygon: 3 };
  // Beyond this many corners on the screen the page would crawl. Zoom in for those.
  const MOST_HANDLES = 1000;
  // How far back someone can go.
  const MOST_STEPS = 100;
  let library;

  // Leaflet is only fetched by pages that have a map.
  function load(script, styles) {
    if (!document.querySelector(`link[href="${styles}"]`)) {
      const link = document.createElement("link");
      link.rel = "stylesheet";
      link.href = styles;
      // Before ours, which adjust it.
      document.head.prepend(link);
    }
    library ||= new Promise((resolve, reject) => {
      const element = document.createElement("script");
      element.src = script;
      element.addEventListener("load", () => resolve(window.L));
      element.addEventListener("error", reject);
      document.head.append(element);
    });
    return library;
  }

  // Shapes are kept as { kind, rings }, with corners as [longitude, latitude].
  // An area's rings aren't closed here.
  function shapesFrom(geometry) {
    if (!geometry) return [];
    const { type, coordinates, geometries } = geometry;
    if (type === "GeometryCollection") return geometries.flatMap(shapesFrom);
    if (type.startsWith("Multi")) {
      return coordinates.flatMap((part) => shapesFrom({ type: type.slice(5), coordinates: part }));
    }
    if (!KINDS.includes(type) || !coordinates.length) return [];
    if (type === "Point") return [{ kind: type, rings: [[coordinates]] }];
    if (type === "LineString") return [{ kind: type, rings: [coordinates] }];
    return [{ kind: type, rings: coordinates.map((ring) => ring.slice(0, -1)) }];
  }

  // What people are sent is often a whole file, and this is the shape in it.
  function unwrap(found) {
    if (found?.type === "Feature") return unwrap(found.geometry);
    if (found?.type !== "FeatureCollection") return found;
    return { type: "GeometryCollection", geometries: found.features.map(unwrap) };
  }

  // Without heights, and nothing that isn't a shape.
  function flatten(shapes) {
    for (const shape of shapes) {
      shape.rings = shape.rings.map((ring) => ring.map((corner) => corner.slice(0, 2)));
      const corners = shape.rings.flat();
      if (!corners.every((corner) => corner.length === 2 && corner.every(Number.isFinite))) {
        throw new TypeError("Not a position");
      }
    }
    return shapes;
  }

  function geometryFrom({ kind, rings }) {
    let coordinates = rings.map((ring) => [...ring, ring[0]]);
    if (kind === "Point") coordinates = rings[0][0];
    if (kind === "LineString") coordinates = rings[0];
    return { type: kind, coordinates };
  }

  // "53.54, 9.98" is a latitude and a longitude, as people copy them from a map.
  function positionFrom(text) {
    text = text.trim();
    // Longer is a shape, and looking through it would take a while.
    if (text.length > 100) return null;
    const pair = /^(-?\d+(?:\.\d+)?)\s*[,;\s]\s*(-?\d+(?:\.\d+)?)$/.exec(text);
    if (!pair) return null;
    const [lat, lng] = pair.slice(1).map(Number);
    return Math.abs(lat) <= 90 && Math.abs(lng) <= 180
      ? { type: "Point", coordinates: [lng, lat] }
      : null;
  }

  // "POINT (9.98 53.54)" and so on, in the coordinates of the map.
  const NAMES = Object.fromEntries(
    ["Point", "LineString", "Polygon", "MultiPoint", "MultiLineString", "MultiPolygon"].map(
      (name) => [name.toUpperCase(), name],
    ),
  );

  function geometryFromWKT(text) {
    const [, word, body] = /^(?:SRID=4326;)?\s*([a-z]+)\s*(\(.*\))$/is.exec(text.trim()) ?? [];
    const type = NAMES[word?.toUpperCase()];
    if (!type) return null;
    const list = body
      .replace(/([-+\d.e]+)\s+([-+\d.e]+)/gi, "[$1,$2]")
      .replaceAll("(", "[")
      .replaceAll(")", "]");
    let coordinates;
    try {
      coordinates = JSON.parse(list);
    } catch {
      return null; // Three dimensions, or a mistake.
    }
    if (type === "Point") [coordinates] = coordinates;
    // Each point may have brackets of its own, or not.
    if (type === "MultiPoint")
      coordinates = coordinates.map((p) => (Array.isArray(p[0]) ? p[0] : p));
    return { type, coordinates };
  }

  // For people: latitude first, and to about a metre.
  function positionOf([lng, lat]) {
    return `${Number(lat.toFixed(5))}, ${Number(lng.toFixed(5))}`;
  }

  function combine(shapes, type) {
    const parts = shapes.map(geometryFrom);
    if (type === "GEOMETRYCOLLECTION") {
      return { type: "GeometryCollection", geometries: parts };
    }
    const kinds = new Set(parts.map((part) => part.type));
    if (!type.startsWith("MULTI") && parts.length === 1) return parts[0];
    if (kinds.size > 1) return { type: "GeometryCollection", geometries: parts };
    return {
      type: `Multi${parts[0].type}`,
      coordinates: parts.map((part) => part.coordinates),
    };
  }

  class MapController extends Controller {
    static targets = [
      "map",
      "tools",
      "add",
      "finish",
      "cancel",
      "continue",
      "undo",
      "remove",
      "status",
      "unreadable",
      "problem",
      "unfinished",
      "latitude",
      "longitude",
      "text",
      "source",
    ];
    static values = {
      type: String,
      options: Object,
      script: String,
      styles: String,
      locked: Boolean,
    };

    async connect() {
      this.isConnected = true;
      try {
        this.L = await load(this.scriptValue, this.stylesValue);
      } catch {
        return; // The text box still works.
      }
      if (!this.isConnected) return;
      this.build();
      if (!this.lockedValue) {
        this.form = this.element.closest("form");
        this.guard = (event) => this.refuse(event);
        this.form?.addEventListener("submit", this.guard, true);
      }
    }

    disconnect() {
      this.isConnected = false;
      this.form?.removeEventListener("submit", this.guard, true);
      this.sizes?.disconnect();
      this.map?.remove();
      this.map = null;
      this.mapTarget.replaceChildren();
    }

    build() {
      const { L } = this;
      const { tiles, attribution, center, zoom, maxZoom } = this.optionsValue;
      const box = document.createElement("div");
      this.mapTarget.replaceChildren(box);
      this.mapTarget.hidden = false;
      this.textTarget.open = false;
      if (this.hasToolsTarget) this.toolsTarget.hidden = false;
      this.map = L.map(box, {
        scrollWheelZoom: false,
        doubleClickZoom: false,
        worldCopyJump: true,
        maxZoom,
      }).setView(center, zoom);
      box.setAttribute("role", "application");
      box.setAttribute("aria-label", this.label);
      // Tile servers such as OpenStreetMap's turn away requests that don't say
      // which site they're for. This sends its name, and never the page.
      L.tileLayer(tiles, {
        attribution,
        maxZoom,
        referrerPolicy: "strict-origin-when-cross-origin",
      }).addTo(this.map);
      this.layer = L.featureGroup().addTo(this.map);
      this.handles = L.layerGroup().addTo(this.map);
      // Scrolling the page past a map shouldn't zoom it.
      this.map.on("focus", () => this.map.scrollWheelZoom.enable());
      this.map.on("blur", () => this.map.scrollWheelZoom.disable());
      this.map.on("moveend", () => this.isDetailed && this.render());
      this.map.on("click", (event) => this.click(event.latlng));
      box.addEventListener("keydown", (event) => this.key(event));
      this.past = [];
      this.read();
      // It has no size while it's in a closed tab or section.
      this.sizes = new ResizeObserver(() => this.resize());
      this.sizes.observe(box);
    }

    get label() {
      const group = this.element.closest('[role="group"]');
      const name = group?.getAttribute("aria-labelledby");
      return (
        document.getElementById(name || "")?.textContent ||
        group?.getAttribute("aria-label") ||
        this.sourceTarget.getAttribute("aria-label")
      );
    }

    resize() {
      if (!this.mapTarget.offsetWidth) return;
      this.map.invalidateSize({ pan: false });
      if (this.isFitted) return;
      this.isFitted = true;
      this.fit();
    }

    fit() {
      const bounds = this.layer.getBounds();
      if (bounds.isValid()) {
        const isPoint = bounds.getNorthEast().equals(bounds.getSouthWest());
        const maxZoom = isPoint ? 15 : 19;
        this.map.fitBounds(bounds, { maxZoom, padding: [24, 24], animate: false });
      }
    }

    // What the field accepts

    get isSingle() {
      return KINDS.some((kind) => kind.toUpperCase() === this.typeValue);
    }

    accepts(kind) {
      const name = this.typeValue.replace("MULTI", "");
      return name.startsWith("GEOMETRY") || name === kind.toUpperCase();
    }

    // The text box

    read(event) {
      if (event && this.isWriting) return;
      if (event) this.note();
      let shapes = [];
      const text = this.sourceTarget.value.trim();
      let typed = positionFrom(text) ?? geometryFromWKT(text);
      try {
        const found = typed ?? (text ? JSON.parse(text) : null);
        if (event) typed = unwrap(found);
        shapes = flatten(shapesFrom(event ? typed : found));
      } catch {
        // Other notations are left for the server to understand.
      }
      const isUnread = text !== "" && !shapes.length;
      if (isUnread) this.textTarget.open = true;
      if (this.hasUnreadableTarget) this.unreadableTarget.hidden = !isUnread;
      this.shapes = shapes;
      if (typed && shapes.length && shapes.every(({ kind }) => this.accepts(kind))) this.write();
      this.drawing = null;
      this.selected = this.isSingle ? shapes[0] : null;
      this.render();
      if (event) this.fit();
    }

    write() {
      const { shapes } = this;
      this.sourceTarget.value = shapes.length
        ? JSON.stringify(combine(shapes, this.typeValue))
        : "";
      this.isWriting = true;
      this.sourceTarget.dispatchEvent(new Event("change", { bubbles: true }));
      this.isWriting = false;
    }

    // Taking back

    // Called before anything changes.
    note() {
      const { shapes, drawing, selected } = this;
      const state = { shapes, drawing, chosen: shapes.indexOf(selected) };
      this.past.push(JSON.stringify(state));
      if (this.past.length > MOST_STEPS) this.past.shift();
    }

    undo() {
      if (!this.past.length) return;
      const { shapes, drawing, chosen } = JSON.parse(this.past.pop());
      const isSame = JSON.stringify(shapes) === JSON.stringify(this.shapes);
      Object.assign(this, { shapes, drawing, selected: shapes[chosen] ?? null });
      if (!isSame) this.write();
      this.render();
      // The button may be gone now.
      this.map.getContainer().focus();
    }

    // Changing the shapes

    click(latlng) {
      if (this.lockedValue) return;
      const { lng, lat } = latlng.wrap();
      const corner = [Number(lng.toFixed(7)), Number(lat.toFixed(7))];
      if (this.typeValue === "POINT") {
        // Too easy to do without noticing, for example when only looking around.
        if (this.shapes.length) return;
        this.note();
        this.put([{ kind: "Point", rings: [[corner]] }]);
      } else if (this.drawing) {
        this.note();
        this.drawing.rings[0].push(corner);
        if (this.drawing.kind === "Point") this.complete();
        else this.render();
      } else if (!this.isSingle) {
        this.selected = null;
        this.render();
      }
    }

    // Replace everything with these.
    put(shapes) {
      this.shapes = shapes;
      this.selected = shapes[0];
      this.save();
    }

    save() {
      this.write();
      this.render();
    }

    draw({ currentTarget }) {
      this.drawing = { kind: currentTarget.dataset.kind, rings: [[]] };
      this.selected = null;
      this.render();
      this.map.getContainer().focus();
    }

    // From the end of a line that's there already. "from" is which one.
    continue() {
      const { kind, rings } = this.selected;
      const from = this.shapes.indexOf(this.selected);
      this.drawing = { kind, rings: [[...rings[0]]], from };
      this.selected = null;
      this.render();
      this.map.getContainer().focus();
    }

    finish() {
      const { drawing } = this;
      if (!drawing || drawing.rings[0].length < LEAST[drawing.kind]) return;
      this.note();
      this.complete();
    }

    complete() {
      const { kind, rings, from } = this.drawing;
      const shape = { kind, rings };
      this.drawing = null;
      this.shapes.splice(from ?? this.shapes.length, 1, shape);
      this.selected = shape;
      this.save();
      this.map.getContainer().focus();
    }

    cancel() {
      if (this.drawing.rings[0].length) this.note();
      this.selected = this.shapes[this.drawing.from] ?? null;
      this.drawing = null;
      this.render();
      this.map.getContainer().focus();
    }

    remove() {
      this.note();
      this.shapes = this.shapes.filter((shape) => shape !== this.selected);
      this.selected = null;
      this.save();
      this.map.getContainer().focus();
    }

    key(event) {
      if (this.lockedValue) return;
      if (event.key.toLowerCase() === "z" && (event.ctrlKey || event.metaKey)) {
        event.preventDefault();
        this.undo();
        return;
      }
      if (event.target !== this.map.getContainer()) return;
      const isPoint = this.typeValue === "POINT";
      if (event.key === "Enter" && (isPoint || this.drawing)) {
        event.preventDefault();
        this.click(this.map.getCenter());
      } else if (event.key === "Backspace" && this.drawing?.rings[0].length) {
        event.preventDefault();
        this.note();
        this.drawing.rings[0].pop();
        this.render();
      } else if (event.key === "Escape" && this.drawing) {
        event.preventDefault();
        event.stopPropagation();
        this.cancel();
      }
    }

    // A point's own boxes

    place() {
      const pasted = positionFrom(this.latitudeTarget.value);
      // "53,54" is one number with a decimal comma.
      if (pasted && !/^\s*-?\d+,\d+\s*$/.test(this.latitudeTarget.value)) {
        [this.longitudeTarget.value, this.latitudeTarget.value] = pasted.coordinates;
      }
      const texts = [this.longitudeTarget.value.trim(), this.latitudeTarget.value.trim()];
      this.complain(false);
      if (texts.every((text) => !text)) {
        this.note();
        return this.put([]);
      }
      if (!texts.every(Boolean)) return undefined;
      const [lng, lat] = texts.map((text) => Number(text.replace(",", ".")));
      if (!(Math.abs(lng) <= 180 && Math.abs(lat) <= 90)) return this.complain(true);
      this.note();
      this.put([{ kind: "Point", rings: [[[lng, lat]]] }]);
      return this.fit();
    }

    complain(isWrong) {
      this.problemTarget.hidden = !isWrong;
      for (const box of [this.latitudeTarget, this.longitudeTarget]) {
        // Without "true", it would count as false.
        if (isWrong) box.setAttribute("aria-invalid", "true");
        else box.removeAttribute("aria-invalid");
      }
    }

    // Half a position mustn't be dropped without a word.
    refuse(event) {
      if (this.drawing?.rings[0].length) {
        event.preventDefault();
        event.stopImmediatePropagation();
        this.unfinishedTarget.hidden = false;
        window.Backroom.reveal(this.element);
        (this.finishTarget.disabled ? this.cancelTarget : this.finishTarget).focus();
        return;
      }
      if (!this.hasLatitudeTarget) return;
      const boxes = [this.latitudeTarget, this.longitudeTarget];
      const filled = boxes.filter((box) => box.value.trim()).length;
      const isHalf = filled === 1 || (filled && !this.shapes.length);
      if (!isHalf && this.problemTarget.hidden) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      this.complain(true);
      window.Backroom.reveal(this.element);
      (boxes.find((box) => !box.value.trim()) || boxes[0]).focus();
    }

    // Showing it

    render() {
      if (!this.map) return;
      this.layer.clearLayers();
      this.handles.clearLayers();
      this.shapes.forEach((shape, index) => {
        // Its corners are in the drawing.
        if (index !== this.drawing?.from) this.layer.addLayer(this.layerFor(shape));
      });
      this.isDetailed = false;
      if (this.drawing) this.sketch();
      else if (this.selected && !this.lockedValue) this.edit(this.selected);
      this.mapTarget.classList.toggle(
        "br-map-drawing",
        !this.lockedValue &&
          Boolean(this.drawing || (this.typeValue === "POINT" && !this.shapes.length)),
      );
      if (this.hasToolsTarget) this.showTools();
    }

    layerFor(shape) {
      const { L } = this;
      const points = shape.rings.map((ring) => ring.map(([lng, lat]) => [lat, lng]));
      const className =
        shape === this.selected && !this.isSingle ? "br-shape br-shape-chosen" : "br-shape";
      let layer;
      if (shape.kind === "Point") {
        const isOnly = this.typeValue === "POINT" && !this.lockedValue;
        layer = L.marker(points[0][0], {
          icon: L.divIcon({ className: "br-pin", iconSize: [22, 30], iconAnchor: [11, 30] }),
          draggable: isOnly || shape === this.selected,
          keyboard: !this.lockedValue,
          title: "",
          alt: this.label,
        });
        layer.on("add", () => {
          const where = positionOf(shape.rings[0][0]);
          layer.getElement().setAttribute("aria-label", `${this.label}, ${where}`);
          layer.getElement().dataset.corner = `point-${this.shapes.indexOf(shape)}`;
        });
        layer.on("dragend", () => {
          this.note();
          this.moved(shape, 0, 0, layer.getLatLng());
        });
        layer.on("keydown", ({ originalEvent }) => this.nudge(originalEvent, shape, 0, 0, layer));
      } else if (shape.kind === "LineString") {
        layer = L.polyline(points[0], { className, fill: false });
      } else {
        layer = L.polygon(points, { className });
      }
      if (!this.lockedValue && !this.isSingle) {
        layer.on("add", () => this.makeReachable(layer, shape));
      }
      layer.on("click", (event) => {
        if (this.lockedValue || this.drawing || this.isSingle) {
          // Let a click for a new corner through.
          if (this.drawing) this.click(event.latlng);
          L.DomEvent.stopPropagation(event);
          return;
        }
        L.DomEvent.stopPropagation(event);
        this.selected = shape;
        this.render();
      });
      return layer;
    }

    // Choose a shape with Tab and Enter, which then has corners to go to.
    makeReachable(layer, shape) {
      const element = layer.getElement();
      const number = this.shapes.indexOf(shape) + 1;
      element.setAttribute("tabindex", "0");
      element.setAttribute("role", "button");
      element.setAttribute("aria-pressed", shape === this.selected);
      element.setAttribute("aria-label", this.statusTarget.dataset.shape.replace("%s", number));
      element.dataset.shape = number;
      element.addEventListener("keydown", (event) => {
        if (!["Enter", " "].includes(event.key) || this.drawing) return;
        event.preventDefault();
        event.stopPropagation();
        this.selected = shape;
        this.render();
        this.map.getContainer().querySelector(`[data-shape="${number}"]`)?.focus();
      });
    }

    sketch() {
      const { L } = this;
      const { kind, rings } = this.drawing;
      const points = rings[0].map(([lng, lat]) => [lat, lng]);
      const make = kind === "Polygon" ? L.polygon : L.polyline;
      if (points.length)
        make(points, {
          className: "br-shape",
          fill: kind === "Polygon",
          interactive: false,
        }).addTo(this.handles);
      for (const point of points) this.handle(point, "br-corner", false);
    }

    handle(point, className, draggable) {
      const { L } = this;
      return L.marker(point, {
        icon: L.divIcon({ className, iconSize: null }),
        draggable,
        interactive: draggable,
        keyboard: draggable,
      }).addTo(this.handles);
    }

    // Handles for each corner, and between corners to add one.
    edit(shape) {
      if (shape.kind === "Point") return;
      const total = shape.rings.reduce((sum, ring) => sum + ring.length, 0);
      const view = this.map.getBounds().pad(0.1);
      const isSeen = ([lng, lat]) => view.contains([lat, lng]);
      if (total > MOST_HANDLES) {
        const seen = shape.rings.reduce((sum, ring) => sum + ring.filter(isSeen).length, 0);
        this.isDetailed = true;
        this.isCrowded = seen > MOST_HANDLES;
        if (this.isCrowded) return;
      }
      shape.rings.forEach((ring, r) => {
        const before = shape.rings.slice(0, r).reduce((sum, { length }) => sum + length, 0);
        ring.forEach(([lng, lat], c) => {
          if (this.isDetailed && !isSeen([lng, lat])) return;
          const corner = this.handle([lat, lng], "br-corner", true);
          corner.on("dragend", () => {
            this.note();
            this.moved(shape, r, c, corner.getLatLng());
          });
          corner.on("keydown", ({ originalEvent }) =>
            this.nudge(originalEvent, shape, r, c, corner),
          );
          corner.getElement().dataset.corner = before + c;
          const { corner: named, between: adds } = this.statusTarget.dataset;
          // With where it is, so that moving it with the keyboard is announced.
          const name = `${named.replace("%s", c + 1)}, ${positionOf([lng, lat])}`;
          corner.getElement().setAttribute("aria-label", name);
          const next = ring[c + 1] || (shape.kind === "Polygon" ? ring[0] : null);
          if (!next) return;
          const middle = [(lat + next[1]) / 2, (lng + next[0]) / 2];
          const between = this.handle(middle, "br-between", true);
          between.getElement().setAttribute("aria-label", adds.replace("%s", c + 1));
          const add = () => {
            this.note();
            ring.splice(c + 1, 0, []);
            this.moved(shape, r, c + 1, between.getLatLng());
          };
          between.on("dragend", add);
          between.on("keydown", ({ originalEvent }) => {
            if (originalEvent.key !== "Enter") return;
            originalEvent.preventDefault();
            add();
            this.focusCorner(before + c + 1);
          });
        });
      });
    }

    moved(shape, r, c, latlng) {
      const { lng, lat } = latlng;
      shape.rings[r][c] = [Number(lng.toFixed(7)), Number(lat.toFixed(7))];
      this.save();
    }

    nudge(event, shape, r, c, marker) {
      const step = event.shiftKey ? 20 : 4;
      const ways = {
        ArrowUp: [0, -step],
        ArrowDown: [0, step],
        ArrowLeft: [-step, 0],
        ArrowRight: [step, 0],
      };
      const ring = shape.rings[r];
      if (event.key === "Delete" || event.key === "Backspace") {
        event.preventDefault();
        if (shape.kind === "Point") {
          this.selected = shape;
          this.remove();
        } else if (ring.length > LEAST[shape.kind]) {
          this.note();
          ring.splice(c, 1);
          this.save();
          const before = shape.rings.slice(0, r).reduce((sum, { length }) => sum + length, 0);
          this.focusCorner(before + Math.min(c, ring.length - 1));
        }
      } else if (ways[event.key]) {
        event.preventDefault();
        event.stopPropagation();
        // Positions on the screen are whole, and there and back wouldn't be the same place.
        const at = this.map.project(marker.getLatLng()).add(ways[event.key]);
        const { corner } = marker.getElement().dataset;
        this.note();
        this.moved(shape, r, c, this.map.unproject(at));
        this.focusCorner(corner);
      }
    }

    // Drawing again replaces the handles.
    focusCorner(index) {
      this.map.getContainer().querySelector(`[data-corner="${index}"]`)?.focus();
    }

    showTools() {
      const { drawing, selected, shapes } = this;
      for (const button of this.addTargets) {
        const isFull = this.isSingle && shapes.length > 0;
        button.hidden = Boolean(drawing) || isFull || !this.accepts(button.dataset.kind);
      }
      if (this.hasFinishTarget) {
        this.finishTarget.hidden = !drawing || drawing.kind === "Point";
        this.finishTarget.disabled = !drawing || drawing.rings[0].length < LEAST[drawing.kind];
        this.cancelTarget.hidden = !drawing;
      }
      if (!drawing) this.unfinishedTarget.hidden = true;
      this.removeTarget.hidden = Boolean(drawing) || !selected;
      this.undoTarget.hidden = !this.past.length;
      if (this.hasContinueTarget) {
        this.continueTarget.hidden = Boolean(drawing) || selected?.kind !== "LineString";
      }
      const {
        point,
        placed,
        drawing: corners,
        selected: change,
        detailed,
        choose,
      } = this.statusTarget.dataset;
      let hint = "";
      if (drawing) hint = drawing.kind === "Point" ? point : corners;
      else if (this.typeValue === "POINT") hint = selected ? placed : point;
      else if (selected && selected.kind !== "Point") {
        hint = this.isDetailed && this.isCrowded ? detailed : change;
      } else if (selected) hint = placed;
      else if (shapes.length) hint = choose;
      if (this.statusTarget.textContent !== hint) this.statusTarget.textContent = hint;
      if (this.hasLatitudeTarget) {
        const [lng, lat] = shapes[0]?.rings[0][0] || ["", ""];
        const isBusy = document.activeElement?.matches("input") && !shapes.length;
        if (!isBusy) {
          this.latitudeTarget.value = lat;
          this.longitudeTarget.value = lng;
        }
      }
    }
  }

  window.Backroom.application.register("br-map", MapController);
})();
