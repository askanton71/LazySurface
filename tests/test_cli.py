import argparse
import os

import pytest

from lazysurface.cli import load_env_file, normalize_provider_names, parse_csv, parse_env_line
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
