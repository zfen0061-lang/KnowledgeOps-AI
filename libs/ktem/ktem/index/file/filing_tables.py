"""Recover aligned evidence from the original cells of financial tables."""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from kotaemon.base import Document

from .filing_scope import mentioned_dates


YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
SCALE = re.compile(r"\b(?:in|amounts in)\s+(thousands|millions|billions)\b", re.I)
AMOUNT = re.compile(r"(?:[-−]?\$?\s*\d[\d,]*(?:\.\d+)?%?|\(\$?\s*\d[\d,]*(?:\.\d+)?\))")
DURATION = re.compile(
    r"\b(?:three|six|nine|twelve|years?)(?:\s+months?)?\s+ended\b", re.I
)
CONTINUED = re.compile(r"\bcontinued\b", re.I)


@dataclass(frozen=True)
class SourceTable:
    cells: list[list[str]]
    locator: str
    page: str | None = None
    title: str = ""


def clean(text):
    return " ".join((text or "").split())


def html_tables(path):
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(
        path.read_text(encoding="utf-8-sig", errors="replace"), "html.parser"
    )
    for index, table in enumerate(soup.find_all("table"), 1):
        if table.find("table"):
            continue
        rows, active = [], {}
        try:
            for row in table.find_all("tr"):
                slots = {}
                for column, (remaining, value) in list(active.items()):
                    slots[column] = value
                    if remaining == 1:
                        del active[column]
                    else:
                        active[column] = (remaining - 1, value)
                column = 0
                for cell in row.find_all(["th", "td"], recursive=False):
                    while column in slots:
                        column += 1
                    width = int(cell.get("colspan", 1))
                    height = int(cell.get("rowspan", 1))
                    if not 0 < width <= 60 or not 0 < height <= 1000:
                        raise ValueError("Invalid table span")
                    value = clean(cell.get_text(" ", strip=True))
                    for slot in range(column, column + width):
                        if slot in slots:
                            raise ValueError("Overlapping table cells")
                        slots[slot] = value
                        if height > 1:
                            active[slot] = (height - 1, value)
                    column += width
                if slots:
                    rows.append([slots.get(col, "") for col in range(max(slots) + 1)])
        except ValueError:
            continue
        caption = table.find("caption")
        preceding = table.find_previous_sibling()
        title = clean(caption.get_text(" ", strip=True)) if caption else ""
        if preceding:
            nearby = clean(preceding.get_text(" ", strip=True))
            if len(nearby) <= 180 and (
                SCALE.search(nearby) or CONTINUED.search(nearby)
            ):
                title = clean(f"{nearby} {title}")
        yield SourceTable(rows, f"html:table:{index}", title=title)


def docx_tables(path):
    from docx import Document as WordDocument

    for number, table in enumerate(WordDocument(path).tables, 1):
        rows = [[clean(cell.text) for cell in row.cells] for row in table.rows]
        yield SourceTable(rows, f"docx:table:{number}")


def pdf_tables(path):
    import fitz

    with fitz.open(path) as pdf:
        for page in pdf:
            label = page.get_label() or str(page.number + 1)
            for index, table in enumerate(page.find_tables().tables, 1):
                rows = [[clean(cell) for cell in row] for row in table.extract()]
                if table.header.external and table.header.names:
                    rows.insert(0, [clean(value) for value in table.header.names])
                above = fitz.Rect(
                    0, max(0, table.bbox[1] - 80), page.rect.width, table.bbox[1]
                )
                nearby = [
                    clean(line) for line in page.get_text(clip=above).splitlines()
                ]
                title = " ".join(
                    line
                    for line in nearby
                    if len(line) <= 150
                    and (
                        SCALE.search(line)
                        or CONTINUED.search(line)
                        or "consolidated " in line.casefold()
                    )
                )
                yield SourceTable(
                    rows, f"pdf:{page.number + 1}:table:{index}", label, title
                )


