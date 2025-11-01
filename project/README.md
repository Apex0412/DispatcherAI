# AIroad Tractor Dispatch Web Tool

AIroad Tractor Dispatch — полнофункциональная система диспетчеризации тракторов для уборки городской территории. Проект включает backend на Flask + Socket.IO и интерактивный фронтенд на Leaflet.

## Быстрый старт

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # заполните API ключи при необходимости
python app.py
```

После запуска откройте [http://localhost:8080](http://localhost:8080).

## Основные возможности

- Загрузка геозоны из `data/GEO.kml` и обязательных дорожных линий из `data/RoadCity.kml`.
- Генерация квадратной сетки с учётом геозоны, хранение в `data/grid.geojson`.
- Автоназначение клеток тракторам с учётом смежности и объёма дорог (`data/assignments.json`).
- Построение маршрутов тракторов с использованием дорожных линий и переездов через Google Directions API (чередование сегментов drive/line).
- Экспорт итоговых маршрутов в `data/routes_grid.kml`.
- Реальный лог и прогресс-чеклист в интерфейсе, переключаемые слои карты, тёмная/светлая тема.

## Структура

```
project/
  app.py                 # Flask + Socket.IO сервер
  assigner.py            # алгоритм автораспределения клеток
  export_kml.py          # сборка KML с маршрутами
  grid_utils.py          # генерация и загрузка сетки
  kml_utils.py           # чтение KML файлов
  router.py              # построение маршрутов тракторов
  settings_store.py      # хранение и загрузка настроек
  requirements.txt
  .env.example
  data/
    GEO.kml
    RoadCity.kml
    grid.geojson
    assignments.json
    routes_grid.kml
  static/
    css/style.css
    js/*.js
  templates/index.html
```

## API и события

Все REST-эндпойнты и Socket.IO события реализованы согласно спецификации: `GET /api/health`, `POST /api/grid/generate`, `POST /api/assign/auto`, `POST /api/routes/build` и другие.

## Тестирование

- Кнопка «Проверка системы» собирает сводку о файлах, зависимостях и API ключах.
- Генерация сетки и автораздача работают через фоновые задачи с live-логом и прогрессом.
- Построение маршрутов обрабатывает проверку базовых координат и создаёт `routes_grid.kml`.

## Примечания

- Для Google Directions укажите `GOOGLE_API_KEY` в `.env`.
- Геокодер улиц можно переключать (Google / Yandex) в настройках интерфейса.
- Маршруты отображаются по мере построения, сегменты выделяются по типу (переезд / линия).
