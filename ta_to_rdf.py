"""Convert a NICE Technology Appraisal JSON document to RDF.

This module reads the structured JSON that the NICE API returns for a
Technology Appraisal (TA) document and produces an RDF graph that conforms
to the Guidance ontology (``data/ontology/Guidance.ttl``).

Chunking logic is delegated to ``document_chunking.py`` which transforms
the raw JSON+HTML into a clean hierarchy:
  Document → Chapters → Sections → AtomicStructures

This module then walks that structure and emits RDF triples.

Key design decisions
--------------------
* **Content-addressable URIs** — Recommendations and paragraphs are
  identified by ``SHA-1(stripped_plain_text)``.  This means identical text
  across documents shares a single URI, and URIs are stable across re-runs
  as long as the text doesn't change.
* **Recommendation detection** — The NICE HTML marks recommendations with
  the CSS class ``recommendation`` on ``<article>`` elements.  The chunking
  layer preserves this as an ``IsRecommendation`` flag.
* **Ontology classes** — The module maps structures to ontology types:
  ``TechnologyAppraisal``, ``Chapter`` / ``RecommendationsChapter``,
  ``NumberedSection`` / ``RecommendationsSection`` / ``GroupSection``,
  ``Recommendation``, ``Paragraph``.

Usage as a library::

    from ta_to_rdf import ta_json_to_graph

    g = ta_json_to_graph("data/raw/TA181-....json",
                         "data/ontology/Guidance.ttl")
    g.serialize("output.ttl", format="turtle")

Usage from the command line::

    python ta_to_rdf.py <json_path> [ontology_path] [output_path]
"""

import json
import re
import hashlib
from pathlib import Path
from datetime import datetime, timezone

from rdflib import Graph, Namespace, Literal, URIRef
from rdflib.namespace import RDF, XSD, DCTERMS

from document_chunking import transform_document

# ── Namespaces ──────────────────────────────────────────────
KP = Namespace("https://kp.nice.org.uk/")
NG = Namespace("https://ontologies.nice.org.uk/guidance#")
DCT = DCTERMS


# ── Helpers ─────────────────────────────────────────────────

def _sha1(text: str) -> str:
    """Return the hex SHA-1 digest of *text* (stripped of leading/trailing whitespace)."""
    return hashlib.sha1(text.strip().encode()).hexdigest()


def _parse_nice_date(s: str | None) -> datetime | None:
    """Parse NICE's ``/Date(millis+offset)/`` format into a UTC datetime."""
    m = re.match(r"/Date\((\d+)([+-]\d{4})?\)/", s or "")
    if not m:
        return None
    return datetime.fromtimestamp(int(m.group(1)) / 1000, tz=timezone.utc)


def _strip_chapter_number(title: str) -> str:
    """Remove the leading chapter number from a title.

    Example: ``'1 Recommendations'`` → ``'Recommendations'``
    """
    return re.sub(r"^\d+\s+", "", title)


def _guidance_uri(doc_number: str) -> URIRef:
    return KP[doc_number.lower()]


def _chapter_uri(doc_number: str, chapter_idx: int) -> URIRef:
    return KP[f"{doc_number.lower()}/chapter/{chapter_idx}"]


def _section_uri(doc_number: str, chapter_idx: int, section_idx: int) -> URIRef:
    return KP[f"{doc_number.lower()}/chapter/{chapter_idx}/sec/{section_idx}"]


def _content_uri(prefix: str, text: str) -> URIRef:
    """Build a content-addressable URI for a recommendation or paragraph."""
    return KP[f"{prefix}/{_sha1(text)}"]


# ── Main entry point ────────────────────────────────────────

