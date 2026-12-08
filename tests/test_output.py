import csv
import io
import json

import pytest

from lazysurface.models import EntryPoint
from lazysurface.output import render_csv, render_json, render_table, render_targets


def sample_entry():
    return EntryPoint(
        provider="aws",
        service="ec2",
        type="public_ip",
        value="203.0.113.10",
        region="eu-central-1",
        resource_id="i-123",
        name="prod-web",
        metadata={"state": "running"},
    )


def test_render_json_outputs_entry_dicts():
    payload = json.loads(render_json([sample_entry()]))
    assert payload[0]["provider"] == "aws"
    assert payload[0]["metadata"]["state"] == "running"


def test_render_csv_outputs_metadata_as_json_string():
    rows = list(csv.DictReader(io.StringIO(render_csv([sample_entry()]))))
    assert rows[0]["value"] == "203.0.113.10"
    assert json.loads(rows[0]["metadata"]) == {"state": "running"}


def test_render_table_has_headers_and_values():
    rendered = render_table([sample_entry()])
    assert "Provider" in rendered
    assert "203.0.113.10" in rendered


def test_render_table_empty_message():
    assert render_table([]) == "No public entrypoints found."


def test_render_targets_outputs_comma_separated_unique_targets():
    entries = [
        sample_entry(),
        EntryPoint(
            provider="vultr",
            service="dns",
            type="dns_record",
            value="203.0.113.10",
            name="api.example.com.",
        ),
        EntryPoint(
            provider="vultr",
            service="dns",
            type="domain",
            value="example.com",
        ),
        EntryPoint(
            provider="vultr",
            service="compute",
            type="public_ip",
            value="203.0.113.10",
            name="not-a-domain-label",
        ),
        EntryPoint(
            provider="azure",
            service="public_ip_prefix",
            type="public_ip_prefix",
            value="2001:db8::/48",
            name="prefix",
        ),
    ]

    assert render_targets(entries) == "203.0.113.10,api.example.com,example.com,2001:db8::/48"


@pytest.mark.parametrize(
    "value",
    [
        "999.999.999.999",
        "*.example.com",
        "api..example.com",
        "-api.example.com",
        "api_.example.com",
        "example.com/path",
        "https://example.com",
        "fe80::1%eth0",
    ],
)
def test_targets_skip_invalid_hosts(value):
    assert render_targets([EntryPoint("test", "dns", "public_dns", value)]) == ""


def test_targets_normalize_and_dedupe_ipv6_and_idna():
    values = ["2001:0db8:0:0::1", "2001:db8::1", "API.Example.COM.", "api.example.com"]
    entries = [EntryPoint("test", "dns", "public_dns", value) for value in values]
    assert render_targets(entries) == "2001:db8::1,api.example.com"


def test_wildcard_owner_does_not_hide_valid_record_target():
    entry = EntryPoint("test", "dns", "dns_record", "203.0.113.1", name="*.example.com")
    assert render_targets([entry]) == "203.0.113.1"
