# LazySurface

LazySurface is a Python CLI for collecting public-facing cloud inventory
from provider APIs. It does not scan ports, send probes, or touch discovered
hosts. The first version supports AWS, Azure, Vultr, and Hetzner.

## What it collects

AWS:

- EC2 instance public IPs and public DNS names
- Elastic IP addresses
- NAT Gateway public IPs
- Internet-facing Classic ELB and ALB/NLB DNS names
- Publicly accessible RDS instance endpoints
- Public Route53 hosted zones and A, AAAA, CNAME, and ALIAS records

Vultr:

- Instance IPv4 and IPv6 addresses
- Reserved IPs
- Load balancer IPv4 addresses
- DNS domains and A, AAAA, and CNAME records

Azure:

- Public IP addresses and public IP prefixes
- Azure-generated public IP FQDNs
- Public Azure DNS zones and A, AAAA, and CNAME records

Hetzner:

- Cloud server public IPv4 and IPv6 addresses
- Floating IPs
- Load balancer public IPv4 and IPv6 addresses
- DNS zones and A, AAAA, and CNAME records when `HETZNER_DNS_TOKEN` is set

## Install

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

On Windows PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -e ".[dev]"
```

## Credentials

Never commit real API keys. Copy `.env.example` if you want a local reference,
but export secrets through your shell, CI secret store, or password manager.
LazySurface automatically loads a local `.env` file from the current directory
when it exists. Shell environment variables still take precedence over `.env`
values.

See [Credentials and Permissions](docs/credentials.md) for exact key
requirements and step-by-step setup instructions for AWS, Azure, Vultr, and Hetzner.

AWS uses the normal boto3 credential chain: environment variables, shared AWS
profiles, SSO sessions, or instance roles.

Required or optional environment variables:

```bash
VULTR_API_KEY=...
HETZNER_TOKEN=...
HETZNER_DNS_TOKEN=...
AWS_PROFILE=...
AWS_REGION=...
AZURE_SUBSCRIPTION_ID=...
AZURE_SUBSCRIPTION_IDS=...
AZURE_CLIENT_ID=...
AZURE_TENANT_ID=...
AZURE_CLIENT_SECRET=...
```

Run with the default `.env`:

```bash
lazysurface scan --providers vultr,aws,azure --format targets --output all-targets.txt
```

Use another env file:

```bash
lazysurface scan --env-file .env.prod --providers vultr,aws,azure --format targets --output all-targets.txt
```

Recommended permissions are read-only. For AWS, start with these managed
policies or equivalent scoped permissions:

- `AmazonEC2ReadOnlyAccess`
- `ElasticLoadBalancingReadOnly`
- `AmazonRDSReadOnlyAccess`
- `AmazonRoute53ReadOnlyAccess`

## Usage

Scan all supported providers:

```bash
lazysurface scan --providers aws,azure,vultr,hetzner --format table
```

Write JSON:

```bash
lazysurface scan --providers aws,azure,vultr,hetzner --format json --output entrypoints.json
```

Export comma-separated scanner targets:

```bash
lazysurface scan --providers vultr --format targets --output vultr-targets.txt
```

Limit AWS to specific regions:

```bash
lazysurface scan --providers aws --aws-regions eu-central-1,us-east-1
```

Use a named AWS profile:

```bash
lazysurface scan --providers aws --aws-profile production
```

Scan Azure subscriptions visible to your Azure login:

```bash
lazysurface scan --providers azure --format table
```

Limit Azure to specific subscriptions:

```bash
lazysurface scan --providers azure --azure-subscriptions 00000000-0000-0000-0000-000000000000
```

## Output schema

Each entrypoint has this shape:

```json
{
  "provider": "aws",
  "service": "ec2",
  "type": "public_ip",
  "value": "203.0.113.10",
  "region": "eu-central-1",
  "resource_id": "i-0123456789abcdef0",
  "name": "prod-web-1",
  "metadata": {
    "state": "running"
  }
}
```

## Development

```bash
pytest
ruff check .
```

## Publishing to GitHub

Create a public repository on GitHub, then run:

```bash
git init
git add .
git commit -m "Initial LazySurface inventory CLI"
git branch -M main
git remote add origin https://github.com/YOUR_ORG_OR_USER/LazySurface.git
git push -u origin main
```

If you use GitHub CLI:

```bash
gh repo create YOUR_ORG_OR_USER/LazySurface --public --source . --remote origin --push
```

## Safety notes

This tool performs inventory through cloud provider APIs only. It is intended
for assets you own or administer. It does not perform network scanning,
vulnerability checks, banner grabbing, or service fingerprinting.