def ta_json_to_graph(
    json_path: str | Path,
    ontology_path: str | Path | None = None,
) -> Graph:
    """Convert a NICE Technology Appraisal JSON file into an RDF graph.

    Delegates all HTML chunking to ``document_chunking.transform_document``,
    then walks the resulting structure to emit RDF triples.

    Args:
        json_path:     Path to the TA JSON file (from the NICE API).
        ontology_path: Optional path to ``Guidance.ttl``.  When provided the
                       ontology triples are merged into the output graph.

    Returns:
        A populated ``rdflib.Graph`` ready for serialisation or querying.
    """
    with open(json_path) as f:
        raw_doc = json.load(f)

    # ── Chunk the document ──────────────────────────────────
    chunked = transform_document(raw_doc)

    g = Graph()
    g.bind("ng", NG)
    g.bind("kp", KP)
    g.bind("dct", DCT)
    g.bind("xsd", XSD)

    if ontology_path and Path(ontology_path).exists():
        g.parse(str(ontology_path), format="turtle")

    doc_number = chunked["GuidanceNumber"]
    props = chunked["Document"]["properties"]

    # ── Document-level triples ──────────────────────────────
    doc_iri = _guidance_uri(doc_number)
    g.add((doc_iri, RDF.type, NG.TechnologyAppraisal))
    g.add((doc_iri, DCT.identifier, Literal(doc_number)))
    g.add((doc_iri, NG.longTitle, Literal(props["Title"])))

    if props.get("ProductStatus"):
        status_iri = KP[f"status/{props['ProductStatus'].lower()}"]
        g.add((status_iri, RDF.type, NG.Status))
        g.add((doc_iri, NG.hasStatus, status_iri))

    modified = _parse_nice_date(props.get("Modified"))
    if modified:
        g.add((doc_iri, DCT.modified, Literal(modified)))

    issued = _parse_nice_date(props.get("Issued"))
    if issued:
        g.add((doc_iri, DCT.issued, Literal(issued)))

    if props.get("Creator"):
        g.add((doc_iri, DCT.creator, Literal(props["Creator"])))

    if props.get("Publisher"):
        g.add((doc_iri, DCT.publisher, Literal(props["Publisher"])))

    # ── Chapters ────────────────────────────────────────────
    for ch_idx, chapter in enumerate(chunked["Chapters"], start=1):
        _add_chapter(g, doc_number, ch_idx, chapter)

    return g


# ── Chapter ─────────────────────────────────────────────────

def _add_chapter(g: Graph, doc_number: str, ch_idx: int, chapter: dict):
    """Add triples for a single chapter and all its sections."""
    doc_iri = _guidance_uri(doc_number)
    ch_iri = _chapter_uri(doc_number, ch_idx)
    title = _strip_chapter_number(chapter.get("Title", ""))

    is_rec_chapter = chapter.get("ChapterId") == "recommendations"
    ch_type = NG.RecommendationsChapter if is_rec_chapter else NG.Chapter

    g.add((ch_iri, RDF.type, ch_type))
    g.add((ch_iri, DCT.title, Literal(title)))
    g.add((ch_iri, NG.sequenceNo, Literal(ch_idx, datatype=XSD.integer)))
    g.add((doc_iri, NG.contains, ch_iri))

    sec_counter = 0
    for section in chapter.get("Sections", []):
        sec_counter += 1
        if section.get("Type") == "GroupSection":
            _add_group_section(g, doc_number, ch_idx, sec_counter, section, ch_iri)
        else:
            _add_section(g, doc_number, ch_idx, sec_counter, section, ch_iri, is_rec_chapter)


# ── Section (NumberedSection / plain Section) ───────────────

