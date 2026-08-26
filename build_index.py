"""Build the reader's SQLite index from the release.

One row per segment, because a segment is the unit that carries a page anchor -
which is the only thing that lets a reader check a translation against the scan.
English is indexed for search; Dutch rides along for the parallel view.
"""
import sys, pathlib, json, re, sqlite3, time
# Standalone in the public repo. In our tree these come from a private harness;
# here they are inlined so the file runs against a downloaded release on its own.
REL_ENV = os.environ.get("VOC_RELEASE", "./voc-english-1.0")

REL = config.DATA/"release"/"voc-english-1.0"
DB  = pathlib.Path(__file__).resolve().parent/"voc.sqlite"
ANCH = re.compile(r"^\[\[(NL-HaNA_[\w.]+?)(?:\.\.(\d+))?\]\]$", re.M)

def main():
    if DB.exists(): DB.unlink()
    c = sqlite3.connect(DB)
    c.executescript("""
      PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;
      CREATE TABLE inv(inv TEXT PRIMARY KEY, pages INT, chars INT, series TEXT,
                       segments INT, untranslated INT, scan_url TEXT);
      CREATE TABLE seg(id INTEGER PRIMARY KEY, inv TEXT, seq INT, first_scan TEXT,
                       last_scan TEXT, en TEXT, nl TEXT);
      CREATE INDEX seg_inv ON seg(inv, seq);
      CREATE VIRTUAL TABLE ft USING fts5(en, nl, content='seg', content_rowid='id',
                       tokenize="unicode61 remove_diacritics 2");
    """)
    st = store.Store("globalise")
    man = {r["inventory"]: r for r in json.loads((REL/"MANIFEST.json").read_text())}
    sid = 0; t0 = time.time()
    for n, f in enumerate(sorted((REL/"english").glob("*.en.txt")), 1):
        inv = f.stem.replace(".en", "")
        txt = f.read_text(encoding="utf-8", errors="replace")
        nl_chunks = pipeline.chunk(st.read("text", inv, ".txt")) if st.has("text", inv, ".txt") else []
        parts = ANCH.split(txt)
        # split yields: [pre, scan, tail, body, scan, tail, body, ...]
        rows, seq = [], 0
        i = 1
        while i + 2 <= len(parts):
            first, tail, body = parts[i], parts[i+1], parts[i+2]
            last = first.rsplit("_", 1)[0] + "_" + tail if tail else first
            en = body.strip()
            nl = nl_chunks[seq] if seq < len(nl_chunks) else ""
            sid += 1
            rows.append((sid, inv, seq, first, last, en, nl))
            seq += 1; i += 3
        c.executemany("INSERT INTO seg VALUES(?,?,?,?,?,?,?)", rows)
        m = man.get(inv, {})
        c.execute("INSERT OR REPLACE INTO inv VALUES(?,?,?,?,?,?,?)",
                  (inv, m.get("pages"), m.get("source_chars"),
                   ",".join(m.get("series") or []), len(rows),
                   m.get("segments_untranslated", 0), m.get("scan_url")))
        if n % 100 == 0:
            c.commit(); print(f"  {n} inventories, {sid:,} segments, {time.time()-t0:.0f}s", flush=True)
    c.commit()
    print("building FTS...", flush=True)
    c.execute("INSERT INTO ft(rowid, en, nl) SELECT id, en, nl FROM seg")
    c.commit()
    c.execute("INSERT INTO ft(ft) VALUES('optimize')"); c.commit()
    c.execute("VACUUM"); c.close()
    print(f"DB {DB} {DB.stat().st_size/1073741824:.2f} GB, {sid:,} segments")

if __name__ == "__main__":
    main()
