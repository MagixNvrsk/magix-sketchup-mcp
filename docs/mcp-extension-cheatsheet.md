# Шпаргалка MCP-расширения SketchUp (`sketchup-mcp2`)

Одна страница для быстрой подготовки бенчмарков и скриптов. Проверено на `sketchup-mcp2` v0.7.0 / SketchUp 2027.

- Карта проекта и команды: [project-map.md](project-map.md)
- Плейбуки задач: [playbooks/README.md](playbooks/README.md)
- Общая MCP-обвязка: `scripts/mcp_common.py`; бенчмарк-хелперы: `scripts/mcp_bench_common.py`; единый префлайт: `scripts/preflight.py`.

## Подключение и запуск

- Мост: TCP `127.0.0.1:9876`; токен берётся из `%APPDATA%\MCPforSketchUp\auth_token` и передаётся в `SKETCHUP_MCP_TOKEN`.
- В Python: `src/sketchup_mcp/connection.py`, `get_connection()` / `close_connection()`; один постоянный connection на весь прогон.
- `python scripts/dev_call.py --list` — список инструментов.
- `python scripts/dev_call.py --doctor` — версии client/installed/live.
- `python scripts/mcp_probe.py` — один сводный `eval_ruby`-запрос о модели/API.
- `python scripts/bench_colosseum.py --dry-run` / `bench_landmark.py --dry-run` — офлайн-проверка плана без SketchUp.

## Единицы и примитивы

- **Все аргументы MCP — в миллиметрах**; внутри SketchUp дюймы (конвертация в хендлерах).
- `create_component`:
  - `type`: `cube | cylinder | cone | sphere`;
  - `position` — **min corner** [x, y, z], не центр;
  - `cube`: `dimensions=[sx, sy, sz]`, каждое `>= 0.1`;
  - `cylinder`: `[diameter, 0, height]`, `>= 1.0` (dims[1] игнорируется);
  - `cone`: `[diameter, 0, height]`, `>= 1.0`;
  - `sphere`: `[diameter, 0, 0]`, диаметр `>= 1.0`;
  - `segments` 3..128; `name` — имя группы.
- `transform_entities`: `ids` (строки id или `{"$ref":"name.id"}`), плюс хотя бы одно из `move` (мм), `rotation` (градусы), `scale` (без нулей), `mirror`.
  - Порядок поворотов: `R = Rz(rz) · Ry(ry) · Rx(rx)` вокруг центра общего bbox.
  - Балка вдоль локальной X из p1 в p2: `ry = asin(-dz/L)`, `rz = atan2(dy, dx)`, поворот вокруг середины.
  - Ориентированный бокс: создать `cube` с центром в нужной точке и повернуть `rotation [0,0,rz]`.
- `ellipse` из цилиндра: `create_component cylinder` диаметром `2a`, затем `transform_entities scale [1, b/a, 1]` (масштаб вокруг центра bbox).

## Batch и ссылки

- `batch {calls:[{tool, arguments, as?}, ...]}` — одна undo-операция, всё-или-ничего.
- `as` даёт имя результату; ссылка `{"$ref":"name.id"}` или `${name.field}` работает в аргументах последующих вызовов того же batch.
- Вложенные `undo/redo/batch` запрещены.
- Рекомендуемый размер пакета: ~140 записей (create+transform считаются двумя).

## Материалы, слои, камера

- `create_material {name, color:"#rrggbb", alpha?, metallic?, roughness?}` — повторное имя с тем же именем отклоняется.
- `set_material {id, material}` — группа/компонент/грань/ребро; имя материала или цвет.
- `get_viewport_screenshot` / `eval_ruby` + `active_view.write_image(filename:, width:, height:, antialias:)` — PNG; для `eval_ruby` возвращать `.to_json`.
- Камера: `Sketchup::Camera.new(eye, target, up)`, `perspective=true`, `fov=35`; `eye = center + dir_normalized * diag * factor`.

## Lifecycle через `eval_ruby` (вне времени геометрии)

- Новая пустая модель: `Sketchup.file_new`; затем очистить шаблон:
  `m=Sketchup.active_model; m.start_operation("Clear template", true); m.entities.clear!; m.commit_operation`.
- Сохранение: `m.save("C:/path/file.skp")` возвращает `true/false`; после успеха `modified? == false`.
- Рабочий каталог для `.skp` и PNG лучше ASCII (`C:/skwork/...`), затем копировать в репозиторий.
- `eval_ruby` возвращает `.to_s` последнего выражения; `puts` не перехватывается.

## Инварианты для бенчмарков

- Геометрия — только MCP-инструменты; `eval_ruby` — только новая модель/сохранение/камера.
- Перед живым запуском: `--dry-run` должен вернуть `ok: true`; затем один smoke-batch (create → rotate → get → delete) в пустой модели, потом полный прогон.
- В отчёте разделять: время геометрии, время материалов, lifecycle/save/screenshot.
- Известные особенности: у наклонных балок скошенные торцы, поэтому bbox может немного выходить ниже z=0; `eval_ruby`-код работает в дюймах, если использовать геометрию напрямую.
