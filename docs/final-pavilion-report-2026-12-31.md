# Итоговый тест: зимний павильон с мангальной печью по референсу

Дата: 2026-12-31. Модель построена через живой MCP-мост `sketchup-mcp2` **v0.11.0** в SketchUp Pro 2027 (27.0.267) на Windows. Единицы — миллиметры, реальный масштаб.

## Поэтапный замер времени

Старт задания зафиксирован в `C:/skwork/final_pavilion_task_start.txt`: **2026-12-31 18:56:09.798 +03:00**.

| Этап | Время / длительность |
|---|---|
| Получение задания и старт | 18:56:09.798 |
| Загрузка правил (`roof`, `walls`, `openings`, `solid_modeling`), анализ и правки генератора, dry-run | до 18:58:52 (≈163 с) |
| Первый живой прогон r1 (18:58:52 → 18:59:28, ≈37 с) | 2697 деталей, сохранён; визуально найдены две белые снежные полосы на скатах |
| Правка снега и подготовка финального прогона r2 | запуск 19:00:13.404; подготовка от старта — **243.6 с** |
| Финальный живой прогон r2 | завершён **19:00:50**; около 37 с (smoke, геометрия, слои, материалы, текстуры, сохранение, 4 рендера) |
| Геометрическая проверка | `geometry_check.py --profile winter-pavilion --phases roof,walls,openings`: **7 PASS / 0 FAIL / 1 SKIP** |
| Визуальная приёмка рендеров | reference-view, bbq, roof, hero — просмотрены; снежные полосы отсутствуют, стекло прозрачное, остальное непрозрачное |
| Оформление отчёта, README, коммит и публикация | после 19:00:50 (см. git-историю) |

## Финальный прогон r2

- **Каталог:** `C:/skwork/final-pavilion-2026-12-31-r2`.
- **Результат:** 2693/2693 деталей, 23 батча, 2864 внутренних вызова, `errors: []`, `smoke.ok: true`, `save.ok: true` (`modified: false`), `.skp` — 2 434 808 байт.
- **Геометрия:** **9.350 с**, **3.47 мс/деталь**. Фазы: site 0.430 / trees 0.299 / pavilion 0.291 / roof 0.589 / bbq 7.740 с.
- **Рендеры:** reference-view 3.382 с, hero 2.018 с, bbq 3.516 с, roof 1.928 с; все `ok: true`; `MaterialTransparency: true`, `ModelTransparency: false`.
- **Булевы вырезы кровли:** 2 каттера (510 × 510 и 320 × 320 мм), **8 операций `boolean_operation(difference)`**.
- **Слои:** 29 логических слоёв + `Layer0`, назначены все 2693 группы, `missing: []`.

## Что улучшено в итоговой модели

1. **Монолитный фундамент:** единый каменный массив `Pavilion_Plinth__monolith` 7200 × 5000 × 450 мм; убраны 4 перекрывающиеся полосы и 4 отдельные подушки. Стойки опираются непосредственно на монолит.
2. **Кладка без растворного сердечника:** новая функция `add_brick_wall` строит кирпичи 250 × 120 × 65 мм и отдельные растворные швы `BBQ_Mortar__joint__…`; вертикальные швы заполняют 10-мм зазоры между кирпичами, горизонтальные — 10-мм постельные швы между рядами; раствор утоплен на 2 мм от лица и не пересекает кирпичи. Проёмы и ниши вырезают и кирпичи, и швы.
3. **Оклады дымоходов по уклону кровли:** плоские горизонтальные оклады заменены на наклонные полосы `Roof_Flashing__apron` с поворотом `180° − 26°` (как у скатов); полосы огибают трубы по наружному габариту (510 и 320 мм) и лежат на поверхности покрытия.
4. **Вырезы кровли:** сохранены реальные булевы вырезы в `Roof_Finish`, `Roof_Lathing`, `Roof_Rafters`; оклады установлены после вырезов.
5. **Снег:** удалены две белые полосы-заплатки на скатах; оставлены снег у карниза и на коньке.
6. **Текстуры:** процедурная библиотека `texture_library.py` (кирпич, раствор, дерево, дранка, камень, металл, снег, хвоя, кора, вода/лёд и др.), все группы текстурированы.
7. **Ландшафт:** снежный участок 30 × 27 м, 17 заснеженных елей, тропинка из плит, валуны, фонари, сугробы; павильон с панорамным остеклением, мебелью, светильниками и мангальной печью с топками, арками, дровницами, брёвнами, решётками и дымоходами.

## Проверки

- `--dry-run`: `ok: true`, 2693 детали, 0 ошибок.
- Живой прогон: `parts_created == parts_planned == 2693`, `errors: []`, `save.ok: true`.
- `geometry_check.py`: **7 passed, 0 failed, 1 skipped** (openings — демо-профиль).
- `kb.py check`: 10 тем, AGENTS 43 строки; `knowledge_sync --check`: OK; `preflight`: 5/5; `pytest`: 354 passed, 1 skipped.

## Визуализация

![Референсное фото зимнего павильона](../benchmarks/winter-pavilion/reference-winter-pavilion.jpg)

![Итоговая модель с ракурса референса](../benchmarks/winter-pavilion/winter-pavilion-reference-view.jpg)

![Мангальная печь и интерьер](../benchmarks/winter-pavilion/winter-pavilion-bbq.jpg)

![Кровля, дымоходы и оклады](../benchmarks/winter-pavilion/winter-pavilion-roof.jpg)

## Файлы

- Модель: [winter-pavilion-max.skp (в архиве)](https://github.com/MagixNvrsk/magix-sketchup-mcp/releases/download/v0.25.0/benchmarks-archive-2027-01-02.zip)
- Рендеры: [`reference-view`](../benchmarks/winter-pavilion/winter-pavilion-reference-view.jpg), [`hero`](../benchmarks/winter-pavilion/winter-pavilion-hero.jpg), [`bbq`](../benchmarks/winter-pavilion/winter-pavilion-bbq.jpg), [`roof`](../benchmarks/winter-pavilion/winter-pavilion-roof.jpg)
- Данные прогона: [`benchmarks/winter-pavilion/results.json`](../benchmarks/winter-pavilion/results.json)
- Генератор: [`scripts/bench_winter_pavilion.py`](../scripts/bench_winter_pavilion.py), валидатор: [`scripts/geometry_check.py`](../scripts/geometry_check.py)
