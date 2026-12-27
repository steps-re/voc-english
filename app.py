"""VOC English - a reader over 416,954 translated pages of Company records.

The index is baked into the container: the corpus is a finished artefact, so
there is no database to run and the service scales to zero.
"""
import sqlite3, pathlib, re, html, os, json, threading, contextvars
from fastapi import FastAPI, Query, Request
from fastapi import Response
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse

DB = pathlib.Path(__file__).parent/"voc.sqlite"
# Served both standalone and mounted under history.stepsventures.com/voc, so every
# internal link is built from BASE. Hard-coded "/search" breaks under a prefix.
# The prefix is per-REQUEST, not per-deploy. Baking VOC_BASE in made every link on
# the standalone run.app URL 404, because they all pointed at /voc which only exists
# behind the hub's proxy. nginx sends X-Forwarded-Prefix; without it we serve at root.
BASE = os.environ.get("VOC_BASE", "").rstrip("/")
_prefix = contextvars.ContextVar("prefix", default="")

def u(path=""):
    b = _prefix.get()
    return f"{b}{path}" if path.startswith("/") else f"{b}/{path}"
NA = "https://www.nationaalarchief.nl/onderzoeken/archief/1.04.02/invnr/{inv}/file/{scan}"
app = FastAPI(title="VOC English", docs_url=None, redoc_url=None)

# One shared read-only connection, opened once. Opening a fresh handle to a 1.5 GB
# SQLite per request throws away the page cache every time, which is what made live
# searches take seconds while the same query ran in 200 ms locally.
_CONN = None

def db():
    global _CONN
    if _CONN is None:
        c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, check_same_thread=False)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA query_only=ON")
        c.execute("PRAGMA mmap_size=8589934592")   # let the OS page the file in
        c.execute("PRAGMA cache_size=-131072")     # 128 MB, not the 2 MB default
        c.execute("PRAGMA temp_store=MEMORY")
        c.execute("PRAGMA busy_timeout=5000")
        _CONN = c
    return _CONN


@app.on_event("startup")
def _warm():
    """Pull the whole index into the page cache at boot, in one sequential read.

    Queries that take 0.2 s locally took 23 s on Cloud Run: the container filesystem
    is slow for the RANDOM reads FTS does, and with the DB larger than the instance
    had spare RAM nothing stayed cached. Reading the file start-to-finish once is
    fast (sequential) and makes every later random read a memory hit, so the first
    visitor no longer pays for it.
    """
    def warm():
        try:
            with open(DB, "rb", buffering=0) as fh:
                while fh.read(8 << 20):
                    pass
            c = db()
            c.execute("SELECT COUNT(*) FROM inv").fetchone()
            for t in ("company", "slaves", "saltpetre", "bengal"):
                c.execute("SELECT rowid FROM ft WHERE ft MATCH ? LIMIT 25", (t,)).fetchall()
        except Exception:
            pass
    threading.Thread(target=warm, daemon=True).start()


@app.middleware("http")
async def _set_prefix(request, call_next):
    """Honour the proxy's prefix so the same image serves at / and at /voc."""
    _prefix.set((request.headers.get("x-forwarded-prefix") or BASE).rstrip("/"))
    return await call_next(request)


@app.middleware("http")
async def _head_as_get(request, call_next):
    """FastAPI's APIRoute does not add HEAD to a GET route, so every HEAD request
    404s with a JSON body. Uptime monitors and crawlers use HEAD, and a 404 there
    reads as the site being down. Serve it as a GET and drop the body."""
    if request.method == "HEAD":
        request.scope["method"] = "GET"
        resp = await call_next(request)
        return Response(status_code=resp.status_code,
                        headers={k: v for k, v in resp.headers.items()
                                 if k.lower() != "content-length"})
    return await call_next(request)


@app.middleware("http")
async def _cache_headers(request, call_next):
    """No Cache-Control means browsers heuristically cache HTML and serve stale pages
    for hours, which looks exactly like a failed deploy."""
    resp = await call_next(request)
    p = request.url.path
    if p.startswith("/api/"):
        resp.headers.setdefault("Cache-Control", "public, max-age=300")
    elif p == "/healthz":
        resp.headers.setdefault("Cache-Control", "no-store")
    else:
        resp.headers.setdefault("Cache-Control", "public, max-age=0, must-revalidate")
    return resp

