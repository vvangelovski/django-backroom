// Asks for a frame again every few seconds, as long as someone can see it.
Backroom.application.register(
  "again",
  class extends Stimulus.Controller {
    static values = { seconds: { type: Number, default: 10 }, url: String };

    connect() {
      this.timer = setInterval(() => {
        if (document.hidden) return;
        // One that came with the page has no address yet.
        if (this.element.src) this.element.reload();
        else this.element.src = this.urlValue;
      }, this.secondsValue * 1000);
    }

    disconnect() {
      clearInterval(this.timer);
    }
  },
);

// Puts each row of the table below on a map. The table has it all, so it works without the map.
Backroom.application.register(
  "places",
  class extends Stimulus.Controller {
    static targets = ["map", "row"];
    static values = { tiles: String, credit: String };

    connect() {
      this.markers = new Map();
      this.map = window.L.map(this.mapTarget);
      window.L.tileLayer(this.tilesValue, { attribution: this.creditValue, maxZoom: 18 }).addTo(
        this.map,
      );
      this.map.setView([0, 0], 2);
      this.rowTargets.forEach((row) => this.place(row));
      this.fit();
    }

    disconnect() {
      this.map.remove();
      this.map = null;
    }

    // Also called for the rows that a new answer brings.
    rowTargetConnected(row) {
      if (this.map) this.place(row);
    }

    place(row) {
      const { key, name, kind, state, label, lat, lng } = row.dataset;
      const position = [Number(lat), Number(lng)];
      let marker = this.markers.get(key);
      if (!marker) {
        marker = window.L.marker(position, { keyboard: false }).addTo(this.map);
        marker.on("click", () => row.querySelector("a")?.click());
        this.markers.set(key, marker);
      }
      marker.setLatLng(position);
      if (marker.state !== state) {
        marker.state = state;
        const size = kind === "site" ? 14 : 20;
        marker.setIcon(
          window.L.divIcon({
            className: `chain-marker chain-marker-${kind} chain-${state}`,
            iconSize: [size, size],
          }),
        );
      }
      // As text: a name could have HTML in it.
      const text = document.createElement("span");
      text.textContent = label ? `${name}: ${label}` : name;
      marker.unbindTooltip().bindTooltip(text);
    }

    fit() {
      const all = [...this.markers.values()].map((marker) => marker.getLatLng());
      if (all.length) this.map.fitBounds(all, { padding: [30, 30], maxZoom: 11 });
    }
  },
);
