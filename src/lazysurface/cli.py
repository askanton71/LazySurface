from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

from lazysurface.models import EntryPoint
from lazysurface.output import render_entries
from lazysurface.providers.aws import AwsCollector
from lazysurface.providers.azure import AzureCollector
from lazysurface.providers.base import CollectorError
from lazysurface.providers.hetzner import HetznerCollector
from lazysurface.providers.vultr import VultrCollector

SUPPORTED_PROVIDERS = ("aws", "azure", "vultr", "hetzner")
DEFAULT_ENV_FILE = ".env"


def main(argv: list[str] | None = None) -> int:
    try:
        load_env_file(preparse_env_file(argv))
    except CollectorError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "scan":
        return run_scan(args)

    parser.print_help(sys.stderr)
    return 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lazysurface",
        description="Collect public cloud entrypoints through provider APIs.",
    )
    parser.add_argument("--version", action="version", version="LazySurface 0.1.0")
    subparsers = parser.add_subparsers(dest="command")

    scan = subparsers.add_parser("scan", help="Collect public entrypoints.")
    scan.add_argument(
        "--env-file",
        default=DEFAULT_ENV_FILE,
        help="Load provider credentials and defaults from this env file if it exists.",
    )
    scan.add_argument(
        "--providers",
        default="aws,azure,vultr,hetzner",
        help="Comma-separated providers: aws,azure,vultr,hetzner or all.",
    )
    scan.add_argument("--format", choices=("table", "json", "csv", "targets"), default="table")
    scan.add_argument("--output", "-o", help="Write output to a file instead of stdout.")
    scan.add_argument("--fail-fast", action="store_true", help="Stop on the first provider error.")
    scan.add_argument("--timeout", type=float, default=30.0, help="HTTP API timeout in seconds.")

    scan.add_argument("--aws-profile", default=os.getenv("AWS_PROFILE"))
    scan.add_argument(
        "--aws-regions",
        default=os.getenv("AWS_REGIONS") or os.getenv("AWS_REGION"),
        help="Comma-separated AWS regions. Defaults to all EC2 regions visible to boto3.",
    )
    scan.add_argument(
        "--azure-subscriptions",
        default=os.getenv("AZURE_SUBSCRIPTION_IDS") or os.getenv("AZURE_SUBSCRIPTION_ID"),
        help="Comma-separated Azure subscription IDs. Defaults to subscriptions visible to Azure.",
    )

    scan.add_argument("--vultr-token", default=os.getenv("VULTR_API_KEY"))
    scan.add_argument("--hetzner-token", default=os.getenv("HETZNER_TOKEN"))
    scan.add_argument("--hetzner-dns-token", default=os.getenv("HETZNER_DNS_TOKEN"))
    return parser


def run_scan(args: argparse.Namespace) -> int:
    try:
        provider_names = normalize_provider_names(args.providers)
    except CollectorError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    entries: list[EntryPoint] = []
    warnings: list[str] = []

    for provider_name in provider_names:
        try:
            collector = build_collector(provider_name, args)
            result = collector.collect()
        except CollectorError as exc:
            if args.fail_fast:
                print(f"error: {exc}", file=sys.stderr)
                return 1
            warnings.append(str(exc))
            continue
        except Exception as exc:  # pragma: no cover - final safety net for CLI UX
            if args.fail_fast:
                print(f"error: {provider_name}: {exc}", file=sys.stderr)
                return 1
            warnings.append(f"{provider_name}: {exc}")
            continue

        entries.extend(result.entries)
        warnings.extend(result.warnings)
        if args.fail_fast and result.warnings:
            for warning in result.warnings:
                print(f"error: {warning}", file=sys.stderr)
            return 1

    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)

    if warnings and not entries:
        print(
            "error: collection failed without usable results; output file unchanged",
            file=sys.stderr,
        )
        return 1

    rendered = render_entries(entries, args.format)
    if args.output:
        try:
            write_output(Path(args.output), rendered + "\n")
        except OSError:
            print("error: could not write output file", file=sys.stderr)
            return 1
    else:
        print(rendered)

    return 1 if warnings else 0


