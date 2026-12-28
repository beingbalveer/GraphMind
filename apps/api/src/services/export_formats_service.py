"""Downloadable export format builders (FEATURE_RESEARCH §7.5).

Consumes the allowlisted :class:`WorkspaceExportResponse` built by
:class:`WorkspaceExportService` and renders:

* Obsidian-compatible Markdown outline with ``[[wikilinks]]``;
* a pure-Python PDF study guide (valid PDF 1.4, parseable by ``pypdf``);
* an Anki ``.apkg`` deck (zip with a valid minimal ``collection.anki2`` SQLite
  database and ``media`` manifest);
* a sanitized Mermaid ``graph TD`` diagram.

No external service or new third-party dependency is required. Internal
metadata, storage paths, embeddings and credentials never enter the archive,
so none of them can leak into an export.
"""

from __future__ import annotations

import io
import json
import re
import sqlite3
import zipfile
from dataclasses import dataclass
from datetime import timezone
from typing import Dict, Iterable, List

from schemas.export import (
    ExportConcept,
    ExportNode,
    WorkspaceExportResponse,
)

SUPPORTED_EXPORT_FORMATS = ("markdown", "pdf", "apkg", "mermaid")


class ExportFormatError(ValueError):
    """Raised when an unsupported export format is requested."""


@dataclass(frozen=True)
class ExportArtifact:
    content: bytes
    media_type: str
    filename: str


def _slug(value: str, fallback: str = "graphmind_workspace") -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", (value or "").strip().lower()).strip("_")
    return (slug or fallback)[:64]


def _one_line(value: str, limit: int = 160) -> str:
    clean = " ".join((value or "").split())
    if len(clean) <= limit:
        return clean
    return clean[: max(0, limit - 1)].rstrip() + "…"


def _wikilink_target(value: str) -> str:
    cleaned = re.sub(r"[\[\]|#^\n\r]+", " ", value or "")
    cleaned = " ".join(cleaned.split()).strip()
    return cleaned[:120] or "Untitled"


def _node_link(node: ExportNode) -> str:
    return f"[[Node-{node.id[:8]}]]"


def _concept_link(concept: ExportConcept) -> str:
    return f"[[{_wikilink_target(concept.name)}]]"