def _add_section(
    g: Graph,
    doc_number: str,
    ch_idx: int,
    sec_idx: int,
    section: dict,
    parent_iri: URIRef,
    is_rec_chapter: bool,
):
    """Create a Section node from a chunked section dict."""
    sec_iri = _section_uri(doc_number, ch_idx, sec_idx)

    is_numbered = section.get("Type") == "NumberedSection"

    if is_numbered:
        sec_type = NG.RecommendationsSection if is_rec_chapter else NG.NumberedSection
    else:
        sec_type = NG.NumberedSection

    g.add((sec_iri, RDF.type, sec_type))
    g.add((parent_iri, NG.contains, sec_iri))

    if section.get("SequenceNo") is not None:
        seq_val = section["SequenceNo"]
        if isinstance(seq_val, float):
            g.add((sec_iri, NG.sequenceNo, Literal(seq_val, datatype=XSD.decimal)))
        else:
            g.add((sec_iri, NG.sequenceNo, Literal(seq_val)))

    # Combine all atomic structures into a single text block
    text_parts = []
    for atom in section.get("AtomicStructures", []):
        content = atom.get("Content", "")
        if content:
            if atom["Type"] == "ListItem":
                text_parts.append(f"- {content}")
            else:
                text_parts.append(content)

    full_text = "\n".join(text_parts)
    if not full_text:
        return

    # Content element: Recommendation or Paragraph
    if is_rec_chapter:
        elem_iri = _content_uri("rec", full_text)
        g.add((elem_iri, RDF.type, NG.Recommendation))
    else:
        elem_iri = _content_uri("para", full_text)
        g.add((elem_iri, RDF.type, NG.Paragraph))

    g.add((elem_iri, NG.text, Literal(full_text)))
    g.add((sec_iri, NG.contains, elem_iri))

    if section.get("SequenceNo") is not None:
        seq_val = section["SequenceNo"]
        if isinstance(seq_val, float):
            g.add((elem_iri, NG.sequenceNo, Literal(seq_val, datatype=XSD.decimal)))


# ── GroupSection (named sub-sections) ───────────────────────

def _add_group_section(
    g: Graph,
    doc_number: str,
    ch_idx: int,
    sec_idx: int,
    section: dict,
    ch_iri: URIRef,
):
    """Add a GroupSection and its child sections."""
    group_iri = _section_uri(doc_number, ch_idx, sec_idx)

    g.add((group_iri, RDF.type, NG.GroupSection))
    g.add((group_iri, DCT.title, Literal(section.get("Title", ""))))
    g.add((ch_iri, NG.contains, group_iri))

    if section.get("SequenceNo") is not None:
        seq_val = section["SequenceNo"]
        if isinstance(seq_val, float):
            g.add((group_iri, NG.sequenceNo, Literal(seq_val, datatype=XSD.decimal)))
        else:
            g.add((group_iri, NG.sequenceNo, Literal(seq_val, datatype=XSD.integer)))

    for art_idx, child_section in enumerate(section.get("Sections", []), start=1):
        inner_sec_iri = _section_uri(doc_number, ch_idx, sec_idx * 100 + art_idx)
        g.add((inner_sec_iri, RDF.type, NG.NumberedSection))
        g.add((group_iri, NG.contains, inner_sec_iri))

        if child_section.get("SequenceNo") is not None:
            seq_val = child_section["SequenceNo"]
            if isinstance(seq_val, float):
                g.add((inner_sec_iri, NG.sequenceNo, Literal(seq_val, datatype=XSD.decimal)))
            else:
                g.add((inner_sec_iri, NG.sequenceNo, Literal(seq_val)))

        # Combine atomic structures
        text_parts = []
        for atom in child_section.get("AtomicStructures", []):
            content = atom.get("Content", "")
            if content:
                if atom["Type"] == "ListItem":
                    text_parts.append(f"- {content}")
                else:
                    text_parts.append(content)

        full_text = "\n".join(text_parts)
        if full_text:
            para_iri = _content_uri("para", full_text)
            g.add((para_iri, RDF.type, NG.Paragraph))
            g.add((para_iri, NG.text, Literal(full_text)))
            g.add((inner_sec_iri, NG.contains, para_iri))

            if child_section.get("SequenceNo") is not None:
                seq_val = child_section["SequenceNo"]
                if isinstance(seq_val, float):
                    g.add((para_iri, NG.sequenceNo, Literal(seq_val, datatype=XSD.decimal)))


# ── CLI ─────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python ta_to_rdf.py <json_path> [ontology_path] [output_path]")
        sys.exit(1)

    json_path = sys.argv[1]
    ontology_path = sys.argv[2] if len(sys.argv) > 2 else None
    output_path = sys.argv[3] if len(sys.argv) > 3 else "output.ttl"

    g = ta_json_to_graph(json_path, ontology_path)
    g.serialize(output_path, format="turtle")
    print(f"Wrote {len(g)} triples to {output_path}")
