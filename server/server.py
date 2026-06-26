"""Research MCP server — источники для ресёрч-агента в Claude Code.

Тулы (read-only, безопасны для параллельного вызова):
  - search_arxiv      : препринты по ML/AI (бесплатно, без ключа)
  - search_openalex   : научные работы + цитирования (бесплатно, без ключа)
  - search_github     : репозитории/код (без ключа; GITHUB_TOKEN поднимает лимиты)
  - search_hackernews : обсуждения комьюнити с HN (бесплатно, без ключа)
  - search_x          : посты X/Twitter через xAI Agent Tools API (нужен XAI_API_KEY)

Web-поиск и синтез отчёта делает сам Claude Code (хост), здесь только источники.
Каждый тул возвращает нормализованный список SourceItem или {"error": ...},
чтобы упавший источник не ронял весь ресёрч.
"""

import os
import re
import asyncio
import subprocess

import httpx
import feedparser
from dotenv import load_dotenv
from fastmcp import FastMCP

load_dotenv()

mcp = FastMCP("research")

MAX_CAP = 50  # жёсткий потолок, чтобы сторонние API не выжрали бюджет
TIMEOUT = httpx.Timeout(30.0)
UA = {"User-Agent": "research-mcp/0.1 (Claude Code research agent)"}


def _clip(n: int) -> int:
    return max(1, min(int(n), MAX_CAP))


def _short(text: str, limit: int = 600) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


# --------------------------------------------------------------------------- #
# arXiv — основной источник по ML/AI. Atom API, ключ не нужен.
# --------------------------------------------------------------------------- #
@mcp.tool
async def search_arxiv(
    query: str,
    max_results: int = 10,
    category: str | None = "cs.AI",
    sort_by: str = "relevance",
) -> list[dict] | dict:
    """Поиск препринтов на arXiv.

    query: поисковый запрос (по всем полям).
    category: фильтр по категории, напр. cs.AI, cs.LG, cs.CL, stat.ML. None = без фильтра.
    sort_by: 'relevance' | 'lastUpdatedDate' | 'submittedDate'.
    """
    n = _clip(max_results)
    search = f"all:{query}"
    if category:
        search = f"({search}) AND cat:{category}"
    params = {
        "search_query": search,
        "start": 0,
        "max_results": n,
        "sortBy": sort_by,
        "sortOrder": "descending",
    }
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True, headers=UA) as client:
            r = await client.get("https://export.arxiv.org/api/query", params=params)
            r.raise_for_status()
        feed = feedparser.parse(r.text)
    except Exception as e:  # noqa: BLE001 — граница с внешним API
        return {"error": f"arxiv: {e}"}

    items = []
    for e in feed.entries:
        items.append(
            {
                "id": e.get("id", ""),
                "type": "paper",
                "source": "arxiv",
                "title": _short(e.get("title", ""), 300),
                "authors": [a.get("name", "") for a in e.get("authors", [])],
                "date": e.get("published", "")[:10],
                "url": e.get("link", ""),
                "summary": _short(e.get("summary", "")),
                "metrics": {"categories": [t.get("term") for t in e.get("tags", [])]},
            }
        )
    return items


# --------------------------------------------------------------------------- #
# OpenAlex — открытый каталог 240M+ работ: цитирования, авторы, площадки.
# Бесплатно, без ключа, не на CloudFront (нет гео-блока как у Semantic Scholar).
# --------------------------------------------------------------------------- #
def _deinvert_abstract(inv: dict | None) -> str:
    """OpenAlex отдаёт абстракт инвертированным индексом {слово: [позиции]}."""
    if not inv:
        return ""
    positions: list[tuple[int, str]] = []
    for word, idxs in inv.items():
        for i in idxs:
            positions.append((i, word))
    positions.sort()
    return " ".join(w for _, w in positions)


