"""Build a static web page listing the synced agenda items and documents.

Usage: python site/build_site.py [path/to/sync.db]

Writes site/public/index.html. The page shows item titles, document names and
when each document was first saved. It contains no Drive links or credentials.
"""
import sqlite3
import sys
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
DEFAULT_DB = HERE.parent / "sync.db"
OUT = HERE / "public" / "index.html"
LOCAL = ZoneInfo("Europe/Belgrade")
REPO = "https://github.com/pythonpetar-cloud/ParliamentDriveSync"


def local_date(value: str) -> str:
    moment = datetime.fromisoformat(value).replace(tzinfo=timezone.utc)
    return moment.astimezone(LOCAL).strftime("%d.%m.%Y.")


def load(db_path: Path):
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    assemblies = []
    for assembly_id, name in db.execute(
            "SELECT id, name FROM assemblies ORDER BY id DESC"):
        items = []
        for item_id, number, title in db.execute(
                "SELECT id, number, title FROM agenda_items"
                " WHERE assembly_id = ? ORDER BY number", (assembly_id,)):
            docs = db.execute(
                "SELECT filename, uploaded_at FROM documents"
                " WHERE agenda_item_id = ? ORDER BY filename", (item_id,)).fetchall()
            items.append((number, title, docs))
        assemblies.append((name, items))
    last = db.execute("SELECT max(uploaded_at) FROM documents").fetchone()[0]
    return assemblies, last


