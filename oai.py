"""OAI-PMH and machine-readable exports for VOC English.

The point of this corpus is that other repositories can take it. Asking Huygens
and the Nationaal Archief to adopt it while offering no harvest endpoint would be
asking them to do the work by hand, so the metadata is served the way archives
actually consume it.

Deliberately NOT offered: ALTO and hOCR. Both describe where words sit on a page,
and we hold no coordinates - the layout lives in GLOBALISE's PageXML, not here.
Advertising them would be a lie a client only discovers on dereference.
"""
import datetime, html, sqlite3, re
from xml.sax.saxutils import escape

OAI_NS = 'xmlns="http://www.openarchives.org/OAI/2.0/" ' \
         'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" ' \
         'xsi:schemaLocation="http://www.openarchives.org/OAI/2.0/ ' \
         'http://www.openarchives.org/OAI/2.0/OAI-PMH.xsd"'
DC_NS = 'xmlns:oai_dc="http://www.openarchives.org/OAI/2.0/oai_dc/" ' \
        'xmlns:dc="http://purl.org/dc/elements/1.1/" ' \
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" ' \
        'xsi:schemaLocation="http://www.openarchives.org/OAI/2.0/oai_dc/ ' \
        'http://www.openarchives.org/OAI/2.0/oai_dc.xsd"'
NA = "https://www.nationaalarchief.nl/onderzoeken/archief/1.04.02/invnr/{inv}"
PAGE = 100

def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def _wrap(base, verb_attr, inner):
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<OAI-PMH {OAI_NS}>\n'
            f'<responseDate>{now()}</responseDate>\n'
            f'<request {verb_attr}>{escape(base)}</request>\n{inner}\n</OAI-PMH>')

def error(base, code, msg, verb=""):
    v = f'verb="{escape(verb)}"' if verb else ""
    return _wrap(base, v, f'<error code="{code}">{escape(msg)}</error>')

def _rec(row, base):
    inv = row["inv"]
    series = " / ".join(w.title() for w in (row["series"] or "").split(",") if w)
    return f'''<record><header>
  <identifier>oai:voc-english:{escape(inv)}</identifier>
  <datestamp>{now()[:10]}</datestamp>
  <setSpec>voc</setSpec>
</header><metadata><oai_dc:dc {DC_NS}>
  <dc:title>VOC inventory {escape(inv)}{f" ({escape(series)})" if series else ""}</dc:title>
  <dc:creator>Vereenigde Oostindische Compagnie</dc:creator>
  <dc:publisher>Steps Ventures</dc:publisher>
  <dc:contributor>GLOBALISE (Huygens Institute, KNAW)</dc:contributor>
  <dc:type>Text</dc:type>
  <dc:language>eng</dc:language>
  <dc:source>Nationaal Archief, The Hague, archive 1.04.02, inventory {escape(inv)}</dc:source>
  <dc:relation>{escape(NA.format(inv=inv))}</dc:relation>
  <dc:identifier>{escape(base)}/inv/{escape(inv)}</dc:identifier>
  <dc:rights>CC0 1.0 Universal (public domain dedication)</dc:rights>
  <dc:coverage>1610-1796</dc:coverage>
  <dc:description>English translation of the GLOBALISE machine transcription of VOC
inventory {escape(inv)}, {row["pages"] or 0} pages, {row["segments"]} segments, each anchored
to its Nationaal Archief scan. Machine transcription translated by machine; not human
checked.</dc:description>
</oai_dc:dc></metadata></record>'''

def handle(conn, base, params):
    verb = params.get("verb", "")
    if not verb:
        return error(base, "badVerb", "no verb supplied")
    if verb == "Identify":
        earliest = "2026-08-25T00:00:00Z"
        return _wrap(base, 'verb="Identify"', f'''<Identify>
  <repositoryName>VOC English</repositoryName>
  <baseURL>{escape(base)}/oai</baseURL>
  <protocolVersion>2.0</protocolVersion>
  <adminEmail>mike@stepsventures.com</adminEmail>
  <earliestDatestamp>{earliest}</earliestDatestamp>
  <deletedRecord>no</deletedRecord>
  <granularity>YYYY-MM-DDThh:mm:ssZ</granularity>
  <description>English translations of the VOC Overgekomen brieven en papieren
(Nationaal Archief 1.04.02), from the GLOBALISE CC0 transcriptions. CC0.</description>
</Identify>''')
    if verb == "ListMetadataFormats":
        return _wrap(base, 'verb="ListMetadataFormats"', '''<ListMetadataFormats>
  <metadataFormat><metadataPrefix>oai_dc</metadataPrefix>
    <schema>http://www.openarchives.org/OAI/2.0/oai_dc.xsd</schema>
    <metadataNamespace>http://www.openarchives.org/OAI/2.0/oai_dc/</metadataNamespace>
  </metadataFormat>
</ListMetadataFormats>''')
    if verb == "ListSets":
        return _wrap(base, 'verb="ListSets"',
                     '<ListSets><set><setSpec>voc</setSpec>'
                     '<setName>VOC Overgekomen brieven en papieren</setName></set></ListSets>')
    if verb in ("ListRecords", "ListIdentifiers"):
        pfx = params.get("metadataPrefix", "oai_dc")
        if params.get("resumptionToken"):
            try: off = int(params["resumptionToken"])
            except ValueError: return error(base, "badResumptionToken", "not a token", verb)
        else:
            if pfx != "oai_dc":
                return error(base, "cannotDisseminateFormat", f"unknown prefix {pfx}", verb)
            off = 0
        rows = conn.execute("SELECT * FROM inv ORDER BY CAST(inv AS INT) LIMIT ? OFFSET ?",
                            (PAGE, off)).fetchall()
        if not rows:
            return error(base, "noRecordsMatch", "no records in that range", verb)
        total = conn.execute("SELECT COUNT(*) FROM inv").fetchone()[0]
        body = "".join(_rec(r, base) for r in rows) if verb == "ListRecords" else "".join(
            f'<header><identifier>oai:voc-english:{escape(r["inv"])}</identifier>'
            f'<datestamp>{now()[:10]}</datestamp><setSpec>voc</setSpec></header>' for r in rows)
        nxt = off + PAGE
        token = (f'<resumptionToken completeListSize="{total}" cursor="{off}">{nxt}</resumptionToken>'
                 if nxt < total else f'<resumptionToken completeListSize="{total}" cursor="{off}"/>')
        return _wrap(base, f'verb="{verb}" metadataPrefix="oai_dc"',
                     f'<{verb}>{body}{token}</{verb}>')
    if verb == "GetRecord":
        ident = params.get("identifier", "")
        m = re.match(r"oai:voc-english:(.+)$", ident)
        if not m:
            return error(base, "idDoesNotExist", f"unknown identifier {ident}", verb)
        row = conn.execute("SELECT * FROM inv WHERE inv=?", (m.group(1),)).fetchone()
        if not row:
            return error(base, "idDoesNotExist", f"unknown identifier {ident}", verb)
        return _wrap(base, 'verb="GetRecord" metadataPrefix="oai_dc"',
                     f'<GetRecord>{_rec(row, base)}</GetRecord>')
    return error(base, "badVerb", f"unsupported verb {verb}", verb)
