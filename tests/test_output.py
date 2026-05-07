import csv
import io
import json

from cloud_entrypoints.models import EntryPoint
from cloud_entrypoints.output import render_csv, render_json, render_table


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