@mcp.tool
async def search_openalex(
    query: str,
    max_results: int = 10,
    year_from: int | None = None,
) -> list[dict] | dict:
    """Поиск научных работ в OpenAlex (релевантность + цитирования).

    year_from: нижняя граница года публикации (включительно).
    Замена Semantic Scholar — то же покрытие по ML/AI, но без ключа и гео-блока.
    Площадку (NeurIPS/ICML и т.п.) не фильтруем: эти работы в OpenAlex обычно
    лежат как arXiv-препринты, поэтому фильтр по venue давал бы пустой результат.
    """
    n = _clip(max_results)
    filters = []
    if year_from:
        filters.append(f"from_publication_date:{year_from}-01-01")
    params: dict = {
        "search": query,
        "per-page": n,
        "sort": "relevance_score:desc",
    }
    if filters:
        params["filter"] = ",".join(filters)
    email = os.getenv("OPENALEX_EMAIL")  # polite pool — выше приоритет, опционально
    if email:
        params["mailto"] = email

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True, headers=UA) as client:
            for attempt in range(3):  # мягкий backoff на временные 429/5xx
                r = await client.get("https://api.openalex.org/works", params=params)
                if r.status_code in (429, 500, 502, 503) and attempt < 2:
                    await asyncio.sleep(1.5 * (attempt + 1))
                    continue
                break
            r.raise_for_status()
            data = r.json()
    except Exception as e:  # noqa: BLE001
        return {"error": f"openalex: {e}"}

    items = []
    for w in data.get("results", []) or []:
        src = (w.get("primary_location") or {}).get("source") or {}
        venue_name = src.get("display_name") or ""
        ids = w.get("ids") or {}
        items.append(
            {
                "id": w.get("id", ""),
                "type": "paper",
                "source": "openalex",
                "title": _short(w.get("title", "") or "", 300),
                "authors": [
                    (a.get("author") or {}).get("display_name", "")
                    for a in (w.get("authorships") or [])
                ],
                "date": w.get("publication_date") or str(w.get("publication_year") or ""),
                "url": w.get("doi") or ids.get("openalex") or w.get("id", ""),
                "summary": _short(_deinvert_abstract(w.get("abstract_inverted_index"))),
                "metrics": {
                    "citationCount": w.get("cited_by_count"),
                    "venue": venue_name or None,
                    "doi": w.get("doi"),
                },
            }
        )
    return items


# --------------------------------------------------------------------------- #
# GitHub — поиск репозиториев/кода. Без токена лимит ~10 запросов/мин,
# с токеном до 5000/час. Токен: из GITHUB_TOKEN или фолбэком из `gh auth token`.
# --------------------------------------------------------------------------- #
_GH_TOKEN_CACHE: str | None = None  # кеш на время жизни процесса; "" = пробовали, нет


def _github_token() -> str | None:
    """GITHUB_TOKEN из env, иначе токен залогиненного gh CLI (если установлен)."""
    global _GH_TOKEN_CACHE
    env = os.getenv("GITHUB_TOKEN")
    if env:
        return env
    if _GH_TOKEN_CACHE is None:
        try:
            out = subprocess.run(
                ["gh", "auth", "token"], capture_output=True, text=True, timeout=5
            )
            _GH_TOKEN_CACHE = out.stdout.strip() if out.returncode == 0 else ""
        except Exception:  # noqa: BLE001 — gh может быть не установлен
            _GH_TOKEN_CACHE = ""
    return _GH_TOKEN_CACHE or None


@mcp.tool
async def search_github(
    query: str,
    max_results: int = 10,
    sort: str = "stars",
) -> list[dict] | dict:
    """Поиск репозиториев на GitHub (код, реализации, инструменты).

    sort: 'stars' (по популярности) | 'updated' (по свежести) | 'forks'.
    Для свежих проектов добавляй в query квалификаторы, напр. 'pushed:>2024-06-01'.
    """
    n = _clip(max_results)
    params = {"q": query, "sort": sort, "order": "desc", "per_page": n}
    headers = dict(UA)
    headers["Accept"] = "application/vnd.github+json"
    token = _github_token()
    if token:
        headers["Authorization"] = f"Bearer {token}"

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True) as client:
            r = await client.get(
                "https://api.github.com/search/repositories", params=params, headers=headers
            )
            r.raise_for_status()
            data = r.json()
    except Exception as e:  # noqa: BLE001
        return {"error": f"github: {e}"}

    items = []
    for repo in data.get("items", []) or []:
        items.append(
            {
                "id": str(repo.get("id", "")),
                "type": "repo",
                "source": "github",
                "title": repo.get("full_name", ""),
                "authors": [(repo.get("owner") or {}).get("login", "")],
                "date": (repo.get("pushed_at") or "")[:10],
                "url": repo.get("html_url", ""),
                "summary": _short(repo.get("description") or ""),
                "metrics": {
                    "stars": repo.get("stargazers_count"),
                    "forks": repo.get("forks_count"),
                    "language": repo.get("language"),
                    "topics": repo.get("topics") or [],
                },
            }
        )
    return items


