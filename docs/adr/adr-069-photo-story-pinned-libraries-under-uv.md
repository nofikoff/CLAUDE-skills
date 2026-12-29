# ADR-069: /photo-story runs pinned libraries under uv

- **Affects:** skills/photo-story/scripts/photo.py · skills/photo-story/scripts/requirements.txt
- **Related:** [ADR-012](adr-012-skill-scripts-run-on-system-python-3-9.md)

## Context

`/photo-story` собирает ролик и файлы для печати из папки фотографий. Ему нужны NumPy, OpenCV и Pillow, а по ADR-012 скрипты скиллов работают на системном Python 3.9 без установленных библиотек.

## Decision

`photo.py` запускается на Python 3.9 и перезапускает себя через `uv run` с точными версиями из `requirements.txt`; лица, серии и резкость считает Apple Vision из `scan.swift`, который компилируется в `~/Library/Caches/photo-story`.

## Consequences

- Positive: в репозитории и в папках с фотографиями нет окружения Python; `catalog.py` и `film.py` остаются на стандартной библиотеке и проверяются на 3.9.
- Negative: скилл работает только на macOS, требует `uv`, `ffmpeg` и Xcode Command Line Tools, а первый запуск скачивает библиотеки.
- **Rejected: venv внутри скилла или папки с фотографиями.** Он ломается при обновлении Python из Homebrew, а в папке с фотографиями его копия остаётся после каждого ролика.
- **Rejected: CLIP или другая модель эстетики на PyTorch.** Оценка только отсеивает дубли и смаз, выбирает Claude глазами. На съёмке из 682 кадров лучший семейный кадр не вошёл в отобранные по оценке, и точнее модель этого шага не отменит.
