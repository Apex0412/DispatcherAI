(function (global) {
  const TRACTOR_COLORS = [
    '#2563eb',
    '#f97316',
    '#10b981',
    '#ec4899',
    '#6366f1',
    '#eab308',
    '#0ea5e9',
    '#ef4444',
  ];

  const mapState = {
    map: null,
    gridLayer: null,
    roadsLayer: null,
    routesGroup: null,
    assignments: {},
    gridGeoJSON: null,
    roadGeoJSON: null,
    showGrid: true,
    showRoads: true,
  };

  function colorForTractor(tractorId) {
    const match = /([0-9]+)/.exec(tractorId || '');
    const index = match ? parseInt(match[1], 10) - 1 : 0;
    return TRACTOR_COLORS[index % TRACTOR_COLORS.length];
  }

  function styleForCell(feature) {
    const id = feature.id;
    const tractor = mapState.assignments[id];
    const color = tractor ? colorForTractor(tractor) : '#6b7280';
    return {
      color,
      weight: 1,
      fillOpacity: tractor ? 0.35 : 0.15,
      opacity: 0.9,
    };
  }

  function init(centerLat, centerLon) {
    if (mapState.map) {
      return;
    }
    mapState.map = L.map('map', {
      zoomControl: true,
    }).setView([centerLat, centerLon], 14);

    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap contributors',
    }).addTo(mapState.map);

    mapState.routesGroup = L.layerGroup().addTo(mapState.map);
  }

  function rebuildGrid() {
    if (!mapState.map || !mapState.gridGeoJSON) return;
    if (mapState.gridLayer) {
      mapState.map.removeLayer(mapState.gridLayer);
    }
    mapState.gridLayer = L.geoJSON(mapState.gridGeoJSON, {
      style: styleForCell,
    });
    if (mapState.showGrid) {
      mapState.gridLayer.addTo(mapState.map);
    }
  }

  function rebuildRoads() {
    if (!mapState.map || !mapState.roadGeoJSON) return;
    if (mapState.roadsLayer) {
      mapState.map.removeLayer(mapState.roadsLayer);
    }
    mapState.roadsLayer = L.geoJSON(mapState.roadGeoJSON, {
      style: {
        color: '#111827',
        weight: 2,
      },
    });
    if (mapState.showRoads) {
      mapState.roadsLayer.addTo(mapState.map);
    }
  }

  function updateGrid(geojson) {
    mapState.gridGeoJSON = geojson;
    rebuildGrid();
  }

  function updateRoads(geojson) {
    mapState.roadGeoJSON = geojson;
    rebuildRoads();
  }

  function clearRoutes() {
    if (mapState.routesGroup) {
      mapState.routesGroup.clearLayers();
    }
  }

  function addRouteSegment(tractorId, type, coords) {
    if (!mapState.routesGroup) return;
    const color = colorForTractor(tractorId);
    const latlngs = coords.map(([lat, lon]) => [lat, lon]);
    const isDrive = type === 'drive';
    const polyline = L.polyline(latlngs, {
      color,
      weight: isDrive ? 3 : 5,
      opacity: isDrive ? 0.7 : 1,
      dashArray: isDrive ? '8 8' : null,
    });
    polyline.addTo(mapState.routesGroup);
  }

  function setGridVisible(isVisible) {
    mapState.showGrid = isVisible;
    if (!mapState.gridLayer) return;
    if (isVisible) {
      mapState.gridLayer.addTo(mapState.map);
    } else {
      mapState.map.removeLayer(mapState.gridLayer);
    }
  }

  function setRoadsVisible(isVisible) {
    mapState.showRoads = isVisible;
    if (!mapState.roadsLayer) return;
    if (isVisible) {
      mapState.roadsLayer.addTo(mapState.map);
    } else {
      mapState.map.removeLayer(mapState.roadsLayer);
    }
  }

  function updateAssignments(assignments) {
    mapState.assignments = assignments || {};
    if (mapState.gridGeoJSON) {
      rebuildGrid();
    }
  }

  function focusTractor(tractorId) {
    if (!mapState.routesGroup) return;
    const layers = mapState.routesGroup.getLayers();
    if (!layers.length) return;
    const targetLayers = layers.filter((layer) => {
      const color = layer.options.color;
      return color === colorForTractor(tractorId);
    });
    const group = targetLayers.length ? L.featureGroup(targetLayers) : L.featureGroup(layers);
    mapState.map.fitBounds(group.getBounds().pad(0.15));
  }

  global.AppMap = {
    init,
    updateGrid,
    updateRoads,
    clearRoutes,
    addRouteSegment,
    setGridVisible,
    setRoadsVisible,
    updateAssignments,
    focusTractor,
  };
})(window);
