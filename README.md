# claude-research-agent

> Multi-source research agent for **Claude Code**: an MCP server (arXiv, OpenAlex, GitHub,
> Hacker News, X/Grok) plus a `/research` skill that fans out over subtopics and writes a
> structured, citation-rich report in Markdown and a clean readable HTML.

Плагин для [Claude Code](https://claude.com/claude-code), который превращает его в
ресёрч-агента: ищет по научным базам, коду и соцсетям, проверяет и сводит источники в
**структурированный отчёт с кликабельными цитатами** (Markdown + HTML).

## Что внутри
- **MCP-сервер** (`server/`) с пятью тулами-источниками:
  | Тул | Источник | Ключ |
  |---|---|---|
  | `search_arxiv` | препринты ML/AI (arXiv) | — |
  | `search_openalex` | научные работы + цитирования (OpenAlex, все дисциплины) | — |
  | `search_github` | репозитории/код | опц. `GITHUB_TOKEN` или `gh auth token` |
  | `search_hackernews` | обсуждения tech-комьюнити | — |
  | `search_x` | посты X/Twitter через xAI Grok | `XAI_API_KEY` (платно) |
- **Скилл `/research`** (`skills/research/`): декомпозиция темы → fan-out по подтемам →
  синтез → отчёт с секциями и цитатами → генерация HTML из Markdown. Выбор объёма
  (небольшой/средний/большой/огромный) масштабирует ширину поиска.

Веб-поиск и написание отчёта делает сам Claude Code — этот плагин даёт источники и сценарий.

## Требования
- [Claude Code](https://claude.com/claude-code)
- [`uv`](https://docs.astral.sh/uv/) (менеджер Python-окружений) — MCP-сервер запускается через него
- (опционально) `gh` CLI — тогда GitHub-поиск авторизуется автоматически
- (опционально) ключ xAI с кредитами — для поиска по X

## Установка (как плагин)
```bash
git clone https://github.com/<you>/claude-research-agent
cd claude-research-agent
# зарегистрировать как локальный плагин в Claude Code:
claude plugin install ./claude-research-agent     # или добавить путь в маркетплейс-конфиг
```
После установки перезапусти `claude`, выполни `/mcp` — должен появиться сервер **research**
с 5 тулами, а `/research` — в списке скиллов.

> MCP-сервер при первом запуске сам поставит зависимости через `uv` (см. `server/pyproject.toml`).

## Ключи (опционально)
Скопируй `server/.env.example` → `server/.env` и заполни нужное:
- `XAI_API_KEY` — включает `search_x` (xAI Grok, платно; тариф **за вызов**, ~$0.2).
- `GITHUB_TOKEN` — поднимает лимиты GitHub (если нет `gh` CLI).
- `OPENALEX_EMAIL` — «вежливый пул» OpenAlex (необязательно).

Без единого ключа сразу работают **arXiv, OpenAlex, GitHub, Hacker News**.

## Использование
В чате Claude Code:
```
/research
```
или просто: «сделай глубокий ресёрч по теме X, отчёт с цитатами». Скилл спросит объём,
согласует режим (fan-out/инлайн), соберёт источники и сохранит `./research-reports/<тема>.md`
+ `.html` с кликабельными ссылками на каждый источник (включая прямые ссылки на посты X).

## Стоимость
Бесплатно всё, кроме X. `search_x` тарифицируется **за вызов** (не за число постов),
поэтому скилл собирает X отдельной «волной»: 1–3 широких вызова на отчёт (~$0.2–0.7).

## Безопасность
`.env` с ключами **в git не коммитится** (см. `.gitignore`). Не публикуй свои ключи.

## Лицензия
MIT — см. [LICENSE](LICENSE).