def scan_link(scan):
    m = re.match(r"NL-HaNA_1\.04\.02_(\w+)_(\d+)", scan or "")
    return NA.format(inv=m.group(1), scan=m.group(2)) if m else ""

def esc(s): return html.escape(str(s or ""))

CSS = """
:root{
  --paper:#F4F3EF; --board:#EAE8E1; --rule:#D6D3C9; --rule-soft:#E3E0D8;
  --ink:#1A1A17; --ink-2:#4C4C45; --ink-3:#74746B;
  --accent:#2F5D63; --accent-ink:#234A4F; --accent-soft:#DFEAEA; --sel:#E2ECEB;
  --mark:#F3E3B8; --on-accent:#F4F3EF;
  --serif:"Iowan Old Style","Palatino Linotype",Palatino,"Book Antiqua",Georgia,serif;
  --mono:ui-monospace,"SF Mono",Menlo,Consolas,monospace;
  --w:1120px;
}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){
  --paper:#151613; --board:#1D1F1B; --rule:#343630; --rule-soft:#262823;
  --ink:#E9E8E1; --ink-2:#B4B4AB; --ink-3:#87877E;
  --accent:#7FB0B4; --accent-ink:#9FC9CC; --accent-soft:#1D2A2B; --sel:#232F30;
  --mark:#4A3F1C; --on-accent:#12211F;
}}
:root[data-theme="dark"]{
  --paper:#151613; --board:#1D1F1B; --rule:#343630; --rule-soft:#262823;
  --ink:#E9E8E1; --ink-2:#B4B4AB; --ink-3:#87877E;
  --accent:#7FB0B4; --accent-ink:#9FC9CC; --accent-soft:#1D2A2B; --sel:#232F30;
  --mark:#4A3F1C; --on-accent:#12211F;
}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--paper);color:var(--ink);font-family:var(--serif);
  font-size:17px;line-height:1.6}
a{color:var(--accent-ink);text-underline-offset:2px;text-decoration-color:var(--rule)}
a:hover{text-decoration-color:currentColor}
:focus-visible{outline:2px solid var(--accent);outline-offset:3px;border-radius:2px}
.skip{position:absolute;left:-9999px}
.skip:focus{left:12px;top:12px;z-index:9;background:var(--board);padding:8px 12px;
  border:1px solid var(--accent);border-radius:2px}
header{border-bottom:1px solid var(--rule);background:var(--board)}
header .in{max-width:var(--w);margin:0 auto;padding:15px 22px;display:flex;gap:20px;
  align-items:baseline;flex-wrap:wrap}
h1{font-size:19px;margin:0;font-weight:600;letter-spacing:-.01em;white-space:nowrap}
h1 a{text-decoration:none;color:inherit}
h1 .sub{color:var(--ink-3);font-weight:400}
.tag{font-size:13px;color:var(--ink-2);flex:1 1 220px}
form.q{display:flex;gap:6px}
input[type=search]{font-family:var(--serif);font-size:14.5px;padding:7px 11px;min-width:250px;
  border:1px solid var(--rule);background:var(--paper);color:var(--ink);border-radius:2px}
button{font-family:var(--mono);font-size:11px;letter-spacing:.1em;text-transform:uppercase;
  background:var(--accent);color:var(--on-accent);border:0;padding:8px 15px;border-radius:2px;
  cursor:pointer}
button:hover{filter:brightness(1.08)}
main{max-width:var(--w);margin:0 auto;padding:30px 22px 80px}
.lab{font-family:var(--mono);font-size:10.5px;letter-spacing:.14em;text-transform:uppercase;
  color:var(--ink-3)}
h2{font-size:27px;line-height:1.2;margin:0 0 6px;text-wrap:balance;letter-spacing:-.015em}
.lede{font-size:17.5px;color:var(--ink-2);max-width:66ch;margin:0 0 26px}
.note{font-size:14.5px;color:var(--ink-2);max-width:70ch}
.figs{display:flex;gap:34px;flex-wrap:wrap;margin:0 0 30px;padding:16px 0;
  border-top:1px solid var(--rule);border-bottom:1px solid var(--rule)}
.fig b{display:block;font-family:var(--mono);font-size:22px;font-variant-numeric:tabular-nums;
  letter-spacing:-.02em}
.fig span{font-family:var(--mono);font-size:10.5px;letter-spacing:.12em;text-transform:uppercase;
  color:var(--ink-3)}
h3.sec{font-family:var(--mono);font-size:10.5px;letter-spacing:.14em;text-transform:uppercase;
  color:var(--ink-3);font-weight:400;margin:34px 0 10px;padding-bottom:6px;
  border-bottom:1px solid var(--rule)}
table{width:100%;border-collapse:collapse;font-size:15px}
th{text-align:left;font-family:var(--mono);font-size:10.5px;letter-spacing:.12em;
  text-transform:uppercase;color:var(--ink-3);font-weight:400;padding:0 9px 7px;
  border-bottom:1px solid var(--rule)}
td{padding:8px 9px;border-bottom:1px solid var(--rule-soft);vertical-align:top}
tr:hover td{background:var(--sel)}
.num{font-family:var(--mono);font-variant-numeric:tabular-nums}
.wrapx{overflow-x:auto}
.hit{padding:18px 0;border-bottom:1px solid var(--rule-soft)}
.hit .meta{display:flex;gap:12px;align-items:baseline;flex-wrap:wrap;margin-bottom:7px}
.hit .meta a.inv{font-weight:600;text-decoration:none}
.hit .scan{font-family:var(--mono);font-size:11.5px;color:var(--ink-3)}
.hit .en{margin:0}
.hit .nl{margin:7px 0 0;font-size:14px;color:var(--ink-3);white-space:pre-wrap}
mark{background:var(--mark);color:inherit;padding:0 2px;border-radius:2px}
.par{display:grid;grid-template-columns:1fr 1fr;gap:26px}
@media(max-width:840px){.par{grid-template-columns:1fr}}
.par h4{font-family:var(--mono);font-size:10.5px;letter-spacing:.13em;text-transform:uppercase;
  color:var(--ink-3);font-weight:400;margin:0 0 7px;padding-bottom:5px;
  border-bottom:1px solid var(--rule)}
.pager{display:flex;gap:14px;margin-top:26px;align-items:center;font-size:15px}
.cite{background:var(--board);border:1px solid var(--rule);border-radius:2px;padding:14px 16px;
  font-family:var(--mono);font-size:12.5px;line-height:1.75;white-space:pre-wrap;
  color:var(--ink-2);max-width:74ch;overflow-x:auto}
.warn{border-left:3px solid var(--accent);padding:2px 0 2px 14px;margin:0 0 26px;
  max-width:70ch;color:var(--ink-2);font-size:15px}
footer{border-top:1px solid var(--rule);margin-top:50px}
footer .in{max-width:var(--w);margin:0 auto;padding:20px 22px;font-size:13px;color:var(--ink-3);
  display:flex;gap:20px;flex-wrap:wrap}
code{font-family:var(--mono);font-size:.9em;background:var(--board);padding:1px 5px;border-radius:2px}
"""

