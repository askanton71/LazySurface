# Credentials and Permissions

LazySurface uses cloud provider APIs for inventory only. It does not create,
update, delete, probe, or scan resources. Use read-only credentials wherever the
provider supports them.

Do not paste real secrets into GitHub issues, pull requests, commit history, or
chat. Keep credentials in your shell, CI secret store, or password manager. The
local `.env` file is ignored by Git, but environment variables are still the
preferred way to run one-off scans.

LazySurface automatically loads `.env` from the current directory when it
exists. Values already present in your shell take precedence over values from
the file. You can use a different local file with `--env-file .env.prod`.

Example local `.env`:

```bash
VULTR_API_KEY=replace-me
AWS_PROFILE=lazysurface-readonly
AWS_REGION=eu-central-1
AZURE_TENANT_ID=replace-me
AZURE_CLIENT_ID=replace-me
AZURE_CLIENT_SECRET=replace-me
AZURE_SUBSCRIPTION_ID=00000000-0000-0000-0000-000000000000
```

Then run:

```powershell
.\.venv\Scripts\lazysurface.exe scan --providers vultr,aws,azure --format targets --output all-targets.txt
```

## Quick reference

| Provider | Environment variable | Recommended access |
| --- | --- | --- |
| AWS | `AWS_PROFILE`, `AWS_REGION`, `AWS_REGIONS` | Read-only IAM role or user |
| Azure | `AZURE_SUBSCRIPTION_ID`, `AZURE_SUBSCRIPTION_IDS` | Reader RBAC role |
| Vultr | `VULTR_API_KEY` | Dedicated view-only user API key, restricted by IP ACL |
| Hetzner Cloud | `HETZNER_TOKEN` | Project API token with `Read` permission |
| Hetzner DNS | `HETZNER_TOKEN`, optional `HETZNER_DNS_TOKEN` | Cloud API project token with `Read` permission |

## Vultr

LazySurface calls these Vultr API areas:

- instances
- reserved IPs
- load balancers
- DNS domains and records

### Required access

Use a dedicated user or service user for LazySurface instead of the root or
main account token. The user should have view-only access to:

- server instances
- reserved IPs and networking resources
- load balancers
- DNS domains and records

Do not grant these permissions unless you need them for something else:

- manage users
- deploy new servers
- manage or destroy servers
- billing management
- broad administrator permissions

Vultr API keys do not support product-specific scoping for a single account API
key. If your account only offers a full account API key, reduce risk by using a
separate user or sub-account and by restricting API access to known IP addresses
with Vultr API access controls.

If the key cannot read one API area, LazySurface should continue with the other
areas and print a warning for the failed section.

### Create a Vultr key

1. Sign in to the Vultr Customer Portal.
2. Open `Account` -> `Users`.
3. Create or select a dedicated user, for example `lazysurface-inventory`.
4. Grant only view/read permissions needed for infrastructure inventory.
5. Open the user's API access settings.
6. Enable API access for that user.
7. Add an API access control / IP allowlist entry for the machine or network
   that will run LazySurface.
8. Create or regenerate the user's API key.
9. Copy the key once and store it in a password manager.

For small personal accounts where you cannot create a separate user, use
`Account` -> `API` to enable a personal access token, but treat it as sensitive
full-account access and restrict it by IP if possible.

### Run a Vultr scan

PowerShell:

```powershell
$env:VULTR_API_KEY="paste-token-here"
.\.venv\Scripts\lazysurface.exe scan --providers vultr --format table
```

Bash:

```bash
export VULTR_API_KEY="paste-token-here"
lazysurface scan --providers vultr --format table
```

Write JSON to a local file:

```powershell
.\.venv\Scripts\lazysurface.exe scan --providers vultr --format json --output vultr-entrypoints.json
```

Do not commit output files containing real IP addresses or domain inventory
unless your team intentionally wants that data public.

## Hetzner

LazySurface uses the Hetzner Cloud API for servers, floating IPs, load balancers,
DNS zones, and A/AAAA/CNAME RRSets. DNS uses `HETZNER_TOKEN` by default.