def write_output(path: Path, content: str) -> None:
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write(content)
        temporary_path.replace(path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def normalize_provider_names(value: str) -> list[str]:
    requested = [item.strip().lower() for item in value.split(",") if item.strip()]
    if not requested or requested == ["all"]:
        return list(SUPPORTED_PROVIDERS)

    unknown = sorted(set(requested) - set(SUPPORTED_PROVIDERS))
    if unknown:
        raise CollectorError(f"unsupported provider(s): {', '.join(unknown)}")

    deduped: list[str] = []
    for item in requested:
        if item not in deduped:
            deduped.append(item)
    return deduped


def build_collector(provider_name: str, args: argparse.Namespace):
    if provider_name == "aws":
        return AwsCollector(
            profile=args.aws_profile,
            regions=parse_csv(args.aws_regions),
        )
    if provider_name == "azure":
        return AzureCollector(subscription_ids=parse_csv(args.azure_subscriptions))
    if provider_name == "vultr":
        if not args.vultr_token:
            raise CollectorError("vultr: missing VULTR_API_KEY or --vultr-token; skipped")
        return VultrCollector(token=args.vultr_token, timeout=args.timeout)
    if provider_name == "hetzner":
        if not args.hetzner_token:
            raise CollectorError("hetzner: missing HETZNER_TOKEN or --hetzner-token; skipped")
        return HetznerCollector(
            cloud_token=args.hetzner_token,
            dns_token=args.hetzner_dns_token,
            timeout=args.timeout,
        )
    raise CollectorError(f"unsupported provider: {provider_name}")


def parse_csv(value: str | None) -> list[str] | None:
    if not value:
        return None
    items = [item.strip() for item in value.split(",") if item.strip()]
    return items or None


def preparse_env_file(argv: list[str] | None = None) -> str | None:
    parser = argparse.ArgumentParser(add_help=False)
    subparsers = parser.add_subparsers(dest="command")
    scan = subparsers.add_parser("scan", add_help=False)
    scan.add_argument("--env-file", default=DEFAULT_ENV_FILE)
    namespace, _unknown = parser.parse_known_args(argv)
    return getattr(namespace, "env_file", DEFAULT_ENV_FILE)


def load_env_file(path: str | None) -> None:
    if not path:
        return

    env_path = Path(path)
    if not env_path.exists():
        return
    if not env_path.is_file():
        raise CollectorError(f"env file is not a file: {path}")

    try:
        lines = env_path.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError) as exc:
        raise CollectorError("could not read env file as UTF-8") from exc

    values = {}
    for line_number, raw_line in enumerate(lines, 1):
        try:
            parsed = parse_env_line(raw_line)
        except CollectorError as exc:
            raise CollectorError(f"invalid env file syntax at line {line_number}") from exc
        if parsed is None:
            continue

        key, value = parsed
        values[key] = value

    for key, value in values.items():
        os.environ.setdefault(key, value)


def parse_env_line(raw_line: str) -> tuple[str, str] | None:
    line = raw_line.strip()
    if not line or line.startswith("#"):
        return None
    if line.startswith("export "):
        line = line.removeprefix("export ").strip()
    if "=" not in line:
        raise CollectorError("expected KEY=value")

    key, value = line.split("=", 1)
    key = key.strip()
    value = value.strip()
    if not key or not key.replace("_", "").isalnum() or key[0].isdigit():
        raise CollectorError("invalid env variable name")

    return key, strip_env_value(value)


def strip_env_value(value: str) -> str:
    if value.startswith(("'", '"')):
        closing = value.find(value[0], 1)
        if closing < 0:
            raise CollectorError("unclosed quoted env value")
        suffix = value[closing + 1 :].strip()
        if suffix and not suffix.startswith("#"):
            raise CollectorError("unexpected text after quoted env value")
        return value[1:closing]

    value_without_comment = value.split(" #", 1)[0]
    return value_without_comment.strip()
