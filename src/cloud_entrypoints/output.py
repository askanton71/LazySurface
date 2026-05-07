from __future__ import annotations

import csv
import io
import json
from collections.abc import Iterable

from cloud_entrypoints.models import EntryPoint

TABLE_COLUMNS = [
    ("provider", "Provider"),
    ("service", "Service"),
    ("type", "Type"),
    ("value", "Value"),
    ("region", "Region"),
    ("resource_id", "Resource ID"),
    ("name", "Name"),
]


def render_entries(entries: Iterable[EntryPoint], output_format: str) -> str:
    entry_list = list(entries)
    if output_format == "json":
        return render_json(entry_list)
    if output_format == "csv":
        return render_csv(entry_list)
    if output_format == "table":
        return render_table(entry_list)
    raise ValueError(f"Unsupported output format: {output_format}")


def render_json(entries: list[EntryPoint]) -> str:
    return json.dumps([entry.to_dict() for entry in entries], indent=2, sort_keys=True)


def render_csv(entries: list[EntryPoint]) -> str:
    buffer = io.StringIO()
    fieldnames = [
        "provider",
        "service",
        "type",
        "value",
        "region",
        "resource_id",
        "name",
        "metadata",
    ]
    writer = csv.DictWriter(buffer, fieldnames=fieldnames)
    writer.writeheader()
    for entry in entries:
        row = entry.to_dict()
        row["metadata"] = json.dumps(row["metadata"], sort_keys=True)
        writer.writerow(row)
    return buffer.getvalue().rstrip("\r\n")


def render_table(entries: list[EntryPoint]) -> str:
    if not entries:
        return "No public entrypoints found."

    rows = []
    for entry in entries:
        entry_dict = entry.to_dict()
        rows.append([_clip(_display(entry_dict.get(key))) for key, _label in TABLE_COLUMNS])

    headers = [label for _key, label in TABLE_COLUMNS]
    widths = [
        max(len(headers[index]), *(len(row[index]) for row in rows))
        for index in range(len(TABLE_COLUMNS))
    ]
    separator = "  ".join("-" * width for width in widths)
    lines = [
        "  ".join(headers[index].ljust(widths[index]) for index in range(len(headers))),
        separator,
    ]
    for row in rows:
        lines.append("  ".join(row[index].ljust(widths[index]) for index in range(len(row))))
    return "\n".join(lines)


def _display(value: object) -> str:
    if value is None:
        return ""
    return str(value)


def _clip(value: str, max_length: int = 96) -> str:
    if len(value) <= max_length:
        return value
    return f"{value[: max_length - 3]}..."

