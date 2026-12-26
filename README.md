# HEIMDALL

Автономная офлайн-система поддержки принятия решений (СППР) для неразрушающего контроля сварных соединений:
- **ВИК (VT):** визуально-измерительный контроль (`modules/vik/`)
- **РК (RT):** радиографический контроль (`modules/rk/`)
- **УЗК (UT):** автоматизированный ультразвуковой контроль PAUT / TOFD (`modules/uzk/`)

## Документация и дизайн
- Системная архитектура и аудит ТЗ: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- Отчёт EDA Приоритета 1 РК: [RK_priority_1_report/priority_1_report/EDA_PRIORITY_1.md](RK_priority_1_report/priority_1_report/EDA_PRIORITY_1.md)
- [Семь экранов сценария РК](heimdall-screens/heimdall-screens) · [Рабочий экран анализа](heimdall-screens/heimdall-screens/00-analysis.png) · [Промпты генерации](heimdall-screens/heimdall-screens/generation-prompts.txt)

## Запуск интерфейса на macOS и Windows

Для отдельного окна установите Python 3.11 или новее и зависимости интерфейса.

**macOS**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[desktop]"
.venv/bin/python -m apps.ui
```

**Windows**

```powershell
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[desktop]"
.venv\Scripts\python.exe -m apps.ui
```

Оконный режим использует WKWebView на macOS и [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) на Windows. После установки зависимости интернет для работы интерфейса не нужен.

Для запуска в системном браузере без оконной зависимости выполните `python -m apps.ui --browser`. Режим `--no-browser` запускает только сервер на `http://127.0.0.1:8765`. Порт можно изменить через `--port`.

Демо открывается на экране «Исследования». Встроенный снимок **0427** позволяет пройти ручную проверку участка и сформировать заключение. Для демонстрации пути от импорта добавьте к команде запуска флаг `--demo-analysis` и загрузите [подготовленную радиограмму](apps/ui/static/assets/demo-radiograph.png) через «Добавить снимки». Дождитесь обработки, подтвердите качество в рамках демонстрации, проверьте непровар и откройте заключение.

Файл обрабатывает локальный движок РК. Демонстрационный адаптер возвращает заранее заданную разметку только для подготовленного снимка. Для других снимков доступны просмотр и входной аудит качества. Результаты демонстрации нельзя использовать для производственного контроля. Превью загруженных снимков хранится в локальном каталоге HEIMDALL, а решения и заключения — в профиле окна или браузера. Для DICOM дополнительно нужен пакет `pydicom`.

## Быстрый старт (Python 3.11+)
```bash
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[all]"
pytest
```
