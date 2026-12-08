from types import SimpleNamespace
from unittest.mock import Mock

from azure.mgmt.dns.models import RecordSet, Zone
from azure.mgmt.network.models import PublicIPAddress, PublicIPPrefix
from azure.mgmt.resource.subscriptions.models import Subscription, SubscriptionState

from lazysurface.providers.azure import (
    AzureCollector,
    _dns_record_values,
    _fqdn,
    _resource_group_from_id,
)


def test_resource_group_from_id():
    assert (
        _resource_group_from_id(
            "/subscriptions/sub-1/resourceGroups/prod-rg/providers/Microsoft.Network/publicIPAddresses/web"
        )
        == "prod-rg"
    )


def test_fqdn_handles_apex_and_relative_names():
    assert _fqdn("@", "example.com") == "example.com"
    assert _fqdn("api", "example.com") == "api.example.com"


def test_dns_record_values_reads_a_aaaa_and_cname():
    record_set = SimpleNamespace(
        a_records=[SimpleNamespace(ipv4_address="203.0.113.10")],
        aaaa_records=[SimpleNamespace(ipv6_address="2001:db8::10")],
        cname_record=SimpleNamespace(cname="target.example.net."),
    )

    assert _dns_record_values(record_set) == [
        ("A", ["203.0.113.10"]),
        ("AAAA", ["2001:db8::10"]),
        ("CNAME", ["target.example.net."]),
    ]


def test_updated_sdk_models_collect_ips_prefixes_and_dns(monkeypatch):
    public_ip = PublicIPAddress(
        {
            "id": (
                "/subscriptions/sub/resourceGroups/rg/providers/"
                "Microsoft.Network/publicIPAddresses/ip"
            ),
            "name": "ip",
            "location": "westeurope",
            "properties": {
                "ipAddress": "2001:db8::1",
                "publicIPAddressVersion": "IPv6",
                "dnsSettings": {"fqdn": "web.example.com."},
            },
        }
    )
    prefix = PublicIPPrefix(
        {
            "name": "prefix",
            "properties": {"ipPrefix": "203.0.113.0/28", "prefixLength": 28},
        }
    )
    zone = Zone.deserialize(
        {
            "id": (
                "/subscriptions/sub/resourceGroups/rg/providers/"
                "Microsoft.Network/dnsZones/example.com"
            ),
            "name": "example.com",
            "location": "global",
            "properties": {"zoneType": "Public"},
        }
    )
    record = RecordSet.deserialize(
        {
            "name": "api",
            "properties": {"TTL": 60, "ARecords": [{"ipv4Address": "203.0.113.1"}]},
        }
    )
    network = Mock()
    network.public_ip_addresses.list_all.return_value = iter([public_ip])
    network.public_ip_prefixes.list_all.return_value = iter([prefix])
    dns = Mock()
    dns.zones.list.return_value = iter([zone])
    dns.record_sets.list_by_dns_zone.return_value = iter([record])
    monkeypatch.setattr("azure.identity.DefaultAzureCredential", Mock())
    monkeypatch.setattr("azure.mgmt.network.NetworkManagementClient", Mock(return_value=network))
    monkeypatch.setattr("azure.mgmt.dns.DnsManagementClient", Mock(return_value=dns))
    result = AzureCollector(["sub"]).collect()
    assert not result.warnings
    assert [(entry.type, entry.value) for entry in result.entries] == [
        ("public_ipv6", "2001:db8::1"),
        ("public_dns", "web.example.com"),
        ("public_ip_prefix", "203.0.113.0/28"),
        ("domain", "example.com"),
        ("dns_record", "203.0.113.1"),
    ]
    assert result.entries[-1].name == "api.example.com"
    network.close.assert_called_once()
    dns.close.assert_called_once()


def test_network_prefix_failure_retains_ips_and_closes_client():
    collector = AzureCollector(["sub"])
    network = Mock()
    network.public_ip_addresses.list_all.return_value = [
        PublicIPAddress(
            {
                "name": "ip",
                "properties": {"ipAddress": "203.0.113.1"},
            }
        )
    ]
    network.public_ip_prefixes.list_all.side_effect = RuntimeError("prefix permission denied")
    collector._network_client_class = Mock(return_value=network)
    entries, warnings = [], []
    collector._collect_network(None, "sub", entries, warnings)
    assert [entry.value for entry in entries] == ["203.0.113.1"]
    assert "public_ip_prefixes" in warnings[0]
    network.close.assert_called_once()


def test_subscription_discovery_uses_new_sdk_and_filters_disabled():
    collector = AzureCollector()
    client = Mock()
    client.subscriptions.list.return_value = [
        Subscription(subscription_id="enabled", state=SubscriptionState.ENABLED),
        Subscription(subscription_id="disabled", state=SubscriptionState.DISABLED),
    ]
    collector._subscription_client_class = Mock(return_value=client)
    warnings = []
    assert collector._discover_subscriptions(Mock(), warnings) == ["enabled"]
    assert not warnings
    client.close.assert_called_once()
