/**
 * High-performance Leaflet map initializer for RS Flood Relief App.
 * Renders all 40k+ 500 m x 500 m CSV flood cells smoothly on a single HTML5 canvas overlay,
 * adds the required title and legend, and manages the victim pin.
 */
function initFloodMap(elementId, options) {
  const cfg = window.FLOOD_CONFIG || {
    likely: 0.2,
    red: 0.4,
    cell_size_m: 500,
  };

  const map = L.map(elementId, {
    center: [options.centerLat, options.centerLon],
    zoom: options.zoom || 11,
  });

  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 18,
    attribution: "&copy; OpenStreetMap contributors",
  }).addTo(map);

  // Map title control
  const titleControl = L.control({ position: "topleft" });
  titleControl.onAdd = function () {
    const div = L.DomUtil.create("div", "map-title-box");
    div.textContent = "2025 flood severity (not a live alert)";
    return div;
  };
  titleControl.addTo(map);

  // Legend control
  const legend = L.control({ position: "bottomright" });
  legend.onAdd = function () {
    const div = L.DomUtil.create("div", "map-legend");
    div.innerHTML =
      "<strong>Flooded Fraction</strong>" +
      '<div><span class="swatch swatch-red"></span> &ge; ' + cfg.red + " (Red)</div>" +
      '<div><span class="swatch swatch-orange"></span> ' + cfg.likely + " – &lt;" + cfg.red + " (Orange)</div>" +
      '<div><span class="swatch swatch-yellow"></span> &lt; ' + cfg.likely + " (Yellow)</div>" +
      '<div><span class="swatch swatch-pin"></span> Victim Pin</div>';
    return div;
  };
  legend.addTo(map);

  // Custom fast Canvas overlay for 500 m x 500 m cells
  const FloodCanvasLayer = L.Layer.extend({
    initialize: function (cells) {
      this._cells = cells || [];
    },
    onAdd: function (m) {
      this._map = m;
      this._canvas = L.DomUtil.create("canvas", "leaflet-zoom-animated");
      this._canvas.style.pointerEvents = "none";
      this._canvas.style.position = "absolute";
      m.getPanes().overlayPane.appendChild(this._canvas);
      m.on("moveend zoomend resize", this._redraw, this);
      this._redraw();
    },
    onRemove: function (m) {
      L.DomUtil.remove(this._canvas);
      m.off("moveend zoomend resize", this._redraw, this);
    },
    setCells: function (cells) {
      this._cells = cells || [];
      this._redraw();
    },
    _redraw: function () {
      if (!this._map || !this._canvas) return;
      const size = this._map.getSize();
      const topLeft = this._map.containerPointToLayerPoint([0, 0]);
      L.DomUtil.setPosition(this._canvas, topLeft);
      this._canvas.width = size.x;
      this._canvas.height = size.y;

      const ctx = this._canvas.getContext("2d");
      ctx.clearRect(0, 0, size.x, size.y);

      const bounds = this._map.getBounds().pad(0.05);
      const south = bounds.getSouth();
      const north = bounds.getNorth();
      const west = bounds.getWest();
      const east = bounds.getEast();

      const halfM = (cfg.cell_size_m || 500) / 2.0;
      const dLat = halfM / 111320.0;

      // Group draws by colour to minimise canvas state switches
      const buckets = {
        red: [],
        orange: [],
        yellow: [],
      };

      for (let i = 0; i < this._cells.length; i++) {
        const c = this._cells[i];
        const lat = c[0];
        const lon = c[1];
        if (lat < south || lat > north || lon < west || lon > east) continue;
        const frac = c[2];
        if (frac >= cfg.red) buckets.red.push(c);
        else if (frac >= cfg.likely) buckets.orange.push(c);
        else buckets.yellow.push(c);
      }

      const drawBucket = (items, fill) => {
        if (!items.length) return;
        ctx.fillStyle = fill;
        for (let i = 0; i < items.length; i++) {
          const lat = items[i][0];
          const lon = items[i][1];
          const dLon = halfM / (111320.0 * Math.cos((lat * Math.PI) / 180.0));
          const nw = this._map.latLngToContainerPoint([lat + dLat, lon - dLon]);
          const se = this._map.latLngToContainerPoint([lat - dLat, lon + dLon]);
          const w = Math.max(1.5, se.x - nw.x);
          const h = Math.max(1.5, se.y - nw.y);
          ctx.fillRect(nw.x, nw.y, w, h);
        }
      };

      drawBucket(buckets.yellow, "rgba(234, 179, 8, 0.45)");
      drawBucket(buckets.orange, "rgba(249, 115, 22, 0.55)");
      drawBucket(buckets.red, "rgba(220, 38, 38, 0.65)");
    },
  });

  const floodLayer = new FloodCanvasLayer([]);
  floodLayer.addTo(map);

  // Fetch all CSV cells once and draw
  fetch("/api/flood-cells")
    .then((res) => res.json())
    .then((cells) => {
      floodLayer.setCells(cells);
    })
    .catch((err) => console.error("Failed to load flood cells:", err));

  // Victim pin marker
  const marker = L.marker([options.centerLat, options.centerLon], {
    draggable: Boolean(options.draggablePin),
  }).addTo(map);

  function updatePin(lat, lon, zoomLevel) {
    marker.setLatLng([lat, lon]);
    if (zoomLevel) {
      map.setView([lat, lon], zoomLevel);
    } else {
      map.panTo([lat, lon]);
    }
    if (typeof options.onPinMove === "function") {
      options.onPinMove(lat, lon);
    }
  }

  if (options.draggablePin) {
    marker.on("dragend", function () {
      const pos = marker.getLatLng();
      if (typeof options.onPinMove === "function") {
        options.onPinMove(pos.lat, pos.lng);
      }
    });

    map.on("click", function (e) {
      updatePin(e.latlng.lat, e.latlng.lng);
    });
  }

  return {
    map: map,
    marker: marker,
    setPin: updatePin,
  };
}