# ---------------------------------------------------------------------------
# Obsidian-compatible Markdown outline
# ---------------------------------------------------------------------------
def build_markdown_outline(export: WorkspaceExportResponse) -> str:
    workspace = export.workspace
    lines: List[str] = []
    lines.append("---")
    lines.append(f"title: \"{_one_line(workspace.name, 120).replace(chr(34), chr(39))}\"")
    lines.append(f"exported_at: {export.exported_at.astimezone(timezone.utc).isoformat()}")
    lines.append(f"export_version: \"{export.export_version}\"")
    lines.append("---")
    lines.append("")
    lines.append(f"# {workspace.name}")
    lines.append("")
    lines.append("> Exported from GraphMind — Obsidian-compatible workspace outline.")
    if workspace.description:
        lines.append("")
        lines.append(workspace.description)
    lines.append("")
    lines.append("## Workspace overview")
    lines.append("")
    lines.append(f"- Nodes: {export.counts.nodes}")
    lines.append(f"- Edges: {export.counts.edges}")
    lines.append(f"- Concepts: {export.counts.concepts}")
    lines.append(f"- Flashcards: {export.counts.flashcards}")
    lines.append(f"- Files: {export.counts.files}")
    lines.append("")

    if export.concepts:
        lines.append("## Concepts")
        lines.append("")
        for concept in export.concepts:
            summary = f" — {_one_line(concept.description)}" if concept.description else ""
            lines.append(
                f"- {_concept_link(concept)} (`{concept.mastery_level}`, "
                f"confidence {concept.confidence_score:.2f}){summary}"
            )
        lines.append("")

    nodes_by_id: Dict[str, ExportNode] = {node.id: node for node in export.nodes}
    children: Dict[str, List[ExportNode]] = {}
    roots: List[ExportNode] = []
    for node in export.nodes:
        if node.parent_id and node.parent_id in nodes_by_id:
            children.setdefault(node.parent_id, []).append(node)
        else:
            roots.append(node)

    lines.append("## Graph outline")
    lines.append("")
    if not export.nodes:
        lines.append("_This workspace has no graph nodes yet._")
        lines.append("")

    visited: set[str] = set()

    def render_node(node: ExportNode, depth: int) -> None:
        if node.id in visited:
            return
        visited.add(node.id)
        heading = "#" * min(depth + 3, 6)
        lines.append(f"{heading} {_node_link(node)}")
        lines.append("")
        lines.append(f"- Role: `{node.role}`")
        if node.parent_id and node.parent_id in nodes_by_id:
            lines.append(f"- Parent: {_node_link(nodes_by_id[node.parent_id])}")
        if node.provider or node.model:
            lines.append(f"- Model: `{node.provider or 'unknown'}` / `{node.model or 'unknown'}`")
        lines.append("")
        if node.content.strip():
            lines.append(node.content.strip())
            lines.append("")
        for child in children.get(node.id, []):
            render_node(child, depth + 1)

    for root in roots:
        render_node(root, 0)
    # Defensive: render any nodes only reachable through cycles/unknown parents.
    for node in export.nodes:
        if node.id not in visited:
            render_node(node, 0)

    if export.edges:
        lines.append("## Connections")
        lines.append("")
        for edge in export.edges:
            source = nodes_by_id.get(edge.source_id)
            target = nodes_by_id.get(edge.target_id)
            if source and target:
                lines.append(
                    f"- {_node_link(source)} --> {_node_link(target)} (`{edge.relation_type}`)"
                )
        lines.append("")

    if export.flashcards:
        lines.append("## Flashcards")
        lines.append("")
        for index, card in enumerate(export.flashcards, 1):
            lines.append(f"### Card {index}")
            lines.append("")
            lines.append(f"**Question:** {card.question}")
            lines.append("")
            lines.append(f"**Answer:** {card.answer}")
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------------------
# Minimal pure-Python PDF study guide
# ---------------------------------------------------------------------------
PAGE_WIDTH = 595
PAGE_HEIGHT = 842
MARGIN_X = 50
MARGIN_TOP = 60
MARGIN_BOTTOM = 52
LINE_HEIGHT = 14
FONT_SIZE = 11
MAX_LINES_PER_PAGE = int((PAGE_HEIGHT - MARGIN_TOP - MARGIN_BOTTOM) / LINE_HEIGHT)


def _wrap_text(value: str, width: int = 92) -> List[str]:
    result: List[str] = []
    for raw_line in (value or "").replace("\r", "").split("\n"):
        line = raw_line.rstrip()
        if not line:
            result.append("")
            continue
        if len(line) <= width:
            result.append(line)
            continue
        current = ""
        for word in line.split(" "):
            if not word:
                continue
            if len(word) > width:
                if current:
                    result.append(current)
                    current = ""
                for start in range(0, len(word), width):
                    result.append(word[start : start + width])
                continue
            candidate = f"{current} {word}".strip()
            if len(candidate) <= width:
                current = candidate
            else:
                result.append(current)
                current = word
        if current:
            result.append(current)
    return result


def _pdf_escape_line(text: str) -> bytes:
    encoded = text.encode("cp1252", errors="replace")
    out = bytearray()
    for byte in encoded:
        if byte in (0x28, 0x29, 0x5C):  # ( ) backslash
            out.append(0x5C)
            out.append(byte)
        elif byte < 32:
            out.append(32)
        else:
            out.append(byte)
    return bytes(out)


