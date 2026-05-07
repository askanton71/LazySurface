from cloud_entrypoints.providers.aws import _route53_values
from cloud_entrypoints.providers.hetzner import _fqdn as hetzner_fqdn
from cloud_entrypoints.providers.vultr import _fqdn as vultr_fqdn


def test_route53_values_reads_records_and_alias_targets():
    values = _route53_values(
        {
            "ResourceRecords": [{"Value": "203.0.113.10"}, {"Value": "target.example.com."}],
            "AliasTarget": {"DNSName": "lb.example.net."},
        }
    )
    assert values == ["203.0.113.10", "target.example.com", "lb.example.net"]


def test_fqdn_helpers_handle_apex_and_subdomains():
    assert vultr_fqdn("@", "example.com") == "example.com"
    assert vultr_fqdn("api", "example.com") == "api.example.com"
    assert hetzner_fqdn("", "example.com") == "example.com"
    assert hetzner_fqdn("www", "example.com") == "www.example.com"

