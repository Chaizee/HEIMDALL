# HEIMDALL

Автономная офлайн-система поддержки принятия решений (СППР) для неразрушающего контроля сварных соединений:
- **ВИК (VT):** визуально-измерительный контроль (`modules/vik/`)
- **РК (RT):** радиографический контроль (`modules/rk/`)
- **УЗК (UT):** автоматизированный ультразвуковой контроль PAUT / TOFD (`modules/uzk/`)

## Документация и дизайн
- Системная архитектура и аудит ТЗ: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- Отчёт EDA Приоритета 1 РК: [RK_priority_1_report/priority_1_report/EDA_PRIORITY_1.md](RK_priority_1_report/priority_1_report/EDA_PRIORITY_1.md)
- Макеты интерфейса: [heimdall-screens/heimdall-screens/generation-prompts.txt](heimdall-screens/heimdall-screens/generation-prompts.txt)

## Быстрый старт (Python 3.11+)
```bash
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[all]"
pytest
```