def render(assemblies, last) -> str:
    total_items = sum(len(items) for _, items in assemblies)
    total_docs = sum(len(docs) for _, items in assemblies for _, _, docs in items)
    built = datetime.now(LOCAL).strftime("%d.%m.%Y.")

    sections = []
    for name, items in assemblies:
        rows = []
        for number, title, docs in items:
            doc_rows = "".join(
                f'<li><span class="file">{escape(f)}</span>'
                f'<span class="date">{local_date(d)}</span></li>' for f, d in docs)
            docs_html = (f'<ul class="docs">{doc_rows}</ul>' if docs
                         else '<p class="none">Nema dokumenata.</p>')
            rows.append(
                f'<li class="item" lang="sr-Cyrl"><div class="head">'
                f'<span class="num">{number}.</span>'
                f'<h3>{escape(title)}</h3></div>{docs_html}</li>')
        sections.append(
            f'<section><h2 lang="sr-Cyrl">{escape(name)}</h2>'
            f'<ol class="items">{"".join(rows)}</ol></section>')

    return f"""<!doctype html>
<html lang="sr-Latn">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sednice Skupštine Grada Novog Sada – praćenje dokumenata</title>
<meta name="description" content="Spisak tačaka dnevnog reda i dokumenata sa sednica Skupštine Grada Novog Sada, koje automatski prati program otvorenog koda.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=Space+Grotesk:wght@500;700&display=swap" rel="stylesheet">
<style>
:root {{ --paper:#F4F1EA; --ink:#14213D; --muted:#3B4A63; --soft:#5B6577; --blue:#1D4ED8; --orange:#C2410C; --line:#E0DACB; }}
* {{ box-sizing: border-box; }}
body {{ margin:0; background:var(--paper); color:var(--ink); font-family:Inter, system-ui, sans-serif; line-height:1.5; }}
.wrap {{ max-width:960px; margin:0 auto; padding:48px 24px 72px; }}
.eyebrow {{ font-family:'Space Grotesk', sans-serif; font-weight:700; letter-spacing:.08em; text-transform:uppercase; color:var(--blue); font-size:.9rem; }}
h1 {{ font-family:'Space Grotesk', sans-serif; font-size:clamp(2rem, 5vw, 3.2rem); line-height:1.08; margin:.4em 0 .4em; letter-spacing:-.02em; }}
.lead {{ font-size:1.15rem; color:var(--muted); max-width:44rem; margin:0; }}
.stats {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(160px, 1fr)); gap:16px; margin:32px 0; }}
.stat {{ background:#fff; border-radius:16px; padding:20px; }}
.stat b {{ display:block; font-family:'Space Grotesk', sans-serif; font-size:2rem; line-height:1.1; }}
.stat span {{ color:var(--soft); font-size:.95rem; }}
.how {{ background:var(--ink); color:#F4F1EA; border-radius:20px; padding:24px 28px; margin-bottom:40px; }}
.how h2 {{ font-family:'Space Grotesk', sans-serif; margin:0 0 8px; font-size:1.3rem; }}
.how ol {{ margin:0; padding-left:1.2em; }}
.how a {{ color:#F2A15F; }}
label {{ display:block; font-weight:600; margin-bottom:6px; }}
input[type=search] {{ width:100%; font:inherit; padding:12px 14px; border:2px solid var(--line); border-radius:12px; background:#fff; color:var(--ink); }}
input[type=search]:focus {{ outline:3px solid #8FB0FF; border-color:var(--blue); }}
#count {{ color:var(--soft); margin:8px 0 0; }}
section h2 {{ font-family:'Space Grotesk', 'Inter', sans-serif; font-size:1.5rem; margin:32px 0 16px; }}
.items {{ list-style:none; padding:0; margin:0; display:flex; flex-direction:column; gap:12px; }}
.item {{ background:#fff; border-radius:16px; padding:18px 20px; }}
.head {{ display:flex; gap:12px; align-items:baseline; }}
.num {{ font-family:'Space Grotesk', sans-serif; font-weight:700; color:var(--blue); min-width:2.2em; }}
.item h3 {{ font-size:1.02rem; font-weight:600; margin:0; }}
.docs {{ list-style:none; margin:10px 0 0; padding:0 0 0 calc(2.2em + 12px); display:flex; flex-direction:column; gap:4px; }}
.docs li {{ display:flex; justify-content:space-between; gap:16px; font-size:.95rem; color:var(--muted); flex-wrap:wrap; }}
.file {{ overflow-wrap:anywhere; }}
.date {{ color:var(--soft); white-space:nowrap; }}
.none {{ margin:8px 0 0 calc(2.2em + 12px); color:var(--soft); font-size:.95rem; }}
footer {{ margin-top:48px; padding-top:20px; border-top:2px solid var(--line); color:var(--soft); font-size:.95rem; }}
footer a {{ color:var(--blue); }}
@media (max-width:600px) {{ .docs, .none {{ padding-left:0; margin-left:0; }} }}
</style>
</head>
<body>
<main class="wrap">
<div class="eyebrow">Novi Sad · Skupština Grada</div>
<h1>Dokumenti sa sednica Skupštine Grada Novog Sada</h1>
<p class="lead">Tačke dnevnog reda i dokumenti koje automatski prati mali program otvorenog koda, na jednom mestu.</p>

<div class="stats">
<div class="stat"><b>{len(assemblies)}</b><span>sednica</span></div>
<div class="stat"><b>{total_items}</b><span>tačaka dnevnog reda</span></div>
<div class="stat"><b>{total_docs}</b><span>dokumenata</span></div>
<div class="stat"><b>{local_date(last) if last else "–"}</b><span>poslednji novi dokument</span></div>
</div>

<div class="how">
<h2>Kako radi</h2>
<ol>
<li>Program svakog sata proverava portal Skupštine Grada.</li>
<li>Nove tačke i dokumente čuva na Google Drive-u, a grupa dobija kratak mejl.</li>
<li>Ova stranica je presek tih podataka od {built}</li>
</ol>
<p style="margin:12px 0 0">Kod je javan: <a href="{REPO}">{REPO.removeprefix("https://")}</a></p>
</div>

<label for="q">Pretraga po nazivu tačke ili dokumenta</label>
<input id="q" type="search" placeholder="npr. буџет, Program rada, odluka…" autocomplete="off">
<p id="count" aria-live="polite"></p>

{"".join(sections)}

<footer>
<p>Datum uz dokument je dan kada ga je program prvi put sačuvao, ne datum objave na portalu.</p>
<p>Ovo nije zvanična stranica Grada Novog Sada. Zvanični materijali su na portalu Skupštine Grada. Autor: Petar Holik · <a href="{REPO}">GitHub</a></p>
</footer>
</main>
<script>
const q = document.getElementById('q'), count = document.getElementById('count');
const items = [...document.querySelectorAll('.item')];
function filter() {{
  const term = q.value.trim().toLowerCase();
  let shown = 0;
  for (const el of items) {{
    const hit = !term || el.textContent.toLowerCase().includes(term);
    el.hidden = !hit; if (hit) shown++;
  }}
  count.textContent = term ? `Prikazano ${{shown}} od ${{items.length}} tačaka.` : '';
}}
q.addEventListener('input', filter);
</script>
</body>
</html>
"""


def main():
    db_path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_DB
    assemblies, last = load(db_path)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(render(assemblies, last), encoding="utf-8")
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
