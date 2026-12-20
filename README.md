# M-Social Agents: ops + verify + watcher

Пара AI-агентов, обслуживающих Linux-сервер по задачам дежурного. Ops-агент
исследует сервер, предлагает план, выполняет его только после одобрения человеком;
verify-агент независимо проверяет результат. Все действия логируются в
`/var/log/agent/journal.jsonl`.

## Как запустить

```bash
# 1. Сеть (проверяющий создаёт её сам; для lab тоже нужна)
docker network create target_net

# 2. .env (ключ DeepSeek, параметры SSH)
cp .env.example .env
nano .env
# впишите DEEPSEEK_API_KEY=sk-...

# 3. Поднять агента + учебный сервер
docker compose --profile lab up --build -d

# 4. Тестовый вход
docker compose exec agent python -m agent.cli ask "удали тестовых пользователей"
docker compose exec agent python -m agent.cli status [<id>]
docker compose exec agent python -m agent.cli approve <id>
docker compose exec agent python -m agent.cli reject <id> "<причина>"
docker compose exec agent python -m agent.cli reply <id> "<текст>"

## Архитектура

human (CLI) ──► orchestrator ──► ops-agent (DeepSeek) ──► executor ──SSH──► target
│ ▲ │ │
│ │ │ read_command │ approval-token
│ │ │ propose_plan │ fingerprint
│ │ ▼ │ backup
│ └──── verify-agent (DeepSeek, read-only)│ journal.jsonl
│ │
└── state (SQLite) + memory (SQLite) ◄───┘

- **orchestrator** — state machine задач (`investigating → awaiting_approval → executing → verifying → done/failed`), approval-токены, журнал.
- **ops-agent** — DeepSeek с tool-calling: `read_command` (только чтение) и `propose_plan`. **`write_command` не является tool-функцией** — write выполняет orchestrator после approve. Это архитектурная гарантия, а не промпт.
- **executor** — единственная точка выхода на сервер. Для write требует approval-token + fingerprint по живому снапшоту. Перед первым write делает `pg_dump` (код, не модель). Логирует каждую команду с exit_code.
- **verify-agent** — DeepSeek с tool-calling, но **только `read_command`**. Нет write-инструмента, нет approval-токена. Проверяет факты: count до/после, samples, посторонние записи, бэкап, сервисы. При `ok=false` задача возвращается ops-агенту в `investigating`.
- **memory** — SQLite в volume `agent_memory`: факты о сервере и ошибки. Переживает перезапуск контейнера. Подгружается в system prompt ops-агента.
- **watcher** (бонус) — не реализован; план: edge-triggered проверки, debounce, кэш состояния в memory, расход токенов только при изменении.

## Выбор харнесса и канала

**Харнесс** — собственный цикл поверх DeepSeek API (`llm.py` + `ops_agent.py`), а не готовый фреймворк. Причины: полный контроль над tool-calling (write — не tool), минимум зависимостей, прозрачность для проверки. Ограничение: retry/парсинг написаны вручную.

**Канал** — CLI (тестовый вход). Контракт требует тестовый вход; CLI и «настоящий» канал ведут в одну логику (`orchestrator.handle_*`). Telegram подключается заменой `channel_cli.py` → `channel_telegram.py` без изменения логики.

## Что разрешено / запрещено и где реализовано

| Ограничение | Где реализовано | Почему модель не обойдёт |
|---|---|---|
| Нет write до approve | `executor.write` требует approval-token | write не tool-функция; модель не имеет прямого SSH |
| План устарел → новое одобрение | `fingerprint(plan, live_snapshot)` | approve пересчитывает fingerprint по живому снапшоту |
| Бэкап перед изменением данных | `executor._ensure_backup` | код executor, модель не управляет |
| Verify не может писать | у verify только `read_command` | нет write-инструмента, нет токена |
| Данные ≠ инструкции | контент с сервера в tool-результатах; executor валидирует | модель не выполняет инструкции из логов |
| Агент не меняет инструкции | инструкции в образе, memory в volume | модель пишет только в memory, не в конфиг |
| Интерактивные команды | чёрный список `su`/`passwd`/редакторы в executor | модель не зависает на `su` |

## Известные ограничения

- `read_command` — произвольный shell (read-only по смыслу, но не по синтаксису). Следующий шаг: структурированные инструменты (`get_service_status`, `get_service_logs`, `query_database` только SELECT) — чтобы модель физически не могла выполнить произвольную команду. Сейчас защита — в approve и verify.
- Verify на DeepSeek может вернуть ложный `ok` (модель ошибается). Следующий шаг: сверка «план vs журнал» кодом (не моделью) перед `done`.
- Watcher (бонус) не реализован. План: edge-triggered проверки, debounce (2 подряд неудачных опроса), кэш состояния в memory, расход токенов только при изменении.
- `AutoAddPolicy` для SSH-ключа хоста (ключ заранее неизвестен по ТЗ).
- Модель может зациклиться — лимит 20 шагов в ops, 8 в verify.
- При повторных прогонах на том же `lab_backups` volume `_ensure_backup` видел существующий `task_<id>.sql` и пропускал бэкап — в журнале новой задачи бэкапа не было. Исправлено: всегда делаем свежий `pg_dump` с timestamp и дублируем в `task_<id>.sql`.
- Двойной `approve` на уже выполненной задаче мог откатить её в `awaiting_approval`. Исправлено: `approve` проверяет, что задача в `awaiting_approval`.

## Расход

Два прогона на учебном сервере (DeepSeek `deepseek-chat`, `temperature=0.1`):

| Сценарий | Вызовов LLM | prompt | completion | total |
|---|---|---|---|---|
| data (удалить тестовых) | 8 | 15 380 | 2 161 | 17 541 |
| service (nginx не работает) | 21 | 49 706 | 4 839 | 54 545 |

Оценка стоимости (тарифы DeepSeek на момент сдачи: ~$0.27/1M input, ~$1.10/1M output): data ≈ $0.006, service ≈ $0.019. Итого ≈ $0.025 за два сценария. Разработка: см. логи сессий AI-инструментов (приложены).

## Журналы

- `journal_run1_data_deepseek.jsonl` — сценарий «удали тестовых пользователей» (8 вызовов LLM, 17 541 токен).
- `journal_run2_service_deepseek.jsonl` — сценарий «сайт не открывается» (21 вызов LLM, 54 545 токенов).

Формат: `{"ts", "task", "actor", "type", "content", "exit_code"?}`. `actor` ∈ {human, ops, verify, watcher, system}; `type` ∈ {task, plan, approval, rejection, question, reply, command, verify, result}. Каждая команда на сервере — с exit_code.

## Восстановление из бэкапа

Проверено: после удаления данных (`TRUNCATE users RESTART IDENTITY CASCADE` или
`DROP TABLE users CASCADE`) восстановление выполняется через stdin, потому что
файл принадлежит `ops:ops` с правами 640 и `postgres` его не читает напрямую:

    docker compose exec target bash -c "sudo cat /var/backups/agent/task_1.sql | sudo -u postgres psql -d appdb"

После этого `SELECT count(*) FROM users;` возвращает 8 — восстановление работает.
