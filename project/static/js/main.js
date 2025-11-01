(function () {
  const socket = io();
  let currentSettings = null;

  function log(message) {
    AppUI.appendLog(message);
  }

  function fetchSettings() {
    return fetch('/api/settings')
      .then((res) => res.json())
      .then((data) => {
        currentSettings = data;
        return data;
      });
  }

  function refreshTractorSelect() {
    if (currentSettings) {
      AppUI.populateTractorSelect(currentSettings.n_units);
    }
  }

  function handleHealth() {
    log('[SYS] Проверка системы...');
    fetch('/api/health')
      .then((res) => res.json())
      .then((data) => {
        log(`[SYS] Статус: ${data.status}`);
        log(`[SYS] GEO.kml: ${JSON.stringify(data.files['GEO.kml'])}`);
        log(`[SYS] RoadCity.kml: ${JSON.stringify(data.files['RoadCity.kml'])}`);
        log(`[SYS] grid.geojson: ${JSON.stringify(data.files['grid.geojson'])}`);
        AppUI.setBuildDisabled(data.status !== 'ok');
      })
      .catch((err) => {
        log(`[ERROR] Health check failed: ${err}`);
      });
  }

  function handleGenerateGrid() {
    log('[GRID] Запрос генерации сетки');
    fetch('/api/grid/generate', { method: 'POST' });
  }

  function handleAutoAssign() {
    log('[ASSIGN] Запуск автораспределения');
    fetch('/api/assign/auto', { method: 'POST' });
  }

  function handleClearRoutes() {
    log('[ROUTE] Очистка маршрутов');
    fetch('/api/routes/clear', { method: 'POST' });
    AppMap.clearRoutes();
  }

  function handleBuildRoutes() {
    log('[ROUTE] Запрос на построение маршрутов');
    fetch('/api/routes/build', { method: 'POST' });
  }

  function handleSettingsSave(payload) {
    log('[SETTINGS] Сохранение настроек');
    fetch('/api/settings', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
      .then((res) => res.json())
      .then((data) => {
        currentSettings = data.settings;
        AppUI.fillSettingsForm(currentSettings);
        refreshTractorSelect();
      })
      .catch((err) => {
        log(`[ERROR] Не удалось сохранить настройки: ${err}`);
      });
  }

  function handleToggleGrid(checked) {
    log(`[MAP] Переключено: Сетка = ${checked}`);
    AppMap.setGridVisible(checked);
  }

  function handleToggleRoads(checked) {
    log(`[MAP] Переключено: Дороги = ${checked}`);
    AppMap.setRoadsVisible(checked);
  }

  function handleSelectTractor(tractorId) {
    log(`[MAP] Фокус на ${tractorId}`);
    AppMap.focusTractor(tractorId);
  }

  function initSocket() {
    socket.on('log', (payload) => {
      if (payload && payload.msg) {
        log(payload.msg);
      }
    });

    socket.on('progress', (payload) => {
      if (!payload) return;
      const stage = payload.stage;
      switch (stage) {
        case 'prep':
          AppUI.updateProgress('prep', payload);
          break;
        case 'geo':
          AppUI.updateProgress('geo', payload);
          break;
        case 'roads':
          AppUI.updateProgress('roads', payload);
          break;
        case 'grid':
          AppUI.updateProgress('grid', payload);
          break;
        case 'assign':
          AppUI.updateProgress('assign', payload);
          break;
        case 'routing':
        case 'routing_units':
          AppUI.updateProgress('routing', payload);
          break;
        case 'export':
          AppUI.updateProgress('export', payload);
          break;
        default:
          break;
      }
    });

    socket.on('grid', (geojson) => {
      log('[GRID] Получена новая сетка');
      AppMap.updateGrid(geojson);
      AppUI.updateProgress('grid', { percent: 100 });
    });

    socket.on('roads', (geojson) => {
      log('[ROADS] Обновлены линии дорог');
      AppMap.updateRoads(geojson);
      AppUI.updateProgress('roads', { percent: 100 });
    });

    socket.on('route_segment', (payload) => {
      if (!payload) return;
      if (payload.type === 'clear') {
        AppMap.clearRoutes();
        return;
      }
      AppMap.addRouteSegment(payload.tractor_id, payload.type, payload.coords || []);
      AppUI.updateProgress('routing', { percent: payload.percent || 0 });
    });

    socket.on('settings', (settings) => {
      currentSettings = settings;
      AppUI.fillSettingsForm(settings);
      refreshTractorSelect();
    });

    socket.on('assignments', (assignments) => {
      log('[ASSIGN] Получены назначения');
      AppMap.updateAssignments(assignments);
      AppUI.updateProgress('assign', { percent: 100 });
    });
  }

  function preloadData(settings) {
    fetch('/api/grid')
      .then((res) => (res.ok ? res.json() : null))
      .then((geojson) => {
        if (geojson) {
          AppMap.updateGrid(geojson);
        }
      })
      .catch(() => {});

    fetch('/api/roads')
      .then((res) => res.json())
      .then((geojson) => AppMap.updateRoads(geojson))
      .catch(() => {});
  }

  document.addEventListener('DOMContentLoaded', () => {
    AppUI.initControls({
      onSettingsSave: handleSettingsSave,
      onHealthCheck: handleHealth,
      onGenerateGrid: handleGenerateGrid,
      onAutoAssign: handleAutoAssign,
      onClearRoutes: handleClearRoutes,
      onBuildRoutes: handleBuildRoutes,
      onToggleGrid: handleToggleGrid,
      onToggleRoads: handleToggleRoads,
      onSelectTractor: handleSelectTractor,
    });

    fetchSettings().then((settings) => {
      AppUI.fillSettingsForm(settings);
      AppMap.init(settings.center_lat, settings.center_lon);
      refreshTractorSelect();
      preloadData(settings);
      AppUI.updateProgress('prep', { percent: 100 });
    });

    initSocket();
  });
})();
