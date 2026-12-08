from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from lazysurface.models import EntryPoint, ProviderResult
from lazysurface.providers.base import CollectorError


class AzureCollector:
    def __init__(self, subscription_ids: list[str] | None = None) -> None:
        self.subscription_ids = subscription_ids

    def collect(self) -> ProviderResult:
        try:
            from azure.core.exceptions import AzureError
            from azure.identity import DefaultAzureCredential
            from azure.mgmt.dns import DnsManagementClient
            from azure.mgmt.network import NetworkManagementClient
            from azure.mgmt.resource.subscriptions import SubscriptionClient
        except ImportError as exc:  # pragma: no cover - depends on environment
            raise CollectorError(
                "azure: Azure SDK packages are required; install with `pip install -e .`"
            ) from exc

        self._azure_error = AzureError
        self._dns_client_class = DnsManagementClient
        self._network_client_class = NetworkManagementClient
        self._subscription_client_class = SubscriptionClient

        credential = DefaultAzureCredential(exclude_interactive_browser_credential=True)
        entries: list[EntryPoint] = []
        warnings: list[str] = []

        subscription_ids = self.subscription_ids or self._discover_subscriptions(
            credential,
            warnings,
        )
        if not subscription_ids:
            warnings.append(
                "azure: no subscriptions configured or discoverable; set AZURE_SUBSCRIPTION_ID "
                "or run `az login`"
            )
            _close_client(credential)
            return ProviderResult(entries=entries, warnings=warnings)

        for subscription_id in subscription_ids:
            self._collect_network(credential, subscription_id, entries, warnings)
            self._safe_collect(
                subscription_id,
                "dns",
                warnings,
                lambda subscription_id=subscription_id: self._collect_dns(
                    credential,
                    subscription_id,
                ),
                entries,
            )

        _close_client(credential)
        return ProviderResult(entries=entries, warnings=warnings)

    def _discover_subscriptions(self, credential, warnings: list[str]) -> list[str]:
        try:
            client = self._subscription_client_class(credential)
            subscriptions = list(client.subscriptions.list())
        except Exception as exc:
            warnings.append(f"azure:subscriptions: {self._format_exception(exc)}")
            return []
        finally:
            if "client" in locals():
                _close_client(client)

        subscription_ids: list[str] = []
        for subscription in subscriptions:
            subscription_id = getattr(subscription, "subscription_id", None)
            state = getattr(subscription, "state", "")
            state = str(getattr(state, "value", state)).lower()
            if not subscription_id or state in {"disabled", "deleted"}:
                continue
            subscription_ids.append(subscription_id)
        return subscription_ids

    def _safe_collect(
        self,
        subscription_id: str,
        service: str,
        warnings: list[str],
        fn: Callable[[], list[EntryPoint]],
        entries: list[EntryPoint],
    ) -> None:
        try:
            entries.extend(fn())
        except Exception as exc:
            warnings.append(f"azure:{subscription_id}:{service}: {self._format_exception(exc)}")

    def _collect_network(
        self,
        credential,
        subscription_id: str,
        entries: list[EntryPoint],
        warnings: list[str],
    ) -> None:
        try:
            client = self._network_client_class(credential, subscription_id)
        except Exception as exc:
            warnings.append(f"azure:{subscription_id}:network: {self._format_exception(exc)}")
            return
        try:
            for service, collect in (
                ("public_ips", self._collect_public_ips),
                ("public_ip_prefixes", self._collect_public_ip_prefixes),
            ):
                self._safe_collect(
                    subscription_id,
                    service,
                    warnings,
                    lambda collect=collect: collect(client, subscription_id),
                    entries,
                )
        finally:
            _close_client(client)

    def _collect_public_ips(self, client, subscription_id: str) -> list[EntryPoint]:
        entries: list[EntryPoint] = []
        for public_ip in client.public_ip_addresses.list_all():
            resource_id = getattr(public_ip, "id", None)
            resource_group = _resource_group_from_id(resource_id)
            metadata = _clean_metadata(
                {
                    "subscription_id": subscription_id,
                    "resource_group": resource_group,
                    "allocation_method": getattr(public_ip, "public_ip_allocation_method", None),
                    "ip_version": getattr(public_ip, "public_ip_address_version", None),
                    "sku": _nested_name(getattr(public_ip, "sku", None)),
                    "associated_resource_id": _nested_id(
                        getattr(public_ip, "ip_configuration", None)
                    ),
                }
            )

            ip_address = getattr(public_ip, "ip_address", None)
            if _has_value(ip_address):
                entries.append(
                    EntryPoint(
                        provider="azure",
                        service="public_ip",
                        type=_ip_entry_type(getattr(public_ip, "public_ip_address_version", None)),
                        value=ip_address,
                        region=getattr(public_ip, "location", None),
                        resource_id=resource_id,
                        name=getattr(public_ip, "name", None),
                        metadata=metadata,
                    )
                )

            dns_settings = getattr(public_ip, "dns_settings", None)
            fqdn = getattr(dns_settings, "fqdn", None)
            if _has_value(fqdn):
                entries.append(
                    EntryPoint(
                        provider="azure",
                        service="public_ip",
                        type="public_dns",
                        value=fqdn.rstrip("."),
                        region=getattr(public_ip, "location", None),
                        resource_id=resource_id,
                        name=getattr(public_ip, "name", None),
                        metadata=metadata,
                    )
                )
        return entries

    def _collect_public_ip_prefixes(self, client, subscription_id: str) -> list[EntryPoint]:
        entries: list[EntryPoint] = []
        for prefix in client.public_ip_prefixes.list_all():
            ip_prefix = getattr(prefix, "ip_prefix", None)
            if not _has_value(ip_prefix):
                continue
            resource_id = getattr(prefix, "id", None)
            entries.append(
                EntryPoint(
                    provider="azure",
                    service="public_ip_prefix",
                    type="public_ip_prefix",
                    value=ip_prefix,
                    region=getattr(prefix, "location", None),
                    resource_id=resource_id,
                    name=getattr(prefix, "name", None),
                    metadata=_clean_metadata(
                        {
                            "subscription_id": subscription_id,
                            "resource_group": _resource_group_from_id(resource_id),
                            "prefix_length": getattr(prefix, "prefix_length", None),
                            "ip_version": getattr(prefix, "public_ip_address_version", None),
                            "sku": _nested_name(getattr(prefix, "sku", None)),
                        }
                    ),
                )
            )
        return entries

    def _collect_dns(self, credential, subscription_id: str) -> list[EntryPoint]:
        client = self._dns_client_class(credential, subscription_id)
        try:
            entries: list[EntryPoint] = []
            for zone in client.zones.list():
                if str(getattr(zone, "zone_type", "Public")).lower() == "private":
                    continue

                zone_id = getattr(zone, "id", None)
                zone_name = _strip_dot(getattr(zone, "name", None))
                if not _has_value(zone_name):
                    continue
                resource_group = _resource_group_from_id(zone_id)

                entries.append(
                    EntryPoint(
                        provider="azure",
                        service="dns",
                        type="domain",
                        value=zone_name,
                        region=getattr(zone, "location", None) or "global",
                        resource_id=zone_id,
                        name=zone_name,
                        metadata=_clean_metadata(
                            {
                                "subscription_id": subscription_id,
                                "resource_group": resource_group,
                            }
                        ),
                    )
                )

                if not resource_group:
                    continue
                entries.extend(
                    self._collect_dns_records(
                        client,
                        subscription_id,
                        resource_group,
                        zone_name,
                    )
                )
            return entries
        finally:
            _close_client(client)

    def _collect_dns_records(
        self,
        client,
        subscription_id: str,
        resource_group: str,
        zone_name: str,
    ) -> list[EntryPoint]:
        entries: list[EntryPoint] = []
        for record_set in client.record_sets.list_by_dns_zone(resource_group, zone_name):
            record_name = _fqdn(getattr(record_set, "name", None), zone_name)
            record_id = getattr(record_set, "id", None)
            ttl = getattr(record_set, "ttl", None)
            entries.extend(
                _dns_record_entries(
                    record_set=record_set,
                    subscription_id=subscription_id,
                    resource_group=resource_group,
                    zone_name=zone_name,
                    record_name=record_name,
                    record_id=record_id,
                    ttl=ttl,
                )
            )
        return entries

    def _format_exception(self, exc: Exception) -> str:
        azure_error = getattr(self, "_azure_error", None)
        if azure_error is not None and isinstance(exc, azure_error):
            status_code = getattr(exc, "status_code", None)
            message = getattr(exc, "message", None) or str(exc)
            if status_code:
                return f"HTTP {status_code}: {message}"
            return message
        return str(exc)


