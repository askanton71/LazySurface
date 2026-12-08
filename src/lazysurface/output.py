from __future__ import annotations

import csv
import io
import ipaddress
import json
import re
from collections.abc import Iterable

from lazysurface.models import EntryPoint

TABLE_COLUMNS = [
    ("provider", "Provider"),
    ("service", "Service"),
    ("type", "Type"),
    ("value", "Value"),
    ("region", "Region"),
    ("resource_id", "Resource ID"),
    ("name", "Name"),
]

TARGET_TYPES = {
    "domain",
    "dns_record",
    "public_dns",
    "public_ip",
    "public_ip_prefix",
    "public_ipv6",
}
HOST_LABEL_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", re.ASCII)


def render_entries(entries: Iterable[EntryPoint], output_format: str) -> str:
    entry_list = list(entries)
    if output_format == "json":
        return render_json(entry_list)
    if output_format == "csv":
        return render_csv(entry_list)
    if output_format == "targets":
        return render_targets(entry_list)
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


def render_targets(entries: list[EntryPoint]) -> str:
    targets: list[str] = []
    seen: set[str] = set()

    for entry in entries:
        for value in _entry_targets(entry):
            target = _normalize_target(value)
            if not target or target.lower() in seen:
                continue
            seen.add(target.lower())
            targets.append(target)

    return ",".join(targets)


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


def _entry_targets(entry: EntryPoint) -> list[str | None]:
    if entry.type not in TARGET_TYPES:
        return []

    values = [entry.value]
    if entry.type == "dns_record":
        values.insert(0, entry.name)
    return values


def _normalize_target(value: object) -> str | None:
    if not isinstance(value, str):
        return None

    target = value.strip().strip('"').rstrip(".")
    if not target or "%" in target:
        return None
    try:
        if "/" in target:
            return str(ipaddress.ip_network(target, strict=False))
        return str(ipaddress.ip_address(target))
    except ValueError:
        pass

    if any(character in target for character in "/*:%"):
        return None
    try:
        hostname = target.encode("idna").decode("ascii").lower()
    except UnicodeError:
        return None
    labels = hostname.split(".")
    if (
        len(hostname) > 253
        or len(labels) < 2
        or labels[-1].isdigit()
        or not all(HOST_LABEL_RE.fullmatch(label) for label in labels)
    ):
        return None
    return hostname