def page(title, body, desc=None):
    d = esc(desc or "416,954 pages of Dutch East India Company records translated into "
                    "English and anchored to the original scans. Public domain.")
    return HTMLResponse(f"""<!doctype html><html lang=en><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<title>{esc(title)}</title>
<meta name=description content="{d}">
<meta property="og:title" content="{esc(title)}"><meta property="og:type" content="website">
<meta property="og:description" content="{d}">
<link rel=icon href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'%3E%3Crect width='16' height='16' rx='2' fill='%232F5D63'/%3E%3Cpath d='M4 4h8M4 7h8M4 10h5' stroke='%23F4F3EF' stroke-width='1.4' stroke-linecap='round'/%3E%3C/svg%3E">
<style>{CSS}</style></head><body>
<a class=skip href="#main">Skip to content</a>
<header><div class=in>
  <h1><a href="{u("/")}">VOC English</a></h1>
  <div class=tag>Dutch East India Company records, translated and anchored to the scan.</div>
  <form class=q action="{u("/search")}" role=search><input type=search name=q
    placeholder="Search the English and the Dutch" aria-label="Search the corpus"><button>Search</button></form>
</div></header><main id=main>{body}</main>
<footer><div class=in>
  <span>Public domain (CC0)</span>
  <a href="{u("/about")}">Provenance and limits</a>
  <a href="{u("/download")}">Download</a>
  <a href="{u("/oai")}?verb=Identify">OAI-PMH</a>
  <a href="https://globalise.huygens.knaw.nl/" target=_blank rel=noopener>GLOBALISE transcriptions</a>
  <a href="https://www.nationaalarchief.nl/onderzoeken/archief/1.04.02/" target=_blank rel=noopener>Nationaal Archief 1.04.02</a>
</div></footer></body></html>""")

