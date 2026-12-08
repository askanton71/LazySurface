from __future__ import annotations

from typing import Any

from lazysurface.models import EntryPoint, ProviderResult
from lazysurface.providers.http import ApiClient


class HetznerCollector:
    def __init__(
        self,
        cloud_token: str,
        dns_token: str | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.cloud_client = ApiClient(
            "https://api.hetzner.cloud/v1",
            headers={
                "Authorization": f"Bearer {cloud_token}",
                "Accept": "application/json",
                "User-Agent": "LazySurface/0.1.0",
            },
            timeout=timeout,
        )
        self.dns_client = (
            ApiClient(
                "https://api.hetzner.cloud/v1",
                headers={
                    "Authorization": f"Bearer {dns_token}",
                    "Accept": "application/json",
                    "User-Agent": "LazySurface/0.1.0",
                },
                timeout=timeout,
            )
            if dns_token
            else self.cloud_client
        )

    def collect(self) -> ProviderResult:
        entries: list[EntryPoint] = []
        warnings: list[str] = []

        self._safe_collect("servers", entries, warnings, self._collect_servers)
        self._safe_collect("floating_ips", entries, warnings, self._collect_floating_ips)
        self._safe_collect("load_balancers", entries, warnings, self._collect_load_balancers)
        self._safe_collect("dns", entries, warnings, lambda: self._collect_dns(warnings))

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
            warnings.append(f"hetzner:{service}: {exc}")

    def _collect_servers(self) -> list[EntryPoint]:
        entries: list[EntryPoint] = []
        for server in self._get_all_cloud("/servers", "servers"):
            public_net = server.get("public_net") or {}
            resource_id = str(server.get("id")) if server.get("id") is not None else None
            region = _nested_name(server.get("datacenter"), "location")
            name = server.get("name")
            metadata = _clean_metadata(
                {
                    "status": server.get("status"),
                    "server_type": _nested_name(server.get("server_type")),
                    "datacenter": _nested_name(server.get("datacenter")),
                }
            )

            ipv4 = (public_net.get("ipv4") or {}).get("ip")
            if _has_value(ipv4):
                entries.append(
                    EntryPoint(
                        provider="hetzner",
                        service="server",
                        type="public_ip",
                        value=ipv4,
                        region=region,
                        resource_id=resource_id,
                        name=name,
                        metadata=metadata,
                    )
                )

            ipv6 = (public_net.get("ipv6") or {}).get("ip")
            if _has_value(ipv6):
                entries.append(
                    EntryPoint(
                        provider="hetzner",
                        service="server",
                        type="public_ipv6",
                        value=ipv6,
                        region=region,
                        resource_id=resource_id,
                        name=name,
                        metadata=metadata,
                    )
                )
        return entries

    def _collect_floating_ips(self) -> list[EntryPoint]:
        entries: list[EntryPoint] = []
        for floating_ip in self._get_all_cloud("/floating_ips", "floating_ips"):
            ip = floating_ip.get("ip")
            if not _has_value(ip):
                continue
            entries.append(
                EntryPoint(
                    provider="hetzner",
                    service="floating_ip",
                    type="public_ipv6" if floating_ip.get("type") == "ipv6" else "public_ip",
                    value=ip,
                    region=_nested_name(floating_ip.get("home_location")),
                    resource_id=(
                        str(floating_ip.get("id")) if floating_ip.get("id") is not None else None
                    ),
                    name=floating_ip.get("name"),
                    metadata=_clean_metadata(
                        {
                            "type": floating_ip.get("type"),
                            "server": floating_ip.get("server"),
                        }
                    ),
                )
            )
        return entries

    def _collect_load_balancers(self) -> list[EntryPoint]:
        entries: list[EntryPoint] = []
        for load_balancer in self._get_all_cloud("/load_balancers", "load_balancers"):
            public_net = load_balancer.get("public_net") or {}
            if public_net.get("enabled") is False:
                continue

            resource_id = (
                str(load_balancer.get("id")) if load_balancer.get("id") is not None else None
            )
            region = _nested_name(load_balancer.get("location"))
            name = load_balancer.get("name")
            metadata = _clean_metadata(
                {
                    "type": _nested_name(load_balancer.get("load_balancer_type")),
                    "algorithm": (load_balancer.get("algorithm") or {}).get("type"),
                }
            )

            for key, entry_type in (("ipv4", "public_ip"), ("ipv6", "public_ipv6")):
                ip = (public_net.get(key) or {}).get("ip")
                if not _has_value(ip):
                    continue
                entries.append(
                    EntryPoint(
                        provider="hetzner",
                        service="load_balancer",
                        type=entry_type,
                        value=ip,
                        region=region,
                        resource_id=resource_id,
                        name=name,
                        metadata=metadata,
                    )
                )
        return entries

    def _collect_dns(self, warnings: list[str]) -> list[EntryPoint]:
        entries: list[EntryPoint] = []
        zones = self._get_all_cloud("/zones", "zones", client=self.dns_client)
        for zone in zones:
            if not isinstance(zone, dict):
                continue
            zone_id = zone.get("id")
            zone_name = zone.get("name")
            if zone_id is None or not _has_value(zone_name):
                continue
            zone_id = str(zone_id)

            entries.append(
                EntryPoint(
                    provider="hetzner",
                    service="dns",
                    type="domain",
                    value=zone_name,
                    resource_id=zone_id,
                    name=zone_name,
                )
            )
            try:
                rrsets = self._get_all_cloud(
                    f"/zones/{zone_id}/rrsets",
                    "rrsets",
                    client=self.dns_client,
                )
            except Exception as exc:
                warnings.append(f"hetzner:dns:{zone_name}: {exc}")
                continue
            for rrset in rrsets:
                record_type = rrset.get("type")
                if record_type not in {"A", "AAAA", "CNAME"}:
                    continue
                for record in rrset.get("records", []):
                    value = record.get("value")
                    if not _has_value(value):
                        continue
                    entries.append(
                        EntryPoint(
                            provider="hetzner",
                            service="dns",
                            type="dns_record",
                            value=value.rstrip("."),
                            resource_id=f"{zone_id}:{rrset.get('name')}:{record_type}",
                            name=_fqdn(rrset.get("name"), zone_name),
                            metadata=_clean_metadata(
                                {
                                    "record_type": record_type,
                                    "ttl": rrset.get("ttl") or zone.get("ttl"),
                                    "zone": zone_name,
                                }
                            ),
                        )
                    )
        return entries

    def _get_all_cloud(
        self,
        path: str,
        key: str,
        client: ApiClient | None = None,
    ) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        page = 1
        while page:
            payload = (client or self.cloud_client).get(
                path,
                params={"page": page, "per_page": 50},
            )
            page_items = payload.get(key, [])
            if isinstance(page_items, list):
                items.extend(item for item in page_items if isinstance(item, dict))
            page = payload.get("meta", {}).get("pagination", {}).get("next_page")
        return items


def _has_value(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _clean_metadata(metadata: dict[str, object]) -> dict[str, object]:
    return {key: value for key, value in metadata.items() if value not in (None, "")}


def _nested_name(value: object, child_key: str | None = None) -> str | None:
    if not isinstance(value, dict):
        return None
    if child_key:
        child = value.get(child_key)
        if isinstance(child, dict):
            return child.get("name")
        return None
    name = value.get("name")
    return name if isinstance(name, str) else None


def _fqdn(record_name: object, zone_name: str) -> str:
    if not isinstance(record_name, str) or record_name in {"", "@"}:
        return zone_name
    return f"{record_name}.{zone_name}".rstrip(".")
