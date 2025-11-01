const map = L.map('map', {
  zoomControl: false,
}).setView([54.92, 37.4], 13);

L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
  attribution: '&copy; OpenStreetMap contributors',
  maxZoom: 19,
}).addTo(map);

L.control.zoom({ position: 'topright' }).addTo(map);
L.control.scale({ imperial: false }).addTo(map);

const layers = {
  polygon: null,
  roads: null,
  grid: null,
  routes: null,
};

const layerVisibility = {
  polygon: true,
  roads: true,
  grid: true,
  routes: true,
};

const state = {
  config: {
    tractors: 0,
  },
  cellAssignments: {},
  lineAssignments: {},
  tractorColors: {},
  lastRoutes: null,
  focusTractor: null,
};

const logContainer = document.getElementById('logLines');
const etaEl = document.getElementById('eta');
const googleIndicator = document.getElementById('googleIndicator');
const legendEl = document.getElementById('legend');
const progressBar = document.getElementById('progressBar');
const progressLabel = document.getElementById('progressLabel');
const progressCard = document.getElementById('progressCard');
const focusSelect = document.getElementById('tractorFocus');

function hexToRgb(hex) {
  if (!hex || typeof hex !== 'string') return null;
  const normalized = hex.replace('#', '');
  if (normalized.length !== 6) return null;
  const num = parseInt(normalized, 16);
  return {
    r: (num >> 16) & 255,
    g: (num >> 8) & 255,
    b: num & 255,
  };
}

function rgba(hex, alpha = 0.35) {
  const rgb = hexToRgb(hex);
  if (!rgb) return `rgba(59,130,246,${alpha})`;
  return `rgba(${rgb.r},${rgb.g},${rgb.b},${alpha})`;
}

function lighten(hex, factor = 0.4) {
  const rgb = hexToRgb(hex);
  if (!rgb) return '#93c5fd';
  const apply = (value) => Math.min(255, Math.round(value + (255 - value) * factor));
  const toHex = (value) => value.toString(16).padStart(2, '0');
  return `#${toHex(apply(rgb.r))}${toHex(apply(rgb.g))}${toHex(apply(rgb.b))}`;
}

function setIndicator(ok) {
  if (ok === true) {
    googleIndicator.textContent = 'Google API: OK';
    googleIndicator.classList.remove('warn', 'idle');
    googleIndicator.classList.add('ok');
  } else if (ok === false) {
    googleIndicator.textContent = 'Google API: нет';
    googleIndicator.classList.remove('ok', 'idle');
    googleIndicator.classList.add('warn');
  } else {
    googleIndicator.textContent = 'Google API: неизвестно';
    googleIndicator.classList.remove('ok', 'warn');
    googleIndicator.classList.add('idle');
  }
}

function styleForCell(feature) {
  const cellId = feature.id;
  const tractor = state.cellAssignments[cellId];
  const color = state.tractorColors[tractor];
  const focus = state.focusTractor;
  const isFocus = focus ? tractor === focus : false;
  return {
    color: color || '#2563eb',
    weight: isFocus ? 2.5 : 1,
    fillColor: tractor ? rgba(color || '#2563eb', isFocus ? 0.45 : 0.25) : 'rgba(148, 163, 184, 0.1)',
    fillOpacity: tractor ? (isFocus ? 0.45 : 0.25) : 0.1,
    dashArray: tractor ? null : '4,3',
  };
}

function styleForRoad(feature) {
  const lineId = feature.id;
  const tractor = state.lineAssignments[lineId];
  const color = state.tractorColors[tractor];
  const focus = state.focusTractor;
  const isFocus = focus ? tractor === focus : false;
  return {
    color: color || '#6b7280',
    weight: isFocus ? 4 : tractor ? 2.6 : 1.6,
    opacity: focus ? (isFocus ? 1 : 0.25) : tractor ? 0.85 : 0.45,
  };
}

function styleForRoute(feature) {
  const tractor = feature.properties?.tractor;
  const color = feature.properties?.color || state.tractorColors[tractor] || '#2563eb';
  const focus = state.focusTractor;
  const isFocus = focus ? tractor === focus : false;
  return {
    color,
    weight: isFocus ? 6 : 4,
    opacity: focus ? (isFocus ? 1 : 0.3) : 0.9,
  };
}