@app.get("/", response_class=HTMLResponse)
def home():
    c = db()
    n = c.execute("SELECT COUNT(*) FROM seg").fetchone()[0]
    invs, pages, untr = c.execute(
        "SELECT COUNT(*), SUM(pages), SUM(untranslated) FROM inv").fetchone()
    rows = c.execute("""SELECT series, COUNT(*) n, SUM(pages) p FROM inv
                        WHERE series<>'' GROUP BY series ORDER BY p DESC""").fetchall()
    tbl = "".join(
        f"<tr><td><a href='{u('/browse')}?series={esc(r['series'])}'>{esc(' / '.join(w.title() for w in r['series'].split(',')))}</a></td>"
        f"<td class=num>{r['n']}</td><td class=num>{r['p'] or 0:,}</td></tr>" for r in rows)
    return page("VOC English", f"""
<h2>The Company's paperwork, in English</h2>
<p class=lede>The Dutch East India Company wrote to Amsterdam for two centuries. The
Nationaal Archief holds the letters, GLOBALISE transcribed them, and nobody had translated
them. This is that translation, with every passage tied back to the scan it came from.</p>

<div class=figs>
  <div class=fig><b>{invs:,}</b><span>inventories</span></div>
  <div class=fig><b>{pages or 0:,}</b><span>pages</span></div>
  <div class=fig><b>{n:,}</b><span>searchable segments</span></div>
  <div class=fig><b>{untr or 0}</b><span>segments refused</span></div>
</div>

<p class=warn>This is machine transcription translated by machine. No human has read it.
Treat any passage as a finding aid that points at an image, and read the image before you
rely on it. The <a href="{u("/about")}">provenance note</a> says where it is weakest.</p>

<p class=note><b>What you can read here, and what you can download.</b> This reader holds
{invs:,} inventories across eight series, chosen for the regions with the heaviest
correspondence, and shows the Dutch and the English side by side. The
<a href="{u("/download")}">complete archive</a> goes further: all 6,893 inventories and 4,786,035
pages, the whole of the Company's surviving <i>Overgekomen brieven en papieren</i>.
It is too large to serve as a parallel reader, so it ships as files.</p>

<h3 class=sec>Series</h3>
<div class=wrapx><table><thead><tr><th>Series</th><th>Inventories</th><th>Pages</th></tr></thead>
<tbody>{tbl}</tbody></table></div>

<h3 class=sec>Where to start</h3>
<p class=note>Search is the way in. Names in these records were spelled by ear, so the modern
form often misses: the Raja of Benares is <code>Bolwantsing</code>, Ghazipur is
<code>Paziepoer</code>, Chunar is <code>Chunagoor</code>. Search the Dutch spelling as well as
the English, and try single words before phrases.</p>

<h3 class=sec>Citation</h3>
<div class=cite>GLOBALISE, "VOC transcriptions v2", doi:10.34894/50ZYWS, CC0.
Nationaal Archief, The Hague, archive 1.04.02 (VOC).
English translation: Steps Ventures, "VOC English" v1.0 (2026), CC0.</div>
""")

