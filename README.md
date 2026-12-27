# VOC English

An English translation of **4,786,035 pages** of Dutch East India Company records,
released into the public domain, with every passage anchored to the scan it came from.

The Dutch originals are the VOC *Overgekomen brieven en papieren* held by the Nationaal
Archief in The Hague (archive 1.04.02) and transcribed by
[GLOBALISE](https://globalise.huygens.knaw.nl/), who released those transcriptions under
CC0. Nobody had translated them. This is that translation, and the reader that serves it.

**Corpus (CC0):** https://storage.googleapis.com/fsv-voc-english/voc-english-1.0.tar.gz
**Reader:** https://voc-english-akg7hqsy5q-uc.a.run.app/
**Harvest:** `/oai?verb=Identify` (OAI-PMH 2.0, Dublin Core)

## What is in this repo

    app.py           the reader: search, parallel Dutch/English, per-inventory browse
    oai.py           OAI-PMH 2.0 and the machine-readable exports
    build_index.py   builds the SQLite FTS index from the release
    PROVENANCE.md    how the corpus was made, and where it is weak

## Reading it honestly

This is machine transcription translated by machine, and **no human has read it**. Two lossy
steps compound: the Dutch is read from handwriting by an HTR engine, and the English is
translated from that. Treat any passage as a finding aid that points at an image, and read
the image before you rely on it.

Two things `PROVENANCE.md` covers that matter more than the page count:

- **Names are unstable.** The clerks rendered South Asian names by ear. Balwant Singh is
  *Bolwantsing*, Ghazipur is *Paziepoer*, Chunar is *Chunagoor*. A modern spelling will miss
  them. Search the Dutch as well as the English.
- **Gaps are not random.** Segments that failed to translate were mostly refused by a safety
  filter, and in a colonial archive that fires hardest on violence, coercion and slavery —
  exactly the passages a historian wants. Every one is listed in `gaps.csv`. **Absence in
  this corpus is not evidence of absence in the archive.**

## Notes for anyone running it

The index is baked into the container: the corpus is a finished artefact, so there is no
database to run. Two things are load-bearing and unobvious:

- **One shared read-only SQLite connection**, not one per request. Opening a fresh handle to
  a 1.5 GB file per request discards the page cache and took a 0.2 s query to 23 s.
- **Read the whole DB file sequentially at startup.** Container filesystems are slow for the
  random reads FTS does; one sequential pass populates the page cache and makes later reads
  memory hits. Give the instance more RAM than the index.

No ALTO or hOCR is offered. Both describe where words sit on a page and this corpus holds no
coordinates — the layout lives in GLOBALISE's PageXML. Advertising a format you cannot honour
only wastes a client's time.

## Licence

CC0 1.0. Please cite the sources rather than just this:

    GLOBALISE, "VOC transcriptions v2", doi:10.34894/50ZYWS, CC0.
    Nationaal Archief, The Hague, archive 1.04.02 (VOC).
    English translation: Steps Ventures, "VOC English" v1.0 (2026), CC0.
