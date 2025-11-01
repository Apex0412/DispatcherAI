const map = L.map('map').setView([54.92, 37.40], 13);
L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
  attribution: '&copy; OpenStreetMap contributors'
}).addTo(map);

const layers = {
  polygon: null,
  roads: null,
  grid: null,
  routes: null,
};

const palette = [
  '#e41a1c', '#377eb8', '#4daf4a', '#984ea3', '#ff7f00', '#ffff33', '#a65628', '#f781bf', '#999999',
  '#1b9e77', '#d95f02', '#7570b3', '#e7298a', '#66a61e', '#a6cee3'
];

const logContainer = document.getElementById('log');
const etaEl = document.getElementById('eta');
const googleIndicator = document.getElementById('googleIndicator');

function setIndicator(ok) {
  if (ok === true) {
    googleIndicator.textContent = 'Google API: OK';
    googleIndicator.style.background = '#047857';
  } else if (ok === false) {
    googleIndicator.textContent = 'Google API: Нет';
    googleIndicator.style.background = '#b91c1c';
  } else {
    googleIndicator.textContent = 'Google API: неизвестно';
    googleIndicator.style.background = '#374151';
  }
}

function appendLog(lines) {
  logContainer.innerHTML = '';
  lines.forEach(line => {
    const p = document.createElement('p');
    p.textContent = line;
    logContainer.appendChild(p);
  });
  logContainer.scrollTop = logContainer.scrollHeight;
}

function updateRoutes(geojson) {
  if (layers.routes) {
    layers.routes.remove();
  }
  layers.routes = L.geoJSON(geojson, {
    style: feature => ({
      color: feature.properties?.color || '#2563eb',
      weight: 4,
    }),
  }).addTo(map);
}

function onCellClick(feature, layer) {
  layer.on('click', () => {
    const tractor = prompt(`Назначить клетку ${feature.id} трактору №`, '1');
    if (!tractor) return;
    fetch('/api/assign/cell', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ cell_id: feature.id, tractor: Number(tractor) })
    });
  });
}

function onRoadClick(feature, layer) {
  layer.on('click', () => {
    const tractor = prompt(`Назначить линию ${feature.id} трактору №`, '1');
    if (!tractor) return;
    fetch('/api/assign/line', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ line_id: feature.id, tractor: Number(tractor) })
    });
  });
}

function drawPolygon(geojson) {
  if (layers.polygon) {
    layers.polygon.remove();
  }
  layers.polygon = L.geoJSON(geojson, {
    style: { color: '#10b981', weight: 2, fillOpacity: 0.1 }
  }).addTo(map);
  map.fitBounds(layers.polygon.getBounds());
}

function drawRoads(geojson) {
  if (layers.roads) {
    layers.roads.remove();
  }
  layers.roads = L.geoJSON(geojson, {
    style: { color: '#6b7280', weight: 2 },
    onEachFeature: onRoadClick,
  }).addTo(map);
}

function drawGrid(geojson) {
  if (layers.grid) {
    layers.grid.remove();
  }
  layers.grid = L.geoJSON(geojson, {
    style: feature => ({
      color: '#2563eb',
      weight: 1,
      fillOpacity: 0.05,
      fillColor: '#93c5fd'
    }),
    onEachFeature: onCellClick,
  }).addTo(map);
}

async function fetchConfig() {
  const res = await fetch('/api/config');
  const config = await res.json();
  document.getElementById('tractors').value = config.tractors;
  document.getElementById('limitKm').value = config.limit_km;
  document.getElementById('travelMode').value = config.travel_mode;
  document.getElementById('maxWaypoints').value = config.max_waypoints;
  document.getElementById('gridCells').value = config.grid_cells;
  document.getElementById('useGrid').checked = config.use_grid;
  document.getElementById('useRoads').checked = config.use_roads;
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
    body: JSON.stringify(payload)
  });
  const data = await res.json();
  if (!data.ok) {
    alert('Не удалось сохранить настройки');
  }
}

async function validateKey() {
  const key = document.getElementById('googleKey').value.trim();
  const res = await fetch('/api/validate_key', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ google_key: key })
  });
  const data = await res.json();
  alert(data.message);
  setIndicator(data.ok);
}

async function loadData() {
  const res = await fetch('/api/load');
  const data = await res.json();
  if (!data.ok) {
    alert(data.error || 'Ошибка загрузки');
    return;
  }
  drawPolygon(data.polygon);
  drawRoads(data.roads);
}

async function generateGrid() {
  const cells = Number(document.getElementById('gridCells').value);
  const res = await fetch('/api/grid', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ cells })
  });
  const data = await res.json();
  if (!data.ok) {
    alert(data.error || 'Ошибка генерации сетки');
    return;
  }
  drawGrid(data.grid);
}

async function autoAssign(mode) {
  const res = await fetch('/api/auto_assign', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ mode })
  });
  const data = await res.json();
  if (!data.ok) {
    alert(data.error || 'Ошибка авто-распределения');
  }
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
  if (!data.running) {
    const routesRes = await fetch('/api/routes');
    const routes = await routesRes.json();
    if (routes.features) {
      updateRoutes(routes);
    }
  }
}

fetchConfig();
refreshStatus();
setInterval(refreshStatus, 1500);

document.getElementById('saveConfig').addEventListener('click', saveConfig);
document.getElementById('validateKey').addEventListener('click', validateKey);
document.getElementById('loadData').addEventListener('click', loadData);
document.getElementById('generateGrid').addEventListener('click', generateGrid);
document.getElementById('autoAssignGrid').addEventListener('click', () => autoAssign('grid'));
document.getElementById('autoAssignBoth').addEventListener('click', () => autoAssign('both'));
document.getElementById('buildRoutes').addEventListener('click', buildRoutes);
document.getElementById('exportKml').addEventListener('click', exportKml);
