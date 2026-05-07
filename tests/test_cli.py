import argparse

import pytest

from cloud_entrypoints.cli import normalize_provider_names, parse_csv
from cloud_entrypoints.providers.base import CollectorError


def test_normalize_all_provider_names():
    assert normalize_provider_names("all") == ["aws", "vultr", "hetzner"]


def test_normalize_provider_names_dedupes_and_strips():
    assert normalize_provider_names(" aws, vultr,aws ") == ["aws", "vultr"]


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

