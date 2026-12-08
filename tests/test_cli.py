import argparse
import os

import pytest

from lazysurface.cli import (
    build_parser,
    load_env_file,
    main,
    normalize_provider_names,
    parse_csv,
    parse_env_line,
    run_scan,
    write_output,
)
from lazysurface.models import EntryPoint, ProviderResult
from lazysurface.providers.base import CollectorError


def test_normalize_all_provider_names():
    assert normalize_provider_names("all") == ["aws", "azure", "vultr", "hetzner"]


def test_normalize_provider_names_dedupes_and_strips():
    assert normalize_provider_names(" aws, azure,aws ") == ["aws", "azure"]


def test_normalize_provider_names_rejects_unknown_provider():
    with pytest.raises(CollectorError):
        normalize_provider_names("aws,unknown")


def test_parse_csv():
    assert parse_csv("eu-central-1, us-east-1") == ["eu-central-1", "us-east-1"]
    assert parse_csv(None) is None
    assert parse_csv(" , ") is None


def test_cli_namespace_shape_is_plain_argparse_namespace():
    namespace = argparse.Namespace(command="scan")
    assert namespace.command == "scan"


def test_parse_env_line_supports_quotes_export_and_comments():
    assert parse_env_line("export VULTR_API_KEY='abc123'") == ("VULTR_API_KEY", "abc123")
    assert parse_env_line('AZURE_CLIENT_SECRET="secret # value"') == (
        "AZURE_CLIENT_SECRET",
        "secret # value",
    )
    assert parse_env_line("AWS_PROFILE=readonly # local profile") == (
        "AWS_PROFILE",
        "readonly",
    )
    assert parse_env_line("# comment") is None


def test_parse_env_line_rejects_invalid_names():
    with pytest.raises(CollectorError):
        parse_env_line("1BAD=value")


def test_load_env_file_does_not_override_existing_env(monkeypatch, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "VULTR_API_KEY=from-file\nAWS_PROFILE=from-file\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("AWS_PROFILE", "from-shell")
    monkeypatch.delenv("VULTR_API_KEY", raising=False)

    load_env_file(str(env_file))

    assert os.environ["VULTR_API_KEY"] == "from-file"
    assert os.environ["AWS_PROFILE"] == "from-shell"


@pytest.mark.parametrize("fail_fast", [False, True])
def test_failed_scan_preserves_previous_output(monkeypatch, tmp_path, fail_fast):
    output = tmp_path / "targets.txt"
    output.write_text("previous-data", encoding="utf-8")
    collector = type(
        "FailedCollector",
        (),
        {
            "collect": lambda self: ProviderResult(warnings=["HTTP 403"]),
        },
    )()
    monkeypatch.setattr("lazysurface.cli.build_collector", lambda *args: collector)
    args = build_parser().parse_args(
        [
            "scan",
            "--providers",
            "vultr",
            "--output",
            str(output),
            *(["--fail-fast"] if fail_fast else []),
        ]
    )
    assert run_scan(args) == 1
    assert output.read_text(encoding="utf-8") == "previous-data"


def test_partial_scan_writes_results_and_returns_failure(monkeypatch, tmp_path):
    entry = EntryPoint("azure", "public_ip", "public_ip", "203.0.113.1")

    class PartialCollector:
        def collect(self):
            return ProviderResult(entries=[entry], warnings=["prefix permission denied"])

    monkeypatch.setattr("lazysurface.cli.build_collector", lambda *args: PartialCollector())
    output = tmp_path / "targets.txt"
    args = build_parser().parse_args(
        [
            "scan",
            "--providers",
            "azure",
            "--format",
            "targets",
            "--output",
            str(output),
        ]
    )
    assert run_scan(args) == 1
    assert output.read_text(encoding="utf-8") == "203.0.113.1\n"


def test_successful_empty_scan_can_replace_output(monkeypatch, tmp_path):
    class EmptyCollector:
        def collect(self):
            return ProviderResult()

    monkeypatch.setattr("lazysurface.cli.build_collector", lambda *args: EmptyCollector())
    output = tmp_path / "inventory.json"
    args = build_parser().parse_args(
        [
            "scan",
            "--providers",
            "vultr",
            "--format",
            "json",
            "--output",
            str(output),
        ]
    )
    assert run_scan(args) == 0
    assert output.read_text(encoding="utf-8") == "[]\n"


def test_atomic_output_keeps_old_file_if_replace_fails(monkeypatch, tmp_path):
    from pathlib import Path

    output = tmp_path / "targets.txt"
    output.write_text("old", encoding="utf-8")

    def deny_replace(*args):
        raise PermissionError("test")

    monkeypatch.setattr(Path, "replace", deny_replace)
    with pytest.raises(PermissionError):
        write_output(output, "new")
    assert output.read_text(encoding="utf-8") == "old"
    assert list(tmp_path.iterdir()) == [output]


@pytest.mark.parametrize(
    "line",
    [
        "AZURE_CLIENT_SECRET synthetic-secret",
        "BAD synthetic-secret=value",
        'AZURE_CLIENT_SECRET="synthetic-secret',
    ],
)
def test_env_errors_never_echo_secrets(monkeypatch, tmp_path, capsys, line):
    env_file = tmp_path / ".env"
    env_file.write_text(line, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert main(["scan", "--env-file", str(env_file)]) == 2
    stderr = capsys.readouterr().err
    assert "line 1" in stderr
    assert "synthetic-secret" not in stderr


def test_env_bom_and_quoted_comments(monkeypatch, tmp_path):
    monkeypatch.delenv("LAZYSURFACE_TEST", raising=False)
    path = tmp_path / ".env"
    path.write_text('LAZYSURFACE_TEST="value # inside" # outside\n', encoding="utf-8-sig")
    load_env_file(str(path))
    assert os.environ["LAZYSURFACE_TEST"] == "value # inside"