@app.get("/search", response_class=HTMLResponse)
def search(q: str = Query(""), off: int = 0):
    if not q.strip(): return page("Search", "<p class=note>Type something to search.</p>")
    c = db()
    try:
        rows = c.execute("""
          SELECT s.id,s.inv,s.seq,s.first_scan,s.last_scan,
                 snippet(ft,0,'<mark>','</mark>','…',26) en,
                 snippet(ft,1,'<mark>','</mark>','…',14) nl
          FROM ft JOIN seg s ON s.id=ft.rowid
          WHERE ft MATCH ? ORDER BY bm25(ft) LIMIT 25 OFFSET ?""", (q, off)).fetchall()
        tot = c.execute("SELECT COUNT(*) FROM ft WHERE ft MATCH ?", (q,)).fetchone()[0]
    except sqlite3.OperationalError as e:
        return page("Search", f'<p class="note">That query confused the index. Try single words, or quote a phrase: <code>"raja of benares"</code>.</p>')
    out = "".join(f"""<div class=hit><div class=meta>
      <a class=inv href="{u("/inv/")}{esc(r['inv'])}#s{r['seq']}">Inventory {esc(r['inv'])}</a>
      <span class=scan>{esc(r['first_scan'])}</span>
      <a class=scan href="{scan_link(r['first_scan'])}" target=_blank rel=noopener>view scan &#8599;</a>
      </div><p class=en>{r['en']}</p><p class=nl>{r['nl']}</p></div>""" for r in rows)
    nav = ""
    if off:
        nav += f"<a href='/search?q={esc(q)}&off={max(0,off-25)}'>&larr; previous</a>"
    if off + 25 < tot:
        nav += f"<a href='/search?q={esc(q)}&off={off+25}'>next &rarr;</a>"
    shown = f"{off+1}&ndash;{min(off+25, tot)}" if tot else "0"
    return page(f"{esc(q)} - VOC English", f'''
      <h2>{esc(q)}</h2>
      <p class=lede><b class=num>{tot:,}</b> segments match, showing {shown}.</p>
      <p class=note>Nothing? These clerks spelled by ear. Try the Dutch form, or a
      single distinctive word rather than a phrase.</p>
      {out or '<p class=note>No segments matched.</p>'}
      <div class=pager>{nav}</div>''', desc=f"{tot} VOC segments matching {q}")


@app.get("/browse", response_class=HTMLResponse)
def browse(series: str = ""):
    c = db()
    if series:
        rows = c.execute("SELECT * FROM inv WHERE series LIKE ? ORDER BY CAST(inv AS INT)",
                         (f"%{series}%",)).fetchall()
    else:
        rows = c.execute("SELECT * FROM inv ORDER BY CAST(inv AS INT)").fetchall()
    tbl = "".join(
        f"<tr><td><a href='{u('/inv/')}{esc(r['inv'])}'>{esc(r['inv'])}</a></td>"
        f"<td>{esc(' / '.join(w.title() for w in (r['series'] or '').split(',')))}</td><td class=num>{r['pages'] or 0:,}</td>"
        f"<td class=num>{r['segments']}</td></tr>" for r in rows)
    label = (series or "All inventories").title()
    return page(f"{label} - VOC English", f'''
      <h2>{esc(label)}</h2>
      <p class=lede>{len(rows):,} inventories. An inventory is one bound volume of
      correspondence as the Company filed it.</p>
      <div class=wrapx><table><thead><tr><th>Inventory</th><th>Series</th><th>Pages</th>
      <th>Segments</th></tr></thead><tbody>{tbl}</tbody></table></div>''')


@app.get("/inv/{inv}", response_class=HTMLResponse)
def inventory(inv: str, off: int = 0):
    c = db()
    meta = c.execute("SELECT * FROM inv WHERE inv=?", (inv,)).fetchone()
    if not meta:
        return page("Not found", '<p class="note">No such inventory. <a href="{u("/browse")}">Browse the index</a>.</p>')
    rows = c.execute("SELECT * FROM seg WHERE inv=? ORDER BY seq LIMIT 20 OFFSET ?",
                     (inv, off)).fetchall()
    segs = "".join(f"""<div class=hit id="s{r['seq']}"><div class=meta>
        <span class=scan>{esc(r['first_scan'])}</span>
        <a class=scan href="{scan_link(r['first_scan'])}" target=_blank rel=noopener>view scan &#8599;</a>
        </div><div class=par>
        <div><h4>English</h4><p class=en>{esc(r['en'])}</p></div>
        <div><h4>Dutch transcription</h4><p class=nl>{esc(r['nl'])}</p></div>
        </div></div>""" for r in rows)
    nav = ""
    if off:
        nav += f"<a href='{u('/inv/')}{esc(inv)}?off={max(0,off-20)}'>&larr; previous</a>"
    if off + 20 < (meta['segments'] or 0):
        nav += f"<a href='{u('/inv/')}{esc(inv)}?off={off+20}'>next &rarr;</a>"
    return page(f"Inventory {esc(inv)} - VOC English", f'''
      <h2>Inventory {esc(inv)}</h2>
      <p class=lede>{esc(' / '.join(w.title() for w in (meta['series'] or 'VOC').split(',')))} &middot;
      {meta['pages'] or 0:,} pages &middot; {meta['segments']} segments &middot;
      <a href="{esc(meta['scan_url'] or '')}" target=_blank rel=noopener>open at the
      Nationaal Archief &#8599;</a></p>
      {segs}<div class=pager>{nav}</div>''',
      desc=f"VOC inventory {inv}, translated and anchored to the Nationaal Archief scans.")


