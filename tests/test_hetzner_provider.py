from unittest.mock import Mock

from lazysurface.providers.hetzner import HetznerCollector


def test_cloud_dns_paginates_zones_and_rrsets():
    collector = HetznerCollector("synthetic-cloud-token")
    calls = []

    def get(path, params):
        calls.append((path, params["page"]))
        if path == "/zones":
            page = params["page"]
            return {
                "zones": [{"id": page, "name": f"zone{page}.example", "ttl": 300}],
                "meta": {"pagination": {"next_page": 2 if page == 1 else None}},
            }
        page = params["page"]
        return {
            "rrsets": [
                {
                    "name": "@" if page == 1 else "api",
                    "type": "A",
                    "records": [{"value": "203.0.113.1"}],
                }
            ],
            "meta": {"pagination": {"next_page": 2 if page == 1 else None}},
        }

    collector.cloud_client.get = get
    warnings = []
    entries = collector._collect_dns(warnings)
    assert len(entries) == 6
    assert not warnings
    assert entries[1].name == "zone1.example"
    assert entries[2].name == "api.zone1.example"
    assert entries[1].metadata["ttl"] == 300
    assert ("/zones/2/rrsets", 2) in calls
    assert collector.dns_client is collector.cloud_client


def test_dns_zone_error_retains_other_zones_and_records():
    collector = HetznerCollector("synthetic")

    def get(path, params):
        if path == "/zones":
            return {"zones": [{"id": 1, "name": "one.example"}, {"id": 2, "name": "two.example"}]}
        if path == "/zones/1/rrsets":
            raise RuntimeError("permission denied")
        return {
            "rrsets": [{"name": "www", "type": "CNAME", "records": [{"value": "target.example."}]}]
        }

    collector.cloud_client.get = get
    warnings = []
    entries = collector._collect_dns(warnings)
    assert [entry.value for entry in entries] == [
        "one.example",
        "two.example",
        "target.example",
    ]
    assert len(warnings) == 1


def test_separate_dns_project_uses_cloud_bearer_auth():
    collector = HetznerCollector("synthetic-cloud", dns_token="synthetic-dns")
    assert collector.dns_client.base_url == "https://api.hetzner.cloud/v1"
    assert collector.dns_client.headers["Authorization"] == "Bearer synthetic-dns"
    collector.cloud_client.get = Mock(return_value={})
    collector.dns_client.get = Mock(return_value={"zones": []})
    collector.collect()
    collector.dns_client.get.assert_called_once_with("/zones", params={"page": 1, "per_page": 50})