def _dns_record_entries(
    record_set,
    subscription_id: str,
    resource_group: str,
    zone_name: str,
    record_name: str,
    record_id: str | None,
    ttl: int | None,
) -> list[EntryPoint]:
    entries: list[EntryPoint] = []
    for record_type, values in _dns_record_values(record_set):
        for value in values:
            entries.append(
                EntryPoint(
                    provider="azure",
                    service="dns",
                    type="dns_record",
                    value=value.rstrip("."),
                    region="global",
                    resource_id=record_id,
                    name=record_name,
                    metadata=_clean_metadata(
                        {
                            "subscription_id": subscription_id,
                            "resource_group": resource_group,
                            "record_type": record_type,
                            "ttl": ttl,
                            "zone": zone_name,
                        }
                    ),
                )
            )
    return entries


def _dns_record_values(record_set) -> list[tuple[str, list[str]]]:
    values: list[tuple[str, list[str]]] = []

    a_records = [
        record.ipv4_address
        for record in _iter_or_empty(getattr(record_set, "a_records", None))
        if _has_value(getattr(record, "ipv4_address", None))
    ]
    if a_records:
        values.append(("A", a_records))

    aaaa_records = [
        record.ipv6_address
        for record in _iter_or_empty(getattr(record_set, "aaaa_records", None))
        if _has_value(getattr(record, "ipv6_address", None))
    ]
    if aaaa_records:
        values.append(("AAAA", aaaa_records))

    cname_record = getattr(record_set, "cname_record", None)
    cname = getattr(cname_record, "cname", None)
    if _has_value(cname):
        values.append(("CNAME", [cname]))

    return values


