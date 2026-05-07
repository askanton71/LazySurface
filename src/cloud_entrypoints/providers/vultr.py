from __future__ import annotations

from typing import Any

from cloud_entrypoints.models import EntryPoint, ProviderResult
from cloud_entrypoints.providers.http import ApiClient


class VultrCollector:
    def __init__(self, token: str, timeout: float = 30.0) -> None:
        self.client = ApiClient(
            "https://api.vultr.com/v2",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
                "User-Agent": "cloud-entrypoints/0.1.0",
            },
            timeout=timeout,
        )

    def collect(self) -> ProviderResult:
        entries: list[EntryPoint] = []
        warnings: list[str] = []

        self._safe_collect("instances", entries, warnings, self._collect_instances)
        self._safe_collect("reserved_ips", entries, warnings, self._collect_reserved_ips)
        self._safe_collect("load_balancers", entries, warnings, self._collect_load_balancers)
        self._safe_collect("dns", entries, warnings, self._collect_dns)

        return ProviderResult(entries=entries, warnings=warnings)

    def _safe_collect(
        self,
        service: str,
        entries: list[EntryPoint],
        warnings: list[str],
        fn,
    ) -> None:
        try:
            entries.extend(fn())
        except Exception as exc:
            warnings.append(f"vultr:{service}: {exc}")

    def _collect_instances(self) -> list[EntryPoint]:
        entries: list[EntryPoint] = []
        for instance in self._get_all("/instances", "instances"):
            resource_id = instance.get("id")
            region = instance.get("region")
            name = instance.get("label") or instance.get("hostname")
            metadata = {
                "status": instance.get("status"),
                "os": instance.get("os"),
                "plan": instance.get("plan"),
            }

            ipv4 = instance.get("main_ip")
            if _has_value(ipv4) and ipv4 != "0.0.0.0":
                entries.append(
                    EntryPoint(
                        provider="vultr",
                        service="compute",
                        type="public_ip",
                        value=ipv4,
                        region=region,
                        resource_id=resource_id,
                        name=name,
                        metadata=_clean_metadata(metadata),
                    )
                )

            ipv6 = instance.get("v6_main_ip")
            if _has_value(ipv6):
                entries.append(
                    EntryPoint(
                        provider="vultr",
                        service="compute",
                        type="public_ipv6",
                        value=ipv6,
                        region=region,
                        resource_id=resource_id,
                        name=name,
                        metadata=_clean_metadata(metadata),
                    )
                )
        return entries

    def _collect_reserved_ips(self) -> list[EntryPoint]:
        entries: list[EntryPoint] = []
        for reserved_ip in self._get_all("/reserved-ips", "reserved_ips"):
            value = reserved_ip.get("ip") or reserved_ip.get("subnet")
            if not _has_value(value):
                continue
            entries.append(
                EntryPoint(
                    provider="vultr",
                    service="reserved_ip",
                    type="public_ip" if reserved_ip.get("ip_type") != "v6" else "public_ipv6",
                    value=value,
                    region=reserved_ip.get("region"),
                    resource_id=reserved_ip.get("id"),
                    name=reserved_ip.get("label"),
                    metadata=_clean_metadata(
                        {
                            "ip_type": reserved_ip.get("ip_type"),
                            "instance_id": reserved_ip.get("instance_id"),
                        }
                    ),
                )
            )
        return entries

    def _collect_load_balancers(self) -> list[EntryPoint]:
        entries: list[EntryPoint] = []
        for load_balancer in self._get_all("/load-balancers", "load_balancers"):
            ipv4 = load_balancer.get("ipv4")
            if not _has_value(ipv4):
                continue
            entries.append(
                EntryPoint(
                    provider="vultr",
                    service="load_balancer",
                    type="public_ip",
                    value=ipv4,
                    region=load_balancer.get("region"),
                    resource_id=load_balancer.get("id"),
                    name=load_balancer.get("label"),
                    metadata=_clean_metadata({"status": load_balancer.get("status")}),
                )
            )
        return entries

    def _collect_dns(self) -> list[EntryPoint]:
        entries: list[EntryPoint] = []
        for domain in self._get_all("/domains", "domains"):
            domain_name = domain.get("domain")
            if not _has_value(domain_name):
                continue
            entries.append(
                EntryPoint(
                    provider="vultr",
                    service="dns",
                    type="domain",
                    value=domain_name,
                    resource_id=domain_name,
                    name=domain_name,
                )
            )
            entries.extend(self._collect_domain_records(domain_name))
        return entries

    def _collect_domain_records(self, domain_name: str) -> list[EntryPoint]:
        entries: list[EntryPoint] = []
        path = f"/domains/{domain_name}/records"
        for record in self._get_all(path, "records"):
            record_type = record.get("type")
            value = record.get("data")
            if record_type not in {"A", "AAAA", "CNAME"} or not _has_value(value):
                continue
            entries.append(
                EntryPoint(
                    provider="vultr",
                    service="dns",
                    type="dns_record",
                    value=value.rstrip(".") if isinstance(value, str) else value,
                    resource_id=record.get("id"),
                    name=_fqdn(record.get("name"), domain_name),
                    metadata=_clean_metadata(
                        {
                            "record_type": record_type,
                            "ttl": record.get("ttl"),
                            "domain": domain_name,
                        }
                    ),
                )
            )
        return entries

    def _get_all(self, path: str, key: str) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        next_path: str | None = path
        while next_path:
            payload = self.client.get(next_path)
            page_items = payload.get(key, [])
            if isinstance(page_items, list):
                items.extend(item for item in page_items if isinstance(item, dict))
            next_path = payload.get("meta", {}).get("links", {}).get("next")
        return items


def _has_value(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _clean_metadata(metadata: dict[str, object]) -> dict[str, object]:
    return {key: value for key, value in metadata.items() if value not in (None, "")}


def _fqdn(record_name: object, domain_name: str) -> str:
    if not isinstance(record_name, str) or record_name in {"", "@"}:
        return domain_name
    return f"{record_name}.{domain_name}".rstrip(".")