function ensureLayerVisibility() {
  Object.entries(layers).forEach(([key, layer]) => {
    if (!layer) return;
    if (layerVisibility[key]) {
      if (!map.hasLayer(layer)) {
        layer.addTo(map);
      }
    } else if (map.hasLayer(layer)) {
      map.removeLayer(layer);
    }
  });
}

function drawPolygon(geojson) {
  if (!geojson) return;
  if (layers.polygon) {
    layers.polygon.remove();
  }
  layers.polygon = L.geoJSON(geojson, {
    style: {
      color: '#10b981',
      weight: 2,
      fillColor: lighten('#10b981', 0.25),
      fillOpacity: 0.08,
    },
  }).addTo(map);
  ensureLayerVisibility();
  map.fitBounds(layers.polygon.getBounds(), { padding: [30, 30] });
}

function onCellClick(feature, layer) {
  layer.on('click', () => {
    const tractor = prompt(`Назначить клетку ${feature.id} трактору №`, String(state.focusTractor || 1));
    if (!tractor) return;
    fetch('/api/assign/cell', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ cell_id: feature.id, tractor: Number(tractor) }),
    })
      .then((res) => res.json())
      .then(handleAssignmentsResponse)
      .catch(console.error);
  });
}

function onRoadClick(feature, layer) {
  layer.on('click', () => {
    const tractor = prompt(`Назначить линию ${feature.id} трактору №`, String(state.focusTractor || 1));
    if (!tractor) return;
    fetch('/api/assign/line', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ line_id: feature.id, tractor: Number(tractor) }),
    })
      .then((res) => res.json())
      .then(handleAssignmentsResponse)
      .catch(console.error);
  });
}

function drawRoads(geojson) {
  if (layers.roads) {
    layers.roads.remove();
  }
  if (!geojson) return;
  layers.roads = L.geoJSON(geojson, {
    style: styleForRoad,
    onEachFeature: onRoadClick,
  }).addTo(map);
  ensureLayerVisibility();
}

function drawGrid(geojson) {
  if (layers.grid) {
    layers.grid.remove();
  }
  if (!geojson) return;
  layers.grid = L.geoJSON(geojson, {
    style: styleForCell,
    onEachFeature: onCellClick,
  }).addTo(map);
  ensureLayerVisibility();
}

function updateRoutes(geojson) {
  state.lastRoutes = geojson;
  if (layers.routes) {
    layers.routes.remove();
  }
  if (!geojson || !geojson.features) return;
  layers.routes = L.geoJSON(geojson, {
    style: styleForRoute,
    onEachFeature: (feature, layer) => {
      const distance = feature.properties?.distance_km ?? 0;
      const tractor = feature.properties?.tractor ?? '?';
      layer.bindTooltip(`Трактор ${String(tractor).padStart(2, '0')} · ${distance.toFixed(2)} км`);
    },
  }).addTo(map);
  ensureLayerVisibility();
}

function refreshStyles() {
  if (layers.grid) {
    layers.grid.setStyle(styleForCell);
  }
  if (layers.roads) {
    layers.roads.setStyle(styleForRoad);
  }
  if (layers.routes) {
    layers.routes.setStyle(styleForRoute);
  }
}

function formatLogLine(text) {
  const row = document.createElement('div');
  row.className = 'log-line';
  if (text.includes('[ERROR]')) {
    row.classList.add('error');
  } else if (text.includes('[ROUTING]')) {
    row.classList.add('routing');
  } else if (text.includes('[ASSIGN]')) {
    row.classList.add('assign');
  }
  row.textContent = text;
  return row;
}

function appendLog(lines) {
  if (!Array.isArray(lines)) return;
  logContainer.innerHTML = '';
  const fragment = document.createDocumentFragment();
  lines.forEach((line) => {
    fragment.appendChild(formatLogLine(line));
  });
  logContainer.appendChild(fragment);
  logContainer.scrollTop = logContainer.scrollHeight;
}

