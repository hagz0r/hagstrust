# CS2 Behavioral Fingerprinting MVP Pipeline

Локальный Python-пайплайн для подготовки базового датасета из CS2 demo-файлов (без ML, только ingestion/parsing/dataset build).

## Что делает пайплайн

1. Принимает demo-архивы вручную или скачивает по списку прямых URL.
2. Распаковывает `.dem.gz` и `.zip` в `.dem`.
3. Парсит `.dem` через `awpy` (с fallback на старый API).
4. Сохраняет структурированные таблицы в `parquet`.
5. Строит dataset уровня `one row = one player in one match`.

## Структура проекта

```text
project_root/
  data/
    demos_raw/
    demos_extracted/
    parsed/
      ticks/
    datasets/
    metadata/
  src/
    config.py
    download_demos.py
    extract_archives.py
    parse_demos.py
    build_dataset.py
    utils/
      __init__.py
      logging_utils.py
      data_io.py
      demo_sources.py
      awpy_adapter.py
      validation.py
  pyproject.toml
  uv.lock
  .python-version
  README.md
  config.example.json
```

## Установка (uv)

Требуется `uv` и Python 3.11+.

```bash
uv sync
```

`uv` сам создаст/обновит `.venv` и установит зависимости из `pyproject.toml` + `uv.lock`.

## Конфиг

Скопируйте `config.example.json` в `config.json` и настройте поля:

- `players`: список целевых игроков.
- `demo_urls`: прямые URL на demo-файлы (опционально).
- `match_urls`: ссылки на матчи (опционально; scraping отключен по умолчанию).
- `per_player_demo_limit`: лимит демок на игрока.
- `directories`: пути к данным.
- `download`: таймауты/retry/source file.
- `parse`: параметры парсинга и tick props.

## Входные режимы

### Режим A (manual)

Положите архивы вручную в `data/demos_raw/`:

- `.dem`
- `.dem.gz`
- `.zip` (внутри ожидаются `.dem` или `.dem.gz`)

Запуск:

```bash
uv run python src/download_demos.py --mode manual
```

Этот шаг ничего не качает, только индексирует входные файлы и пишет `download_manifest`.

### Режим B (direct URLs)

Подайте CSV/JSON со списком прямых ссылок.

Пример CSV: `data/metadata/demo_sources.example.csv`

Обязательная колонка:
- `url`

Опциональные колонки:
- `player`
- `match_id`
- `demo_filename`
- `match_url`

Запуск:

```bash
uv run python src/download_demos.py --mode urls --source-file data/metadata/demo_sources.csv
```

## Запуск пайплайна

```bash
uv run python src/download_demos.py
uv run python src/extract_archives.py
uv run python src/parse_demos.py
uv run python src/build_dataset.py
```

Дополнительно:

```bash
uv run python src/parse_demos.py --limit 5 --no-ticks
uv run python src/extract_archives.py --overwrite
```

## Выходные артефакты

После `parse_demos.py`:

- `data/parsed/matches.parquet`
- `data/parsed/players.parquet`
- `data/parsed/kills.parquet`
- `data/parsed/shots.parquet`
- `data/parsed/ticks/ticks_<demo>.parquet` (если `parse_ticks=true`)

После `build_dataset.py`:

- `data/datasets/player_match_dataset.parquet`
- `data/datasets/player_match_dataset.csv`

## Поля итогового dataset

`player_match_dataset.parquet` содержит минимум:

- `demo_file`
- `match_key`
- `match_id`
- `player_name`
- `player_steamid`
- `team_name`
- `total_kills`
- `total_deaths`
- `total_assists`
- `total_shots`
- `total_rounds`
- `map_name`

## Валидации и логи

Реализованы sanity checks:

- аномальное число игроков в матче,
- неконсистентный round score,
- подозрительно много убийств относительно числа раундов,
- пустые/missing parquet output.

Ошибки парсинга пишутся в:

- `data/metadata/parse_errors.parquet`
- `data/metadata/parse_errors.csv`

Также на каждом этапе пишутся manifest-файлы:

- `data/metadata/download_manifest.*`
- `data/metadata/extract_manifest.*`

## Ограничения текущей версии

1. Парсинг ориентирован на `awpy` и совместимость с его текущим API; при нестабильности awpy fallback может вернуть меньше данных (особенно по ticks).
2. `team_name` зависит от доступных полей в демке (`team_name`/`side`) и может быть частично пустым.
3. Автоматический HTML scraping матч-страниц намеренно не включен в основной поток (чтобы не было хрупкого и потенциально ненадежного обхода).
4. `match_id` определяется из manifest или по эвристике имени файла; не всегда доступен.
5. Для больших объёмов tick-данных лучше хранить тики по-демочно (уже реализовано), а дальше делать отдельный этап агрегации.
