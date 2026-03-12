"""Chunk a NICE Technology Appraisal JSON document into a structured hierarchy.

Transforms the raw JSON (with embedded HTML content) into a clean structure:
  Document → Chapters → Sections → AtomicStructures (Paragraph / ListItem)

This module is extracted from document_chunking.ipynb and is used by
ta_to_rdf.py as the single source of chunking logic.
"""

from bs4 import BeautifulSoup, Tag
import re

HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}


# ─── Entry Point ─────────────────────────────────────────────────────────────

def transform_document(input_doc: dict) -> dict:
    return {
        "GuidanceNumber": input_doc["GuidanceNumber"],
        "GuidanceType":   input_doc["GuidanceType"],
        "Document": {
            "properties": extract_document_properties(input_doc),
        },
        "Chapters": [transform_chapter(c) for c in input_doc["Chapters"]],
    }


# ─── Document Properties ─────────────────────────────────────────────────────

def extract_document_properties(input_doc: dict) -> dict:
    meta = input_doc["MetadataApplicationProfile"]
    return {
        "LongTitle":     input_doc["LongTitle"],
        "ProductStatus": input_doc["ProductStatus"],
        "Summary":       input_doc["Summary"],
        "Creator":       meta["Creator"],
        "Description":   meta["Description"],
        "Identifier":    meta["Identifier"],
        "Modified":      meta["Modified"],
        "Issued":        meta["Issued"],
        "Publisher":     meta["Publisher"],
        "Title":         meta["Title"],
        "Source":        meta["Source"],
        "LastModified":  input_doc["LastModified"],
    }


# ─── Chapter ─────────────────────────────────────────────────────────────────

def transform_chapter(chapter: dict) -> dict:
    sequence_no = extract_chapter_sequence_no(chapter["Title"])
    sections = parse_content_to_sections(chapter["Content"], sequence_no)
    for sub in chapter.get("Sections", []):
        sections.append(transform_sub_section(sub))
    return {
        "Title":      chapter["Title"],
        "ChapterId":  chapter.get("ChapterId"),
        "SequenceNo": sequence_no,
        "Sections":   sections,
    }


# ─── Sub-section → GroupSection ─────────────────────────────────────────────

def transform_sub_section(sub_section: dict) -> dict:
    child_sections = parse_content_to_sections(sub_section["Content"], sequence_no=None)
    group_seq_no = next(
        (s["SequenceNo"] for s in child_sections if s.get("Type") == "NumberedSection"),
        None,
    )
    return {
        "Type":       "GroupSection",
        "SequenceNo": group_seq_no,
        "Title":      sub_section["Title"],
        "Sections":   child_sections,
    }


def parse_content_to_sections(html_content: str, sequence_no) -> list:
    """Parses a raw HTML string and delegates to the Tag-level functions."""
    container = extract_container(html_content)
    if container is None:
        return []
    if has_numbered_paragraphs(container):
        return parse_mixed_content(container, sequence_no)
    else:
        return parse_prose_only_content(container)


def extract_container(html_content: str) -> Tag | None:
    return BeautifulSoup(html_content, "html.parser").find()


# ─── Tag-level Content Parsers ────────────────────────────────────────────────

def has_numbered_paragraphs(container: Tag) -> bool:
    return any(
        is_numbered_paragraph(el)
        for el in container.children
        if isinstance(el, Tag)
    )


def parse_mixed_content(container: Tag, sequence_no) -> list:
    """
    Handles containers that mix introductory prose with numbered paragraphs.
    """
    sections = []
    pre_structures = []
    first_seen = False

    for el in container.children:
        if not isinstance(el, Tag):
            continue
        if el.name.lower() in HEADING_TAGS:
            continue

        if is_numbered_paragraph(el):
            if not first_seen and pre_structures:
                intro_seq = float(f"{sequence_no}.0") if sequence_no is not None else None
                sections.append({
                    "Type":             "Section",
                    "SequenceNo":       intro_seq,
                    "AtomicStructures": pre_structures,
                })
                pre_structures = []
            first_seen = True
            sections.append(numbered_paragraph_to_section(el))
        else:
            structures = element_to_atomic_structures(el)
            if not structures:
                continue
            if not first_seen:
                pre_structures.extend(structures)
            else:
                sections.append({
                    "Type":             "Section",
                    "SequenceNo":       None,
                    "AtomicStructures": structures,
                })

    if pre_structures:
        intro_seq = float(f"{sequence_no}.0") if sequence_no is not None else None
        sections.append({
            "Type":             "Section",
            "SequenceNo":       intro_seq,
            "AtomicStructures": pre_structures,
        })

    return sections


def parse_prose_only_content(container: Tag) -> list:
    """
    Handles containers with no numbered paragraphs.
    """
    sections = []
    seq_no = 0

    for el in container.children:
        if not isinstance(el, Tag):
            continue
        if el.name.lower() in HEADING_TAGS:
            continue
        structures = element_to_atomic_structures(el)
        if not structures:
            continue
        seq_no += 1
        sections.append({
            "Type":             "Section",
            "SequenceNo":       seq_no,
            "AtomicStructures": structures,
        })

    return sections


# ─── Tag-level Element Converters ────────────────────────────────────────────

def is_numbered_paragraph(el: Tag) -> bool:
    return "numbered-paragraph" in el.get("class", [])


def numbered_paragraph_to_section(el: Tag) -> dict:
    """
    Converts any element carrying class 'numbered-paragraph' to a
    NumberedSection dict.
    """
    heading = el.find(HEADING_TAGS)
    sequence_no = extract_paragraph_sequence_no(heading.get_text()) if heading else None
    content_wrapper = el.find("div") or el
    atomic_structures = [
        structure
        for child in content_wrapper.children
        if isinstance(child, Tag)
        for structure in element_to_atomic_structures(child)
    ]

    return {
        "Type":             "NumberedSection",
        "SequenceNo":       sequence_no,
        "AtomicStructures": atomic_structures,
    }


def element_to_atomic_structures(el: Tag) -> list:
    """
    Converts a single Tag into a flat list of AtomicStructure dicts.
    """
    tag = el.name.lower()

    if tag == "p":
        text = el.get_text(strip=True)
        return [{"Type": "Paragraph", "Content": text}] if text else []

    if tag in ("ul", "ol"):
        return build_list_items(el)

    if tag == "div":
        return [
            structure
            for child in el.children
            if isinstance(child, Tag)
            for structure in element_to_atomic_structures(child)
        ]

    return []


def build_list_items(list_el: Tag) -> list:
    items = []
    for li in list_el.find_all("li"):
        p = li.find("p")
        text = (p.get_text() if p else li.get_text()).strip()
        if text:
            items.append({"Type": "ListItem", "Content": text})
    return items


# ─── Sequence Number Helpers ──────────────────────────────────────────────────

def extract_chapter_sequence_no(title: str):
    match = re.match(r"^(\d+)\s", title.strip())
    return int(match.group(1)) if match else None


def extract_paragraph_sequence_no(text: str):
    match = re.match(r"^(\d+\.\d+)$", text.strip())
    return float(match.group(1)) if match else None
