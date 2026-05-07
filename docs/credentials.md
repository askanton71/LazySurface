# Credentials and Permissions

LazySurface uses cloud provider APIs for inventory only. It does not create,
update, delete, probe, or scan resources. Use read-only credentials wherever the
provider supports them.

Do not paste real secrets into GitHub issues, pull requests, commit history, or
chat. Keep credentials in your shell, CI secret store, or password manager. The
local `.env` file is ignored by Git, but environment variables are still the
preferred way to run one-off scans.

## Quick reference

| Provider | Environment variable | Recommended access |
| --- | --- | --- |
| AWS | `AWS_PROFILE`, `AWS_REGION`, `AWS_REGIONS` | Read-only IAM role or user |
| Vultr | `VULTR_API_KEY` | Dedicated view-only user API key, restricted by IP ACL |
| Hetzner Cloud | `HETZNER_TOKEN` | Project API token with `Read` permission |
| Hetzner DNS | `HETZNER_DNS_TOKEN` | DNS API access token |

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

LazySurface uses two different Hetzner APIs:

- Hetzner Cloud API for servers, floating IPs, and load balancers.
- Hetzner DNS API for zones and records, when `HETZNER_DNS_TOKEN` is set.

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

### Create a Hetzner DNS token

1. Open the Hetzner DNS area for your account.
2. Go to API token management.
3. Create a token named `lazysurface-dns-inventory`.
4. Copy the token once and store it in a password manager.

Hetzner Cloud and Hetzner DNS tokens are separate. If you only set
`HETZNER_TOKEN`, LazySurface will inventory Cloud resources and skip DNS.

### Run a Hetzner scan

PowerShell:

```powershell
$env:HETZNER_TOKEN="paste-cloud-token-here"
$env:HETZNER_DNS_TOKEN="paste-dns-token-here"
.\.venv\Scripts\lazysurface.exe scan --providers hetzner --format table
```

Without DNS:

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