def _headers(rows):
    for index, row in enumerate(rows[:12]):
        if sum(bool(YEAR.search(cell)) for cell in row[1:]) < 1:
            continue
        if any(AMOUNT.fullmatch(cell) and not YEAR.fullmatch(cell) for cell in row[1:]):
            continue
        columns = {}
        for column, value in enumerate(row[1:], 1):
            years = YEAR.findall(value)
            if len(years) != 1:
                continue
            dates = mentioned_dates(value)
            previous = " ".join(
                line[column] for line in rows[:index] if len(line) > column
            )
            durations = tuple(
                dict.fromkeys(match[0] for match in DURATION.finditer(previous))
            )
            if len(durations) <= 1:
                columns[column] = (
                    next(iter(dates)) if len(dates) == 1 else years[0],
                    durations[0] if durations else "",
                )
        if columns:
            return index, columns
    return None


def _table_text(rows):
    return "\n".join(" | ".join(row) for row in rows)


def table_documents(tables, metadata):
    """Build deterministic row IDs and leave ambiguous values in original prose."""
    scope = metadata["file_id"]
    parents, children, seen = [], [], set()
    prior = None
    for table in tables:
        if not table.cells:
            continue
        mapping = _headers(table.cells)
        width = max(map(len, table.cells))
        page = table.page
        header_end = mapping[0] + 4 if mapping else 3
        unit_text = " ".join(
            [table.title] + [" ".join(row) for row in table.cells[:header_end]]
        )
        unit_match = SCALE.search(unit_text)
        unit = unit_match[1].lower() if unit_match else ""
        if mapping is None and prior and CONTINUED.search(table.title):
            prior_page, prior_width, columns, prior_unit = prior
            if (
                page
                and page.isdecimal()
                and prior_page == int(page) - 1
                and width == prior_width
            ):
                mapping = -1, columns
                unit = unit or prior_unit
        if mapping is None:
            prior = None
            continue
        after, columns = mapping
        prior = (int(page) if page and page.isdecimal() else None, width, columns, unit)
        parent_id = str(uuid5(NAMESPACE_URL, f"{scope}:{table.locator}"))
        source = {
            **metadata,
            "table_id": parent_id,
            "source_locator": table.locator,
            "unit": unit,
            **({"page_label": page} if page else {}),
        }
        if table.locator.startswith("pdf:"):
            source["physical_page"] = int(table.locator.split(":")[1])
        table_children = []
        for row_index, row in enumerate(table.cells[after + 1 :], after + 1):
            if (
                not row
                or not row[0]
                or len(row[0]) > 160
                or not re.search(r"[A-Za-z]", row[0])
            ):
                continue
            values = []
            for column, (period, duration) in columns.items():
                if len(row) > column and AMOUNT.fullmatch(row[column]):
                    value = row[column]
                    if len(row) > column + 1 and row[column + 1] == "%":
                        value += "%"
                    values.append((period, duration, value))
            values = list(dict.fromkeys(values))
            if not values:
                continue
            identity = (page, row[0].casefold(), unit, tuple(values), table.title)
            if identity in seen:
                continue
            seen.add(identity)
            child_id = str(uuid5(NAMESPACE_URL, f"{parent_id}:row:{row_index}"))
            lines = [
                f"{row[0]} | {period} {duration} | {amount}".replace("  |", " |")
                for period, duration, amount in values
            ]
            context = clean(
                f"{table.title} {'Reported scale: ' + unit if unit else ''}"
            )
            table_children.append(
                Document(
                    text="\n".join(([context] if context else []) + lines),
                    id_=child_id,
                    metadata={
                        **source,
                        "type": "table",
                        "chunk_type": "table_row",
                        "parent_id": parent_id,
                        "metric": row[0],
                        "period": ", ".join(dict.fromkeys(v[0] for v in values)),
                        "cells_json": json.dumps(values),
                        "table_row": row_index + 1,
                    },
                )
            )
        if table_children:
            parent_text = "\n".join(
                filter(None, (table.title, _table_text(table.cells)))
            )
            parents.append(
                Document(
                    text=parent_text,
                    id_=parent_id,
                    metadata={
                        **source,
                        "chunk_type": "table_parent",
                        "header_lines": after + 1 + bool(table.title),
                        "has_title": bool(table.title),
                    },
                )
            )
            children.extend(table_children)
    return parents, children


def extract_filing_tables(path, metadata):
    readers = {
        ".htm": html_tables,
        ".html": html_tables,
        ".pdf": pdf_tables,
        ".docx": docx_tables,
    }
    if not isinstance(path, Path) or path.suffix.lower() not in readers:
        return [], []
    return table_documents(readers[path.suffix.lower()](path), metadata)
