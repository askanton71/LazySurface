from __future__ import annotations

from collections.abc import Callable
from typing import Any

from cloud_entrypoints.models import EntryPoint, ProviderResult
from cloud_entrypoints.providers.base import CollectorError


class AwsCollector:
    def __init__(self, profile: str | None = None, regions: list[str] | None = None) -> None:
        self.profile = profile
        self.regions = regions

    def collect(self) -> ProviderResult:
        try:
            import boto3
            from botocore.exceptions import ClientError
        except ImportError as exc:  # pragma: no cover - depends on environment
            raise CollectorError("aws: boto3 is required; install with `pip install -e .`") from exc

        self._client_error = ClientError

        session_kwargs = {"profile_name": self.profile} if self.profile else {}
        try:
            session = boto3.Session(**session_kwargs)
        except Exception as exc:  # pragma: no cover - boto3 owns exact exception classes
            raise CollectorError(f"aws: failed to create boto3 session: {exc}") from exc

        entries: list[EntryPoint] = []
        warnings: list[str] = []

        regions = self.regions or session.get_available_regions("ec2")
        for region in regions:
            self._collect_region(session, region, entries, warnings)

        self._safe_collect(
            "route53",
            None,
            warnings,
            lambda: self._collect_route53(session),
            entries,
        )
        return ProviderResult(entries=entries, warnings=warnings)

    def _collect_region(
        self,
        session,
        region: str,
        entries: list[EntryPoint],
        warnings: list[str],
    ) -> None:
        regional_collectors: tuple[tuple[str, Callable[[], list[EntryPoint]]], ...] = (
            ("ec2_instances", lambda: self._collect_ec2_instances(session, region)),
            ("elastic_ips", lambda: self._collect_elastic_ips(session, region)),
            ("nat_gateways", lambda: self._collect_nat_gateways(session, region)),
            ("elb_v2", lambda: self._collect_elbv2(session, region)),
            ("elb_classic", lambda: self._collect_elb_classic(session, region)),
            ("rds", lambda: self._collect_rds(session, region)),
        )
        for service, collector in regional_collectors:
            self._safe_collect(service, region, warnings, collector, entries)

    def _safe_collect(
        self,
        service: str,
        region: str | None,
        warnings: list[str],
        fn: Callable[[], list[EntryPoint]],
        entries: list[EntryPoint],
    ) -> None:
        try:
            entries.extend(fn())
        except Exception as exc:
            if self._is_ignorable_aws_error(exc):
                return
            location = f":{region}" if region else ""
            warnings.append(f"aws{location}:{service}: {self._format_exception(exc)}")

    def _collect_ec2_instances(self, session, region: str) -> list[EntryPoint]:
        client = session.client("ec2", region_name=region)
        entries: list[EntryPoint] = []
        paginator = client.get_paginator("describe_instances")
        for page in paginator.paginate():
            for reservation in page.get("Reservations", []):
                for instance in reservation.get("Instances", []):
                    resource_id = instance.get("InstanceId")
                    name = _tag_value(instance.get("Tags", []), "Name")
                    metadata = _clean_metadata(
                        {
                            "state": (instance.get("State") or {}).get("Name"),
                            "instance_type": instance.get("InstanceType"),
                            "vpc_id": instance.get("VpcId"),
                        }
                    )
                    public_ip = instance.get("PublicIpAddress")
                    if _has_value(public_ip):
                        entries.append(
                            EntryPoint(
                                provider="aws",
                                service="ec2",
                                type="public_ip",
                                value=public_ip,
                                region=region,
                                resource_id=resource_id,
                                name=name,
                                metadata=metadata,
                            )
                        )
                    public_dns = instance.get("PublicDnsName")
                    if _has_value(public_dns):
                        entries.append(
                            EntryPoint(
                                provider="aws",
                                service="ec2",
                                type="public_dns",
                                value=public_dns,
                                region=region,
                                resource_id=resource_id,
                                name=name,
                                metadata=metadata,
                            )
                        )
        return entries

    def _collect_elastic_ips(self, session, region: str) -> list[EntryPoint]:
        client = session.client("ec2", region_name=region)
        entries: list[EntryPoint] = []
        for address in client.describe_addresses().get("Addresses", []):
            public_ip = address.get("PublicIp")
            if not _has_value(public_ip):
                continue
            entries.append(
                EntryPoint(
                    provider="aws",
                    service="elastic_ip",
                    type="public_ip",
                    value=public_ip,
                    region=region,
                    resource_id=address.get("AllocationId") or address.get("PublicIp"),
                    name=_tag_value(address.get("Tags", []), "Name"),
                    metadata=_clean_metadata(
                        {
                            "association_id": address.get("AssociationId"),
                            "instance_id": address.get("InstanceId"),
                            "network_interface_id": address.get("NetworkInterfaceId"),
                            "domain": address.get("Domain"),
                        }
                    ),
                )
            )
        return entries

    def _collect_nat_gateways(self, session, region: str) -> list[EntryPoint]:
        client = session.client("ec2", region_name=region)
        entries: list[EntryPoint] = []
        paginator = client.get_paginator("describe_nat_gateways")
        for page in paginator.paginate():
            for nat_gateway in page.get("NatGateways", []):
                resource_id = nat_gateway.get("NatGatewayId")
                name = _tag_value(nat_gateway.get("Tags", []), "Name")
                metadata = _clean_metadata(
                    {
                        "state": nat_gateway.get("State"),
                        "vpc_id": nat_gateway.get("VpcId"),
                        "subnet_id": nat_gateway.get("SubnetId"),
                    }
                )
                for address in nat_gateway.get("NatGatewayAddresses", []):
                    public_ip = address.get("PublicIp")
                    if not _has_value(public_ip):
                        continue
                    entries.append(
                        EntryPoint(
                            provider="aws",
                            service="nat_gateway",
                            type="public_ip",
                            value=public_ip,
                            region=region,
                            resource_id=resource_id,
                            name=name,
                            metadata=metadata,
                        )
                    )
        return entries

    def _collect_elbv2(self, session, region: str) -> list[EntryPoint]:
        client = session.client("elbv2", region_name=region)
        entries: list[EntryPoint] = []
        paginator = client.get_paginator("describe_load_balancers")
        for page in paginator.paginate():
            for load_balancer in page.get("LoadBalancers", []):
                if load_balancer.get("Scheme") != "internet-facing":
                    continue
                dns_name = load_balancer.get("DNSName")
                if not _has_value(dns_name):
                    continue
                entries.append(
                    EntryPoint(
                        provider="aws",
                        service="elbv2",
                        type="public_dns",
                        value=dns_name,
                        region=region,
                        resource_id=load_balancer.get("LoadBalancerArn"),
                        name=load_balancer.get("LoadBalancerName"),
                        metadata=_clean_metadata(
                            {
                                "type": load_balancer.get("Type"),
                                "state": (load_balancer.get("State") or {}).get("Code"),
                                "scheme": load_balancer.get("Scheme"),
                            }
                        ),
                    )
                )
        return entries

    def _collect_elb_classic(self, session, region: str) -> list[EntryPoint]:
        client = session.client("elb", region_name=region)
        entries: list[EntryPoint] = []
        paginator = client.get_paginator("describe_load_balancers")
        for page in paginator.paginate():
            for load_balancer in page.get("LoadBalancerDescriptions", []):
                if load_balancer.get("Scheme") == "internal":
                    continue
                dns_name = load_balancer.get("DNSName")
                if not _has_value(dns_name):
                    continue
                entries.append(
                    EntryPoint(
                        provider="aws",
                        service="elb",
                        type="public_dns",
                        value=dns_name,
                        region=region,
                        resource_id=load_balancer.get("LoadBalancerName"),
                        name=load_balancer.get("LoadBalancerName"),
                        metadata=_clean_metadata({"scheme": load_balancer.get("Scheme")}),
                    )
                )
        return entries

    def _collect_rds(self, session, region: str) -> list[EntryPoint]:
        client = session.client("rds", region_name=region)
        entries: list[EntryPoint] = []
        paginator = client.get_paginator("describe_db_instances")
        for page in paginator.paginate():
            for instance in page.get("DBInstances", []):
                if not instance.get("PubliclyAccessible"):
                    continue
                endpoint = (instance.get("Endpoint") or {}).get("Address")
                if not _has_value(endpoint):
                    continue
                entries.append(
                    EntryPoint(
                        provider="aws",
                        service="rds",
                        type="public_dns",
                        value=endpoint,
                        region=region,
                        resource_id=instance.get("DBInstanceArn")
                        or instance.get("DBInstanceIdentifier"),
                        name=instance.get("DBInstanceIdentifier"),
                        metadata=_clean_metadata(
                            {
                                "engine": instance.get("Engine"),
                                "status": instance.get("DBInstanceStatus"),
                            }
                        ),
                    )
                )
        return entries

    def _collect_route53(self, session) -> list[EntryPoint]:
        client = session.client("route53")
        entries: list[EntryPoint] = []
        paginator = client.get_paginator("list_hosted_zones")
        for page in paginator.paginate():
            for zone in page.get("HostedZones", []):
                if (zone.get("Config") or {}).get("PrivateZone"):
                    continue
                zone_id = zone.get("Id")
                zone_name = _strip_dot(zone.get("Name"))
                if not _has_value(zone_id) or not _has_value(zone_name):
                    continue
                entries.append(
                    EntryPoint(
                        provider="aws",
                        service="route53",
                        type="domain",
                        value=zone_name,
                        resource_id=zone_id,
                        name=zone_name,
                    )
                )
                entries.extend(self._collect_route53_records(client, zone_id, zone_name))
        return entries

    def _collect_route53_records(self, client, zone_id: str, zone_name: str) -> list[EntryPoint]:
        entries: list[EntryPoint] = []
        paginator = client.get_paginator("list_resource_record_sets")
        for page in paginator.paginate(HostedZoneId=zone_id):
            for record in page.get("ResourceRecordSets", []):
                record_type = record.get("Type")
                if record_type not in {"A", "AAAA", "CNAME"}:
                    continue
                record_name = _strip_dot(record.get("Name"))
                values = _route53_values(record)
                for value in values:
                    entries.append(
                        EntryPoint(
                            provider="aws",
                            service="route53",
                            type="dns_record",
                            value=value,
                            resource_id=f"{zone_id}:{record_name}:{record_type}",
                            name=record_name or zone_name,
                            metadata=_clean_metadata(
                                {
                                    "record_type": record_type,
                                    "ttl": record.get("TTL"),
                                    "zone": zone_name,
                                    "alias": "AliasTarget" in record,
                                }
                            ),
                        )
                    )
        return entries

    def _is_ignorable_aws_error(self, exc: Exception) -> bool:
        client_error = getattr(self, "_client_error", None)
        if client_error is not None and isinstance(exc, client_error):
            code = exc.response.get("Error", {}).get("Code")
            return code in {
                "AuthFailure",
                "OptInRequired",
            }
        return False

    def _format_exception(self, exc: Exception) -> str:
        client_error = getattr(self, "_client_error", None)
        if client_error is not None and isinstance(exc, client_error):
            error = exc.response.get("Error", {})
            code = error.get("Code", "ClientError")
            message = error.get("Message", str(exc))
            return f"{code}: {message}"
        return str(exc)


def _has_value(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _tag_value(tags: list[dict[str, Any]], key: str) -> str | None:
    for tag in tags:
        if tag.get("Key") == key and isinstance(tag.get("Value"), str):
            return tag["Value"]
    return None


def _clean_metadata(metadata: dict[str, object]) -> dict[str, object]:
    return {key: value for key, value in metadata.items() if value not in (None, "")}


def _strip_dot(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    return value.rstrip(".")


def _route53_values(record: dict[str, Any]) -> list[str]:
    values: list[str] = []
    for item in record.get("ResourceRecords", []):
        value = item.get("Value")
        if _has_value(value):
            values.append(value.rstrip("."))
    alias_target = record.get("AliasTarget") or {}
    alias_name = alias_target.get("DNSName")
    if _has_value(alias_name):
        values.append(alias_name.rstrip("."))
    return values
