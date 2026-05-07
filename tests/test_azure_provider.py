from types import SimpleNamespace

from lazysurface.providers.azure import (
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