@app.get("/about", response_class=HTMLResponse)
def about():
    f = pathlib.Path(__file__).parent/"PROVENANCE.md"
    if not f.exists():
        return page("Provenance", "<p class=note>Provenance note missing.</p>")
    html, in_code = [], False
    for line in f.read_text(encoding="utf-8").split("\n"):
        if line.startswith("    ") and line.strip():
            if not in_code: html.append("<div class=cite>"); in_code = True
            html.append(esc(line[4:])); continue
        if in_code: html.append("</div>"); in_code = False
        if line.startswith("## "):   html.append(f"<h3 class=sec>{esc(line[3:])}</h3>")
        elif line.startswith("# "):  html.append(f"<h2>{esc(line[2:])}</h2>")
        elif line.strip():
            t = esc(line)
            t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
            t = re.sub(r"`(.+?)`", r"<code>\1</code>", t)
            html.append(f"<p class=note>{t}</p>" if not line[0].isdigit()
                        else f"<p class=note>{t}</p>")
    if in_code: html.append("</div>")
    return page("Provenance and limits", "\n".join(html),
                desc="How the VOC English corpus was made, and where it is weakest.")

@app.get("/download", response_class=HTMLResponse)
def download():
    return page("Download", '''
<h2>Download the corpus</h2>
<p class=lede>The complete archive as files, in the public domain. No registration, no terms.</p>
<p class=note><b>This is bigger than the reader.</b> The reader covers eight curated series.
This download is all <b>6,893 inventories and 4,786,035 pages</b> &mdash; the whole of the
Company&rsquo;s surviving <i>Overgekomen brieven en papieren</i>, 1610 to 1796.</p>
<h3 class=sec>The archive</h3>
<p class=note><a href="https://storage.googleapis.com/fsv-voc-english/voc-english-1.0.tar.gz">
voc-english-1.0.tar.gz</a> &middot; 3.6 GB &middot;
<a href="https://storage.googleapis.com/fsv-voc-english/voc-english-1.0.tar.gz.sha256">sha256</a></p>
<p class=note>Inside: <code>english/</code> with page anchors, <code>dutch/</code> as GLOBALISE
transcribed it, <code>MANIFEST.json</code>, <code>gaps.csv</code> listing every segment that
failed to translate, and the provenance note.</p>
<h3 class=sec>Individual files</h3>
<p class=note>
<a href="https://storage.googleapis.com/fsv-voc-english/MANIFEST.json">MANIFEST.json</a> &middot;
<a href="https://storage.googleapis.com/fsv-voc-english/gaps.csv">gaps.csv</a> &middot;
<a href="https://storage.googleapis.com/fsv-voc-english/PROVENANCE.md">PROVENANCE.md</a> &middot;
<a href="https://storage.googleapis.com/fsv-voc-english/LICENSE">LICENSE</a></p>
<h3 class=sec>For machines</h3>
<p class=note>
<b>OAI-PMH</b> &middot; <code>{u("/oai")}?verb=Identify</code> &mdash; harvest the whole
catalogue as Dublin Core. This is the route to take if you want to mirror or index it.<br>
<b>TEI P5</b> &middot; <code>{u("/api/export/")}&lt;inventory&gt;.tei.xml</code> &mdash; one
inventory, with the scan id on every page break.<br>
<b>JSON</b> &middot; <code>{u("/api/search")}?q=&lt;query&gt;&amp;limit=20</code>.</p>
<p class=note>No ALTO or hOCR. Both describe where words sit on a page and we hold no
coordinates &mdash; the layout lives in GLOBALISE&rsquo;s PageXML, not here. Advertising a
format we cannot honour would only waste your time.</p>
<h3 class=sec>Please cite the sources, not just this</h3>
<div class=cite>GLOBALISE, "VOC transcriptions v2", doi:10.34894/50ZYWS, CC0.
Nationaal Archief, The Hague, archive 1.04.02 (VOC).
English translation: Steps Ventures, "VOC English" v1.0 (2026), CC0.</div>
''', desc="Download 416,954 pages of translated VOC records, public domain.")