def build_study_guide_pdf(export: WorkspaceExportResponse) -> bytes:
    workspace = export.workspace
    lines: List[str] = []
    lines.append(workspace.name)
    lines.append("GraphMind Study Guide")
    lines.append("")
    lines.append(f"Exported: {export.exported_at.astimezone(timezone.utc).isoformat()}")
    lines.append(
        f"Contents: {export.counts.nodes} nodes, {export.counts.concepts} concepts, "
        f"{export.counts.flashcards} flashcards"
    )
    if workspace.description:
        lines.append("")
        lines.extend(_wrap_text(workspace.description))

    if export.concepts:
        lines.append("")
        lines.append("Concepts")
        for concept in export.concepts:
            lines.append("")
            lines.append(f"- {concept.name} [{concept.mastery_level}]")
            if concept.description:
                for wrapped in _wrap_text(concept.description, 88):
                    lines.append(f"  {wrapped}")

    if export.nodes:
        lines.append("")
        lines.append("Study Notes")
        for node in export.nodes:
            lines.append("")
            role = node.role.upper()
            parent = f" (parent {node.parent_id[:8]})" if node.parent_id else ""
            lines.append(f"[{role}] Node {node.id[:8]}{parent}")
            for wrapped in _wrap_text(node.content, 88):
                lines.append(wrapped)

    if export.flashcards:
        lines.append("")
        lines.append("Flashcards")
        for index, card in enumerate(export.flashcards, 1):
            lines.append("")
            lines.append(f"Q{index}: {card.question}")
            lines.append(f"A{index}: {card.answer}")

    wrapped_lines: List[str] = []
    for line in lines:
        wrapped_lines.extend(_wrap_text(line) or [""])

    pages = [
        wrapped_lines[i : i + MAX_LINES_PER_PAGE]
        for i in range(0, max(len(wrapped_lines), 1), MAX_LINES_PER_PAGE)
    ]
    if not pages:
        pages = [[]]

    # Object layout: 1 Catalog, 2 Pages, 3 Font, then Page/Content pairs.
    objects: List[bytes] = []
    page_object_numbers = [4 + index * 2 for index in range(len(pages))]
    kids = " ".join(f"{number} 0 R" for number in page_object_numbers)
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode("ascii"))
    objects.append(
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
    )

    for page_number, page_lines in enumerate(pages):
        content_obj_number = 4 + page_number * 2 + 1
        stream = bytearray()
        stream.extend(b"BT\n")
        stream.extend(f"/F1 {FONT_SIZE} Tf\n".encode("ascii"))
        stream.extend(f"{LINE_HEIGHT} TL\n".encode("ascii"))
        stream.extend(f"{MARGIN_X} {PAGE_HEIGHT - MARGIN_TOP} Td\n".encode("ascii"))
        for line in page_lines:
            escaped = _pdf_escape_line(line)
            stream.extend(b"(" + escaped + b") Tj\n")
            stream.extend(b"T*\n")
        stream.extend(b"ET\n")
        page_obj = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_WIDTH} {PAGE_HEIGHT}] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_obj_number} 0 R >>"
        ).encode("ascii")
        objects.append(page_obj)
        objects.append(
            b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n"
            + bytes(stream)
            + b"endstream"
        )

    output = bytearray()
    output.extend(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for index, body in enumerate(objects, 1):
        offsets.append(len(output))
        output.extend(f"{index} 0 obj\n".encode("ascii"))
        output.extend(body)
        output.extend(b"\nendobj\n")
    xref_offset = len(output)
    output.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    output.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        output.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    output.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(output)


# ---------------------------------------------------------------------------
# Anki .apkg generator
# ---------------------------------------------------------------------------
ANKI_SCHEMA = """
CREATE TABLE col (
  id integer primary key, crt integer not null, mod integer not null,
  scm integer not null, ver integer not null, dty integer not null,
  usn integer not null, ls integer not null, conf text not null,
  models text not null, decks text not null, dconf text not null, tags text not null
);
CREATE TABLE notes (
  id integer primary key, guid text not null, mid integer not null,
  mod integer not null, usn integer not null, tags text not null,
  flds text not null, sfld integer not null, csum integer not null,
  flags integer not null, data text not null
);
CREATE TABLE cards (
  id integer primary key, nid integer not null, did integer not null,
  ord integer not null, mod integer not null, usn integer not null,
  type integer not null, queue integer not null, due integer not null,
  ivl integer not null, factor integer not null, reps integer not null,
  lapses integer not null, left integer not null, odue integer not null,
  odid integer not null, flags integer not null, data text not null
);
CREATE TABLE revlog (
  id integer primary key, cid integer not null, usn integer not null,
  ease integer not null, ivl integer not null, lastIvl integer not null,
  factor integer not null, time integer not null, type integer not null
);
CREATE TABLE graves (
  usn integer not null, oid integer not null, type integer not null
);
CREATE INDEX ix_notes_usn on notes (usn);
CREATE INDEX ix_cards_usn on cards (usn);
CREATE INDEX ix_revlog_usn on revlog (usn);
CREATE INDEX ix_cards_nid on cards (nid);
CREATE INDEX ix_cards_sched on cards (did, queue, due);
CREATE INDEX ix_revlog_cid on revlog (cid);
CREATE INDEX ix_notes_csum on notes (csum);
"""


def _anki_guid(card_id: str, index: int) -> str:
    import hashlib

    return hashlib.sha1(f"{card_id}:{index}".encode("utf-8")).hexdigest()[:10]


def _anki_csum(front: str) -> int:
    import hashlib

    plain = re.sub(r"<[^>]+>", "", front).strip()
    return int(hashlib.sha1(plain.encode("utf-8")).hexdigest()[:8], 16)


def build_apkg(export: WorkspaceExportResponse) -> bytes:
    model_id = 1700000000000
    deck_id = 1
    timestamp = int(export.exported_at.timestamp())
    mod_ms = timestamp * 1000
    models = {
        str(model_id): {
            "id": model_id,
            "name": "GraphMind",
            "type": 0,
            "mod": timestamp,
            "usn": 0,
            "sortf": 0,
            "did": deck_id,
            "tmpls": [
                {
                    "name": "Card 1",
                    "ord": 0,
                    "qfmt": "{{Front}}",
                    "afmt": "{{Back}}",
                    "did": None,
                    "bqfmt": "",
                    "bafmt": "",
                    "bfont": "",
                    "bsize": 0,
                }
            ],
            "flds": [
                {"name": "Front", "ord": 0, "sticky": False, "rtl": False, "font": "Arial", "size": 20, "media": []},
                {"name": "Back", "ord": 1, "sticky": False, "rtl": False, "font": "Arial", "size": 20, "media": []},
            ],
            "css": ".card { font-family: arial; font-size: 20px; text-align: center; color: black; background-color: white; }",
            "latexPre": "\\documentclass[12pt]{article}\n\\begin{document}",
            "latexPost": "\\end{document}",
            "tags": [],
            "vers": [],
        }
    }
    decks = {
        str(deck_id): {
            "id": deck_id,
            "name": "GraphMind",
            "mod": timestamp,
            "usn": 0,
            "lrnToday": [0, 0],
            "revToday": [0, 0],
            "newToday": [0, 0],
            "timeToday": [0, 0],
            "collapsed": False,
            "browserCollapsed": False,
            "desc": "",
            "dyn": 0,
            "conf": 1,
            "extendNew": 10,
            "extendRev": 50,
        }
    }

    conn = sqlite3.connect(":memory:")
    try:
        conn.executescript(ANKI_SCHEMA)
        conn.execute(
            "INSERT INTO col (id, crt, mod, scm, ver, dty, usn, ls, conf, models, decks, dconf, tags) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                1,
                timestamp,
                mod_ms,
                mod_ms,
                11,
                0,
                0,
                0,
                "{}",
                json.dumps(models),
                json.dumps(decks),
                "{}",
                "{}",
            ),
        )
        base_id = timestamp * 1000
        for index, card in enumerate(export.flashcards):
            note_id = base_id + index + 1
            card_id = base_id + 500000 + index + 1
            front = card.question.strip() or "Question"
            back = card.answer.strip() or "Answer"
            fields = f"{front}\x1f{back}"
            conn.execute(
                "INSERT INTO notes (id, guid, mid, mod, usn, tags, flds, sfld, csum, flags, data) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    note_id,
                    _anki_guid(card.id, index),
                    model_id,
                    timestamp,
                    0,
                    "",
                    fields,
                    front,
                    _anki_csum(front),
                    0,
                    "",
                ),
            )
            conn.execute(
                "INSERT INTO cards (id, nid, did, ord, mod, usn, type, queue, due, ivl, factor, "
                "reps, lapses, left, odue, odid, flags, data) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    card_id,
                    note_id,
                    deck_id,
                    0,
                    timestamp,
                    0,
                    0,
                    0,
                    index + 1,
                    0,
                    2500,
                    0,
                    0,
                    0,
                    0,
                    0,
                    0,
                    "",
                ),
            )
        conn.commit()
        db_bytes = conn.serialize()
    finally:
        conn.close()

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("collection.anki2", db_bytes)
        archive.writestr("media", "{}")
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# Mermaid diagram
# ---------------------------------------------------------------------------
def _mermaid_label(text: str, limit: int = 80) -> str:
    compact = " ".join((text or "").split()) or "Untitled"
    if len(compact) > limit:
        compact = compact[: limit - 1].rstrip() + "…"
    replacements = {
        "&": "&amp;",
        '"': "&quot;",
        "<": "&lt;",
        ">": "&gt;",
        "[": "(",
        "]": ")",
        "{": "(",
        "}": ")",
        "|": "/",
        "\n": " ",
    }
    for source, target in replacements.items():
        compact = compact.replace(source, target)
    return compact


