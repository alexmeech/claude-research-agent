"""Конвертер Markdown-отчёта в самодостаточный читаемый HTML.

Запуск (без установки зависимостей, через uv):
    uv run --with markdown --with pymdown-extensions md_to_html.py report.md report.html

Делает упор на читабельность: узкая колонка, крупная типографика, авто-оглавление,
сноски-цитаты, аккуратные таблицы/код, светлая+тёмная тема. Никакого JS-фреймворка.
"""

import sys
import re
from pathlib import Path

import markdown


CSS = """
:root {
  --fg: #1a1a1a; --muted: #5c6370; --bg: #ffffff; --soft: #f6f7f9;
  --border: #e5e7eb; --accent: #2563eb; --accent-soft: #eff4ff; --code: #0f172a;
}
@media (prefers-color-scheme: dark) {
  :root {
    --fg: #e6e6e6; --muted: #9aa3b2; --bg: #0f1115; --soft: #171a21;
    --border: #262b36; --accent: #6ea8fe; --accent-soft: #16202e; --code: #cbd5e1;
  }
}
* { box-sizing: border-box; }
html { scroll-behavior: smooth; }
body {
  margin: 0; background: var(--bg); color: var(--fg);
  font: 18px/1.7 -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  -webkit-font-smoothing: antialiased;
}
main { max-width: 760px; margin: 0 auto; padding: 64px 24px 120px; }
h1 { font-size: 2.1rem; line-height: 1.2; margin: 0 0 .3em; letter-spacing: -.02em; }
h2 { font-size: 1.5rem; margin: 2.2em 0 .6em; padding-top: .4em; letter-spacing: -.01em;
     border-top: 1px solid var(--border); }
h3 { font-size: 1.2rem; margin: 1.6em 0 .5em; }
h2, h3 { scroll-margin-top: 24px; }
p { margin: 0 0 1.1em; }
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
strong { font-weight: 650; }
ul, ol { margin: 0 0 1.1em; padding-left: 1.4em; }
li { margin: .3em 0; }
blockquote {
  margin: 1.4em 0; padding: .6em 1.1em; border-left: 3px solid var(--accent);
  background: var(--accent-soft); border-radius: 0 8px 8px 0; color: var(--fg);
}
blockquote p:last-child { margin: 0; }
code {
  font: .88em "SF Mono", "Cascadia Code", Consolas, monospace;
  background: var(--soft); padding: .15em .4em; border-radius: 5px; color: var(--code);
}
pre { background: var(--soft); border: 1px solid var(--border); border-radius: 10px;
      padding: 16px 18px; overflow-x: auto; }
pre code { background: none; padding: 0; }
table { width: 100%; border-collapse: collapse; margin: 1.4em 0; font-size: .94rem; }
th, td { text-align: left; padding: 9px 12px; border-bottom: 1px solid var(--border); }
th { background: var(--soft); font-weight: 600; }
hr { border: none; border-top: 1px solid var(--border); margin: 2.4em 0; }
img { max-width: 100%; border-radius: 8px; }

/* мета-шапка */
.meta { color: var(--muted); font-size: .92rem; margin: 0 0 2.4em;
        padding-bottom: 1.4em; border-bottom: 1px solid var(--border); }
.meta span + span::before { content: "·"; margin: 0 .6em; }

/* оглавление (генерит расширение toc) */
.toc { background: var(--soft); border: 1px solid var(--border); border-radius: 12px;
       padding: 14px 20px; margin: 0 0 2.4em; font-size: .95rem; }
.toc > ul { margin: 0; padding-left: 1.1em; }
.toc ul ul { padding-left: 1.1em; }
.toc a { color: var(--fg); }
.toc::before { content: "Содержание"; display: block; font-weight: 650;
               font-size: .8rem; text-transform: uppercase; letter-spacing: .08em;
               color: var(--muted); margin-bottom: .6em; }

/* сноски-цитаты */
.footnote { font-size: .9rem; color: var(--muted); }
.footnote ol { padding-left: 1.4em; }
sup a { font-size: .75em; padding: 0 .15em; }

@media (max-width: 600px) {
  body { font-size: 17px; } main { padding: 40px 18px 90px; } h1 { font-size: 1.7rem; }
}
"""

HTML = """<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>{css}</style>
</head>
<body>
<main>
{body}
</main>
</body>
</html>
"""


def main() -> int:
    if len(sys.argv) < 3:
        print("usage: md_to_html.py <input.md> <output.html>", file=sys.stderr)
        return 2
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    text = src.read_text(encoding="utf-8")

    md = markdown.Markdown(
        extensions=[
            "extra", "toc", "sane_lists", "smarty", "footnotes", "tables",
            "pymdownx.magiclink",  # делает «голые» URL кликабельными ссылками
        ],
        extension_configs={
            "toc": {"permalink": False, "toc_depth": "2-3"},
            "pymdownx.magiclink": {"hide_protocol": False},
        },
    )
    body = md.convert(text)

    m = re.search(r"<h1[^>]*>(.*?)</h1>", body, re.S)
    title = re.sub(r"<[^>]+>", "", m.group(1)).strip() if m else src.stem

    dst.write_text(HTML.format(title=title, css=CSS, body=body), encoding="utf-8")
    print(f"HTML: {dst}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