@app.get("/api/search")
def api_search(q: str, limit: int = 20):
    c = db()
    rows = c.execute("""SELECT s.inv,s.seq,s.first_scan,s.en FROM ft JOIN seg s ON s.id=ft.rowid
                        WHERE ft MATCH ? ORDER BY bm25(ft) LIMIT ?""", (q, min(limit,100))).fetchall()
    return JSONResponse([{**dict(r), "scan_url": scan_link(r["first_scan"])} for r in rows])


def _site_base(request):
    """Absolute base URL, honouring the prefix when mounted under the history hub."""
    host = request.headers.get("x-forwarded-host") or request.headers.get("host", "")
    proto = request.headers.get("x-forwarded-proto", "https")
    return f"{proto}://{host}{_prefix.get()}"


@app.get("/oai")
def oai(request: Request):
    import oai as oai_mod
    xml = oai_mod.handle(db(), _site_base(request), dict(request.query_params))
    return Response(content=xml, media_type="application/xml")


@app.get("/api/export/{inv}.tei.xml")
def export_tei(inv: str):
    """TEI P5 for one inventory, English with the scan id on every segment.

    No ALTO or hOCR: those describe where words sit on a page and we hold no
    coordinates - the layout lives in GLOBALISE's PageXML, not here. Advertising a
    format we cannot honour only wastes a client's time on dereference.
    """
    c = db()
    meta = c.execute("SELECT * FROM inv WHERE inv=?", (inv,)).fetchone()
    if not meta:
        return Response(content="unknown inventory", status_code=404, media_type="text/plain")
    rows = c.execute("SELECT * FROM seg WHERE inv=? ORDER BY seq", (inv,)).fetchall()
    def x(t): return html.escape(t or "", quote=True)
    body = "".join(
        '<pb n="%s" facs="%s"/>\n<p>%s</p>\n' % (x(r["first_scan"]),
                                                  x(scan_link(r["first_scan"])), x(r["en"]))
        for r in rows)
    head = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<TEI xmlns="http://www.tei-c.org/ns/1.0">\n<teiHeader><fileDesc>\n'
        '  <titleStmt><title>VOC inventory %s, English translation</title></titleStmt>\n'
        '  <publicationStmt><publisher>Steps Ventures</publisher>\n'
        '    <availability status="free"><p>CC0 1.0 Universal</p></availability>'
        '</publicationStmt>\n'
        '  <sourceDesc><msDesc><msIdentifier>\n'
        '    <repository>Nationaal Archief, The Hague</repository>\n'
        '    <collection>1.04.02 Verenigde Oostindische Compagnie</collection>\n'
        '    <idno>%s</idno></msIdentifier>\n'
        '    <physDesc><p>%d pages</p></physDesc></msDesc>\n'
        '    <p>English translation of the GLOBALISE machine transcription. Machine '
        'transcription translated by machine; not checked by a human.</p></sourceDesc>\n'
        '</fileDesc></teiHeader>\n<text><body>\n' % (x(inv), x(inv), meta["pages"] or 0))
    return Response(content=head + body + "</body></text></TEI>",
                    media_type="application/tei+xml")


@app.get("/robots.txt", response_class=PlainTextResponse)
def robots(request: Request):
    return "User-agent: *\nAllow: /\nSitemap: %s/sitemap.xml\n" % _site_base(request)


@app.get("/sitemap.xml")
def sitemap(request: Request):
    b = _site_base(request)
    c = db()
    invs = [r[0] for r in c.execute(
        "SELECT inv FROM inv ORDER BY pages DESC LIMIT 2000").fetchall()]
    urls = [b + "/", b + "/browse", b + "/about", b + "/download"]
    urls += [b + "/inv/" + str(i) for i in invs]
    x = "".join("<url><loc>%s</loc></url>" % html.escape(v) for v in urls)
    return Response(content='<?xml version="1.0" encoding="UTF-8"?>'
                            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                            + x + "</urlset>", media_type="application/xml")


@app.get("/healthz", response_class=PlainTextResponse)
def healthz(): return "ok"
