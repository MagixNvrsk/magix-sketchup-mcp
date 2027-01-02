# Артефакты бенчмарков

Тяжёлые исходники бенчмарков (`.skp`, исходные PNG и текстуры, полные наборы рендеров) вынесены из текущего дерева репозитория в архив:

**[benchmarks-archive-2027-01-02.zip](https://github.com/MagixNvrsk/magix-sketchup-mcp/releases/download/v0.25.0/benchmarks-archive-2027-01-02.zip)** (39,7 МиБ)

В репозитории оставлены:

- облегчённые JPEG-превью (ширина до 1400 px), используемые в README и отчётах;
- `results.json` прогонов;
- генераторы в `scripts/bench_*.py` и отчёты в `docs/`.

Прежние версии файлов остаются в истории Git; для лёгкого клона используйте `git clone --depth 1` или `--filter=blob:none --sparse` без `benchmarks/`.