The legacy DNS Console API was removed on May 27, 2026. Old DNS Console tokens
are not compatible with the Cloud API. Replace them with a Cloud API token from
the project containing your zones. See the official
[migration details](https://docs.hetzner.com/networking/dns/migration-to-hetzner-console/features-and-differences/)
and [shutdown notice](https://status.hetzner.com/incident/c2146c42-6dd2-4454-916a-19f07e0e5a44).

### Required Hetzner Cloud access

Create a Hetzner Cloud project API token with `Read` permission. Hetzner's
`Read` permission allows GET requests only, which is enough for LazySurface.
Do not use `Read & Write` for inventory scans.

### Create a Hetzner Cloud token

1. Sign in to Hetzner Console.
2. Open the Cloud project you want to inventory.
3. Go to `Security` -> `API tokens`.
4. Select `Generate API token`.
5. Use a clear description, for example `lazysurface-inventory`.
6. Choose permission `Read`.
7. Copy the token once and store it in a password manager.

### DNS zones in another project

1. Open the project containing your DNS zones in Hetzner Console.
2. Go to `Security` -> `API tokens` -> `Generate API token`.
3. Create a token named `lazysurface-dns-inventory` with permission `Read`.
4. Copy the token once and store it in a password manager.

Only set `HETZNER_DNS_TOKEN` if you need a separate project token for DNS.
Otherwise remove any old `HETZNER_DNS_TOKEN` from your shell and `.env` file;
the Cloud token in `HETZNER_TOKEN` covers both compute and DNS in that project.

### Run a Hetzner scan

PowerShell:

```powershell
$env:HETZNER_TOKEN="paste-cloud-token-here"
$env:HETZNER_DNS_TOKEN="cloud-read-token-for-dns-project"
.\.venv\Scripts\lazysurface.exe scan --providers hetzner --format table
```

Compute and DNS in the same project:

```powershell
$env:HETZNER_TOKEN="paste-cloud-token-here"
.\.venv\Scripts\lazysurface.exe scan --providers hetzner --format table
```

## AWS

AWS credentials are loaded through the normal boto3 credential chain:

- named profiles in `~/.aws/config` and `~/.aws/credentials`
- IAM Identity Center / SSO profiles
- environment variables
- instance or workload roles

Prefer an IAM role or permission set over long-lived access keys.

### Minimal AWS permissions

For the current LazySurface AWS collector, this custom read-only policy is
sufficient:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ec2:DescribeAddresses",
        "ec2:DescribeInstances",
        "ec2:DescribeNatGateways",
        "elasticloadbalancing:DescribeLoadBalancers",
        "rds:DescribeDBInstances",
        "route53:ListHostedZones",
        "route53:ListResourceRecordSets"
      ],
      "Resource": "*"
    }
  ]
}
```

If your organization prefers AWS managed policies, start with:

- `AmazonEC2ReadOnlyAccess`
- `ElasticLoadBalancingReadOnly`
- `AmazonRDSReadOnlyAccess`
- `AmazonRoute53ReadOnlyAccess`

### Create AWS access

Recommended IAM Identity Center flow:

1. Create a permission set using the minimal custom policy above, or attach the
   managed read-only policies listed above.
2. Assign the permission set to the AWS account that should be inventoried.
3. Configure AWS CLI SSO locally.
4. Log in with the profile.

Example:

```powershell
aws configure sso
aws sso login --profile production-readonly
$env:AWS_PROFILE="production-readonly"
.\.venv\Scripts\lazysurface.exe scan --providers aws --aws-regions eu-central-1 --format table
```

Access key fallback:

1. Create an IAM user only if your organization allows long-lived access keys.
2. Attach the minimal custom policy above.
3. Create an access key.
4. Store it in your local AWS profile or secret manager.

Example:

```powershell
aws configure --profile production-readonly
$env:AWS_PROFILE="production-readonly"
.\.venv\Scripts\lazysurface.exe scan --providers aws --aws-regions eu-central-1 --format table
```

## Azure

LazySurface uses Azure Resource Manager APIs through the official Azure SDK for
Python. Authentication is handled by `DefaultAzureCredential`, so the same code
works with local Azure CLI login, service principals, workload identities, and
managed identities.

LazySurface calls these Azure API areas:

- public IP addresses
- public IP prefixes
- Azure DNS public zones and A, AAAA, and CNAME records
- subscription discovery, when no subscription ID is provided

### Required Azure access

The built-in Azure RBAC `Reader` role is enough for the current Azure collector.
It grants control-plane read access without allowing changes.

Assign `Reader` at the narrowest practical scope:

- subscription scope if you want complete inventory for that subscription
- resource group scope if you intentionally want only selected resource groups

For a stricter custom role, include these read actions:

```json
{
  "Actions": [
    "Microsoft.Network/publicIPAddresses/read",
    "Microsoft.Network/publicIPPrefixes/read",
    "Microsoft.Network/dnsZones/read",
    "Microsoft.Network/dnsZones/*/read",
    "Microsoft.Resources/subscriptions/read",
    "Microsoft.Resources/subscriptions/resourceGroups/read"
  ],
  "NotActions": [],
  "DataActions": [],
  "NotDataActions": []
}
```

### Option 1: Azure CLI login

Use this for local testing:

```powershell
az login
az account set --subscription "00000000-0000-0000-0000-000000000000"
$env:AZURE_SUBSCRIPTION_ID="00000000-0000-0000-0000-000000000000"
.\.venv\Scripts\lazysurface.exe scan --providers azure --format table
```

If you omit `AZURE_SUBSCRIPTION_ID`, LazySurface will try to list all
subscriptions visible to the logged-in identity:

```powershell
.\.venv\Scripts\lazysurface.exe scan --providers azure --format table
```

### Option 2: Service principal

Use this for CI or scheduled inventory jobs:

1. Create a Microsoft Entra app registration or service principal.
2. Assign the service principal the `Reader` role at the target subscription or
   resource group scope.
3. Create a client secret.
4. Export these environment variables:

```powershell
$env:AZURE_TENANT_ID="tenant-id"
$env:AZURE_CLIENT_ID="application-client-id"
$env:AZURE_CLIENT_SECRET="client-secret"
$env:AZURE_SUBSCRIPTION_ID="subscription-id"
.\.venv\Scripts\lazysurface.exe scan --providers azure --format json --output azure-entrypoints.json
```

Multiple subscriptions:

```powershell
$env:AZURE_SUBSCRIPTION_IDS="sub-id-1,sub-id-2"
.\.venv\Scripts\lazysurface.exe scan --providers azure --format targets --output azure-targets.txt
```

Do not use Owner, Contributor, Network Contributor, or DNS Zone Contributor for
LazySurface unless the same identity is intentionally used for other automation.

## Secret handling checklist

- Use separate inventory credentials for LazySurface.
- Prefer read-only permissions.
- Restrict API keys by IP address where the provider supports it.
- Rotate keys periodically.
- Revoke keys immediately if they are pasted into chat, committed to Git, or
  exposed in logs.
- Do not commit scan outputs unless the repository is intended to contain asset
  inventory.

## Provider documentation

- Vultr API key scoping and API access controls:
  <https://docs.vultr.com/support/platform/api/can-i-scope-api-keys-to-specific-products>
- Vultr user API access controls:
  <https://docs.vultr.com/support/platform/users/how-can-i-manage-api-access-for-users>
- Vultr user permissions:
  <https://docs.vultr.com/support/platform/users/what-permissions-can-be-granted-to-users>
- Hetzner Cloud API token permissions:
  <https://docs.hetzner.com/cloud/api/getting-started/generating-api-token>
- AWS managed policy references:
  <https://docs.aws.amazon.com/aws-managed-policy/latest/reference/>
- Azure Identity `DefaultAzureCredential`:
  <https://learn.microsoft.com/en-us/python/api/overview/azure/identity-readme>
- Azure Network SDK for Python:
  <https://learn.microsoft.com/en-us/python/api/overview/azure/network>
- Azure DNS SDK for Python:
  <https://learn.microsoft.com/en-us/python/api/overview/azure/dns>
- Azure RBAC Reader role:
  <https://learn.microsoft.com/en-us/azure/role-based-access-control/built-in-roles/general>