# --------------------------------------------------------------------------- #
# Hacker News — обсуждения комьюнити через Algolia Search API (бесплатно, без ключа).
# --------------------------------------------------------------------------- #
@mcp.tool
async def search_hackernews(
    query: str,
    max_results: int = 10,
    by_date: bool = False,
) -> list[dict] | dict:
    """Поиск историй/обсуждений на Hacker News (голос tech-комьюнити).

    by_date: False — по релевантности (популярные), True — самые свежие.
    Возвращает заголовок, очки, число комментариев, ссылку и пермалинк обсуждения.
    """
    n = _clip(max_results)
    endpoint = "search_by_date" if by_date else "search"
    params = {"query": query, "tags": "story", "hitsPerPage": n}

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True, headers=UA) as client:
            r = await client.get(f"https://hn.algolia.com/api/v1/{endpoint}", params=params)
            r.raise_for_status()
            data = r.json()
    except Exception as e:  # noqa: BLE001
        return {"error": f"hackernews: {e}"}

    items = []
    for h in data.get("hits", []) or []:
        oid = h.get("objectID", "")
        hn_url = f"https://news.ycombinator.com/item?id={oid}"
        items.append(
            {
                "id": oid,
                "type": "discussion",
                "source": "hackernews",
                "title": _short(h.get("title") or h.get("story_title") or "", 300),
                "authors": [h.get("author", "")],
                "date": (h.get("created_at") or "")[:10],
                "url": h.get("url") or hn_url,  # внешняя ссылка или пермалинк HN
                "summary": _short(h.get("story_text") or ""),
                "metrics": {
                    "points": h.get("points"),
                    "comments": h.get("num_comments"),
                    "discussion": hn_url,
                },
            }
        )
    return items


# --------------------------------------------------------------------------- #
# X / Twitter через xAI Agent Tools API (server-side x_search).
# FEATURE_FLAG: x_grok — требует XAI_API_KEY с кредитами на аккаунте xAI.
# (Старый Live Search / search_parameters закрыт — теперь /v1/responses + tools.)
# --------------------------------------------------------------------------- #
def _extract_responses_text(data: dict) -> str:
    """Текст из ответа /v1/responses (поддержка разных форм output)."""
    if data.get("output_text"):
        return data["output_text"]
    parts: list[str] = []
    for item in data.get("output", []) or []:
        for c in item.get("content", []) or []:
            if c.get("type") in ("output_text", "text") and c.get("text"):
                parts.append(c["text"])
    return "\n".join(parts)


@mcp.tool
async def search_x(query: str, max_results: int = 15) -> dict:
    """Поиск постов в X/Twitter через xAI Grok (Agent Tools API, x_search).

    Возвращает синтез Grok по теме + список источников (citations с url постов).
    max_results — ориентир, сколько постов учесть (Grok сам решает охват поиска).
    Нужен XAI_API_KEY в .env и кредиты на аккаунте xAI.
    """
    key = os.getenv("XAI_API_KEY")
    if not key:
        return {"error": "XAI_API_KEY не задан — добавь ключ xAI в .env, чтобы включить поиск по X"}

    n = _clip(max_results)
    body = {
        "model": os.getenv("XAI_MODEL", "grok-4.3"),
        "input": [
            {
                "role": "system",
                "content": "Ты ассистент-ресёрчер. Через поиск по X найди релевантные посты "
                f"по запросу пользователя (учитывай до {n} постов), кратко суммируй ключевые "
                "мнения и факты, указывай авторов. Опирайся только на найденные посты.",
            },
            {"role": "user", "content": query},
        ],
        "tools": [{"type": "x_search"}],
        "stream": False,
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(90.0)) as client:
            r = await client.post(
                "https://api.x.ai/v1/responses",
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json=body,
            )
            r.raise_for_status()
            data = r.json()
    except Exception as e:  # noqa: BLE001
        return {"error": f"x_grok: {e}"}

    summary = _extract_responses_text(data)
    # В Agent Tools API ссылки на посты вшиты в текст ([[n]](url)), отдельного
    # поля citations нет — вытащим уникальные URL из summary как fallback.
    citations = data.get("citations") or []
    if not citations and summary:
        seen, urls = set(), []
        for u in re.findall(r"https?://[^\s\)\]]+", summary):
            u = u.rstrip(".,)")
            if u not in seen:
                seen.add(u)
                urls.append(u)
        citations = urls
    return {
        "type": "tweet_digest",
        "source": "x_grok",
        "summary": summary,
        "citations": citations,
        "usage": data.get("usage", {}),
    }


if __name__ == "__main__":
    mcp.run()  # stdio transport для Claude Code