def _has_value(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _iter_or_empty(value: Iterable[Any] | None) -> Iterable[Any]:
    return value or []


def _clean_metadata(metadata: dict[str, object]) -> dict[str, object]:
    return {key: value for key, value in metadata.items() if value not in (None, "")}


def _resource_group_from_id(resource_id: str | None) -> str | None:
    if not resource_id:
        return None
    parts = resource_id.strip("/").split("/")
    for index, part in enumerate(parts):
        if part.lower() == "resourcegroups" and index + 1 < len(parts):
            return parts[index + 1]
    return None


def _nested_id(value: object) -> str | None:
    resource_id = getattr(value, "id", None)
    return resource_id if isinstance(resource_id, str) else None


def _nested_name(value: object) -> str | None:
    name = getattr(value, "name", None)
    return name if isinstance(name, str) else None


def _ip_entry_type(ip_version: object) -> str:
    return "public_ipv6" if "6" in str(ip_version).lower() else "public_ip"


def _strip_dot(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    return value.rstrip(".")


def _fqdn(record_name: object, zone_name: str) -> str:
    if not isinstance(record_name, str) or record_name in {"", "@", "."}:
        return zone_name
    return f"{record_name}.{zone_name}".rstrip(".")


def _close_client(client: object) -> None:
    close = getattr(client, "close", None)
    if callable(close):
        close()