function updateLegend() {
  legendEl.innerHTML = '';
  const entries = [];
  for (let i = 1; i <= (state.config.tractors || 0); i += 1) {
    entries.push({ id: i, color: state.tractorColors[i] });
  }
  if (!entries.length) return;
  const fragment = document.createDocumentFragment();
  entries.forEach(({ id, color }) => {
    const item = document.createElement('div');
    item.className = 'legend-item';
    const swatch = document.createElement('span');
    swatch.className = 'legend-swatch';
    swatch.style.backgroundColor = color || '#94a3b8';
    item.appendChild(swatch);
    const label = document.createElement('span');
    label.textContent = `Трактор ${String(id).padStart(2, '0')}`;
    item.appendChild(label);
    fragment.appendChild(item);
  });
  legendEl.appendChild(fragment);
}

function updateFocusOptions() {
  focusSelect.innerHTML = '';
  const allOption = document.createElement('option');
  allOption.value = '';
  allOption.textContent = 'Все тракторы';
  focusSelect.appendChild(allOption);
  for (let i = 1; i <= (state.config.tractors || 0); i += 1) {
    const option = document.createElement('option');
    option.value = String(i);
    option.textContent = `Трактор ${String(i).padStart(2, '0')}`;
    focusSelect.appendChild(option);
  }
  if (state.focusTractor) {
    focusSelect.value = String(state.focusTractor);
  }
}

function setFocus(tractorId) {
  state.focusTractor = tractorId ? Number(tractorId) : null;
  refreshStyles();
  if (!state.focusTractor || !layers.routes) return;
  layers.routes.eachLayer((layer) => {
    const tractor = layer.feature?.properties?.tractor;
    if (tractor === state.focusTractor) {
      const bounds = layer.getBounds();
      if (bounds.isValid()) {
        map.fitBounds(bounds.pad(0.2));
      }
    }
  });
}

function updateProgress(progress) {
  if (!progress || !progress.total) {
    progressBar.style.width = '0%';
    progressLabel.textContent = 'Ожидание действий';
    progressCard.classList.remove('active');
    return;
  }
  const percent = progress.percent ?? 0;
  progressBar.style.width = `${percent}%`;
  const stage = progress.stage || 'Маршрутизация';
  progressLabel.textContent = `${stage} · ${percent}% (${progress.current}/${progress.total})`;
  progressCard.classList.add('active');
}

function applyAssignmentsFromPayload(payload) {
  if (!payload) return;
  if (payload.assignments) {
    if (payload.assignments.cells) {
      state.cellAssignments = payload.assignments.cells;
    }
    if (payload.assignments.lines) {
      state.lineAssignments = payload.assignments.lines;
    }
  }
  if (payload.assign_cells) {
    state.cellAssignments = payload.assign_cells;
  }
  if (payload.assign_lines) {
    state.lineAssignments = payload.assign_lines;
  }
  if (payload.colors) {
    state.tractorColors = payload.colors;
  }
  if (payload.tractor_colors) {
    state.tractorColors = payload.tractor_colors;
  }
  if (payload.grid) {
    drawGrid(payload.grid);
  } else {
    refreshStyles();
  }
  if (payload.roads) {
    drawRoads(payload.roads);
  }
  updateLegend();
  updateFocusOptions();
  refreshStyles();
}

function handleAssignmentsResponse(data) {
  if (!data?.ok) {
    alert(data?.error || 'Ошибка обновления назначения');
    return;
  }
  applyAssignmentsFromPayload(data);
}

async function fetchConfig() {
  const res = await fetch('/api/config');
  const config = await res.json();
  state.config = config;
  document.getElementById('tractors').value = config.tractors;
  document.getElementById('limitKm').value = config.limit_km;
  document.getElementById('travelMode').value = config.travel_mode;
  document.getElementById('maxWaypoints').value = config.max_waypoints;
  document.getElementById('gridCells').value = config.grid_cells;
  document.getElementById('useGrid').checked = config.use_grid;
  document.getElementById('useRoads').checked = config.use_roads;
  state.tractorColors = config.tractor_colors || state.tractorColors;
  updateLegend();
  updateFocusOptions();
  setIndicator(config.google_ok);
}

