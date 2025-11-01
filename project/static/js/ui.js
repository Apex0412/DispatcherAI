(function (global) {
  const themeKey = 'airoad-theme';

  function setTheme(theme) {
    const isDark = theme === 'dark';
    document.body.classList.toggle('dark', isDark);
    const toggle = document.getElementById('themeToggle');
    if (toggle) {
      toggle.checked = isDark;
    }
    localStorage.setItem(themeKey, theme);
  }

  function initTheme() {
    const stored = localStorage.getItem(themeKey) || 'light';
    setTheme(stored);
    const toggle = document.getElementById('themeToggle');
    if (toggle) {
      toggle.addEventListener('change', () => {
        setTheme(toggle.checked ? 'dark' : 'light');
      });
    }
  }

  function populateTractorSelect(count) {
    const select = document.getElementById('tractorSelect');
    if (!select) return;
    select.innerHTML = '';
    for (let i = 1; i <= count; i += 1) {
      const option = document.createElement('option');
      option.value = `tractor_${String(i).padStart(2, '0')}`;
      option.textContent = `Трактор ${String(i).padStart(2, '0')}`;
      select.appendChild(option);
    }
  }

  function fillSettingsForm(settings) {
    const form = document.getElementById('settingsForm');
    if (!form) return;
    form.grid_cells.value = settings.grid_cells;
    form.n_units.value = settings.n_units;
    form.target_km.value = settings.target_km;
    form.max_waypoints.value = settings.max_waypoints;
    form.base_lat.value = settings.base_lat;
    form.base_lon.value = settings.base_lon;
    form.center_lat.value = settings.center_lat;
    form.center_lon.value = settings.center_lon;
    form.travel_mode.value = settings.travel_mode;
    form.use_base_as_start.checked = !!settings.use_base_as_start;
    form.advanced_opt.checked = !!settings.advanced_opt;
    form.street_source.value = settings.street_source;
    populateTractorSelect(settings.n_units);
  }

  function readSettingsForm() {
    const form = document.getElementById('settingsForm');
    if (!form) return null;
    return {
      grid_cells: Number(form.grid_cells.value),
      n_units: Number(form.n_units.value),
      target_km: Number(form.target_km.value),
      max_waypoints: Number(form.max_waypoints.value),
      base_lat: Number(form.base_lat.value),
      base_lon: Number(form.base_lon.value),
      center_lat: Number(form.center_lat.value),
      center_lon: Number(form.center_lon.value),
      travel_mode: form.travel_mode.value,
      use_base_as_start: form.use_base_as_start.checked,
      advanced_opt: form.advanced_opt.checked,
      street_source: form.street_source.value,
    };
  }

  function appendLog(message) {
    const log = document.getElementById('log');
    if (!log) return;
    log.value += `${message}\n`;
    log.scrollTop = log.scrollHeight;
  }

  function clearLog() {
    const log = document.getElementById('log');
    if (log) {
      log.value = '';
    }
  }

  function updateProgress(stage, data) {
    const list = document.getElementById('progressList');
    if (!list) return;
    const item = list.querySelector(`[data-stage="${stage}"]`);
    if (!item) return;
    const percent = data.percent ?? 0;
    const stepLabel = item.querySelector('strong');
    const timeLabel = item.querySelector('time');
    if (stepLabel) {
      stepLabel.textContent = `${percent}%`;
    }
    if (timeLabel) {
      timeLabel.textContent = new Date().toLocaleTimeString();
    }
  }

  function setBuildDisabled(disabled) {
    const btn = document.getElementById('buildRoutesBtn');
    if (btn) {
      btn.disabled = disabled;
      btn.classList.toggle('btn-disabled', disabled);
    }
  }

  function initControls(callbacks) {
    initTheme();
    const form = document.getElementById('settingsForm');
    if (form && callbacks.onSettingsSave) {
      form.addEventListener('submit', (event) => {
        event.preventDefault();
        const payload = readSettingsForm();
        callbacks.onSettingsSave(payload);
      });
    }

    const healthBtn = document.getElementById('healthBtn');
    if (healthBtn && callbacks.onHealthCheck) {
      healthBtn.addEventListener('click', callbacks.onHealthCheck);
    }
    const gridBtn = document.getElementById('generateGridBtn');
    if (gridBtn && callbacks.onGenerateGrid) {
      gridBtn.addEventListener('click', callbacks.onGenerateGrid);
    }
    const assignBtn = document.getElementById('autoAssignBtn');
    if (assignBtn && callbacks.onAutoAssign) {
      assignBtn.addEventListener('click', callbacks.onAutoAssign);
    }
    const clearRoutesBtn = document.getElementById('clearRoutesBtn');
    if (clearRoutesBtn && callbacks.onClearRoutes) {
      clearRoutesBtn.addEventListener('click', callbacks.onClearRoutes);
    }
    const buildBtn = document.getElementById('buildRoutesBtn');
    if (buildBtn && callbacks.onBuildRoutes) {
      buildBtn.addEventListener('click', callbacks.onBuildRoutes);
    }

    const clearLogBtn = document.getElementById('clearLogBtn');
    if (clearLogBtn) {
      clearLogBtn.addEventListener('click', clearLog);
    }

    const gridToggle = document.getElementById('gridToggle');
    if (gridToggle && callbacks.onToggleGrid) {
      gridToggle.addEventListener('change', () => callbacks.onToggleGrid(gridToggle.checked));
    }
    const roadsToggle = document.getElementById('roadsToggle');
    if (roadsToggle && callbacks.onToggleRoads) {
      roadsToggle.addEventListener('change', () => callbacks.onToggleRoads(roadsToggle.checked));
    }
    const tractorSelect = document.getElementById('tractorSelect');
    if (tractorSelect && callbacks.onSelectTractor) {
      tractorSelect.addEventListener('change', () => callbacks.onSelectTractor(tractorSelect.value));
    }
  }

  global.AppUI = {
    initControls,
    fillSettingsForm,
    appendLog,
    clearLog,
    updateProgress,
    setBuildDisabled,
    populateTractorSelect,
  };
})(window);