def build_mermaid(export: WorkspaceExportResponse) -> str:
    nodes = sorted(export.nodes, key=lambda node: (node.created_at, node.id))
    node_index = {node.id: index for index, node in enumerate(nodes)}
    lines: List[str] = ["graph TD"]
    if not nodes:
        lines.append('  empty["No nodes in this workspace"]')
    for node in nodes:
        index = node_index[node.id]
        role = node.role.capitalize()
        label = f"{role}: {_one_line(node.content, 70) or node.id[:8]}"
        lines.append(f'  n{index}["{_mermaid_label(label)}"]')
    seen_edges: set[tuple[int, int]] = set()
    for edge in export.edges:
        if edge.source_id not in node_index or edge.target_id not in node_index:
            continue
        pair = (node_index[edge.source_id], node_index[edge.target_id])
        if pair in seen_edges:
            continue
        seen_edges.add(pair)
        lines.append(f"  n{pair[0]} --> n{pair[1]}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Public dispatcher
# ---------------------------------------------------------------------------
def build_export_artifact(
    export: WorkspaceExportResponse, fmt: str
) -> ExportArtifact:
    normalized = (fmt or "").strip().lower()
    slug = _slug(export.workspace.name)
    if normalized == "markdown":
        return ExportArtifact(
            content=build_markdown_outline(export).encode("utf-8"),
            media_type="text/markdown; charset=utf-8",
            filename=f"{slug}_notes.md",
        )
    if normalized == "pdf":
        return ExportArtifact(
            content=build_study_guide_pdf(export),
            media_type="application/pdf",
            filename=f"{slug}_study_guide.pdf",
        )
    if normalized == "apkg":
        return ExportArtifact(
            content=build_apkg(export),
            media_type="application/octet-stream",
            filename=f"{slug}_flashcards.apkg",
        )
    if normalized == "mermaid":
        return ExportArtifact(
            content=build_mermaid(export).encode("utf-8"),
            media_type="text/plain; charset=utf-8",
            filename=f"{slug}_graph.mmd",
        )
    raise ExportFormatError(
        f"Unsupported export format '{fmt}'. Use one of: {', '.join(SUPPORTED_EXPORT_FORMATS)}."
    )


def iter_supported_formats() -> Iterable[str]:
    return SUPPORTED_EXPORT_FORMATS