async function saveConfig() {
  const payload = {
    tractors: Number(document.getElementById('tractors').value),
    limit_km: Number(document.getElementById('limitKm').value),
    travel_mode: document.getElementById('travelMode').value,
    max_waypoints: Number(document.getElementById('maxWaypoints').value),
    grid_cells: Number(document.getElementById('gridCells').value),
    use_grid: document.getElementById('useGrid').checked,
    use_roads: document.getElementById('useRoads').checked,
  };
  const res = await fetch('/api/config', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!data.ok) {
    alert('Не удалось сохранить настройки');
    return;
  }
  state.config = data.config;
  state.tractorColors = data.config.tractor_colors || state.tractorColors;
  updateLegend();
  updateFocusOptions();
}

async function validateKey() {
  const key = document.getElementById('googleKey').value.trim();
  const res = await fetch('/api/validate_key', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ google_key: key }),
  });
  const data = await res.json();
  alert(data.message);
  setIndicator(data.ok);
}

async function loadData() {
  const res = await fetch('/api/load');
  const data = await res.json();
  if (!data.ok) {
    alert(data.error || 'Ошибка загрузки данных');
    return;
  }
  drawPolygon(data.polygon);
  drawRoads(data.roads);
  applyAssignmentsFromPayload(data);
}

async function generateGrid() {
  const cells = Number(document.getElementById('gridCells').value);
  const res = await fetch('/api/grid', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ cells }),
  });
  const data = await res.json();
  if (!data.ok) {
    alert(data.error || 'Ошибка генерации сетки');
    return;
  }
  applyAssignmentsFromPayload(data);
}

async function autoAssign(mode) {
  const res = await fetch('/api/auto_assign', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ mode }),
  });
  const data = await res.json();
  if (!data.ok) {
    alert(data.error || 'Ошибка авто-распределения');
    return;
  }
  applyAssignmentsFromPayload(data);
}

async function clearAssignments() {
  const res = await fetch('/api/assign/clear', { method: 'POST' });
  const data = await res.json();
  if (!data.ok) {
    alert(data.error || 'Не удалось очистить назначения');
    return;
  }
  applyAssignmentsFromPayload(data);
}

async function buildRoutes() {
  const res = await fetch('/api/build', { method: 'POST' });
  const data = await res.json();
  if (!data.ok) {
    alert(data.error || 'Не удалось запустить маршрутизацию');
  }
}

async function exportKml() {
  const res = await fetch('/api/export_kml');
  const data = await res.json();
  if (!data.ok) {
    alert(data.error || 'Экспорт недоступен');
    return;
  }
  alert(`Файл сохранён: ${data.file}`);
}

async function refreshStatus() {
  const res = await fetch('/api/status');
  const data = await res.json();
  appendLog(data.log || []);
  etaEl.textContent = data.eta || '--';
  setIndicator(data.google_ok);
  updateProgress(data.progress);
  applyAssignmentsFromPayload(data);
  if (!data.running) {
    const routesRes = await fetch('/api/routes');
    const routes = await routesRes.json();
    if (routes.features) {
      updateRoutes(routes);
    }
  }
}

function bindLayerToggles() {
  document.querySelectorAll('[data-layer-toggle]').forEach((checkbox) => {
    checkbox.addEventListener('change', (event) => {
      const key = event.target.dataset.layerToggle;
      layerVisibility[key] = event.target.checked;
      ensureLayerVisibility();
    });
  });
}

document.getElementById('saveConfig').addEventListener('click', saveConfig);
document.getElementById('validateKey').addEventListener('click', validateKey);
document.getElementById('loadData').addEventListener('click', loadData);
document.getElementById('generateGrid').addEventListener('click', generateGrid);
document.getElementById('autoAssignGrid').addEventListener('click', () => autoAssign('grid'));
document.getElementById('autoAssignRoads').addEventListener('click', () => autoAssign('roads'));
document.getElementById('autoAssignBoth').addEventListener('click', () => autoAssign('both'));
document.getElementById('clearAssignments').addEventListener('click', clearAssignments);
document.getElementById('buildRoutes').addEventListener('click', buildRoutes);
document.getElementById('exportKml').addEventListener('click', exportKml);
document.getElementById('clearLog').addEventListener('click', () => {
  logContainer.innerHTML = '';
});
focusSelect.addEventListener('change', (event) => {
  setFocus(event.target.value);
});

bindLayerToggles();
fetchConfig();
refreshStatus();
setInterval(refreshStatus, 1500);

// expose for debugging
window.airoadState = state;
