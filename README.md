<a name="legends-coolify"></a>

# ![legends-coolify](assets/banner.webp)

[![release](https://img.shields.io/github/v/release/avalonreset/legends-coolify?label=release&sort=date&style=flat-square&labelColor=000000&color=ff0000)](https://github.com/avalonreset/legends-coolify/releases/latest)
[![checks](https://img.shields.io/github/actions/workflow/status/avalonreset/legends-coolify/checks.yml?branch=main&label=checks&style=flat-square&labelColor=000000)](https://github.com/avalonreset/legends-coolify/actions/workflows/checks.yml)
[![python](https://img.shields.io/badge/python-3.11%2B-000000?style=flat-square&labelColor=000000&color=ff0000)](docs/VALIDATION.md)
[![mode](https://img.shields.io/badge/mode-read--only%20HTTPS%20%2B%20empire%20pack-000000?style=flat-square&labelColor=000000&color=ff0000)](knowledge/coolify/pack.json)
[![license](https://img.shields.io/github/license/avalonreset/legends-coolify?label=license&style=flat-square&labelColor=000000&color=666666)](LICENSE)

**`legends-coolify` is a read-only CLI and source-cited runbook pack for self-hosted Coolify v4, built for coding agents.**

It audits your applications, databases, services, servers and deployment queues over pinned HTTPS. It lists Dockerfile and Compose environment variable names and scopes without ever printing a secret value, and it reports backup schedules without treating a cron entry as a tested restore. The Coolify runbooks ship as a SHA-256 hash-locked pack you can attach to `legends-empire`.

![Agent Handoff](assets/cards/r1/slot-1-agent-handoff.svg)

```text
Install or update legends-coolify via cto-legends (https://github.com/avalonreset/cto-legends): run `cto-legends install legends-coolify --apply`, then `cto-legends handoff legends-coolify` and follow the returned JSON recipe to verify `legends-coolify doctor`.
```

![Three Pillars: Coolify v4 PaaS governance, Pre-deploy env & port parity, Rollout plans & Empire pack](assets/cards/r1/slot-2-three-pillars.svg)

## Why `legends-coolify` exists

Hand a coding agent your Coolify API token or an SSH shell, let it run its own curl calls and dashboard clicks, and three things go wrong in production:

1. **Secrets and build logs leak into the chat.** Standard Coolify environment and deployment endpoints return raw secret values, database passwords, and verbose build logs alongside key names. One unguarded curl call puts production secrets in your agent transcript.
2. **One wrong request changes production.** Without a fixed read-only route allowlist and pinned HTTPS transport, a mistyped HTTP method or an unverified redirect can trigger an unreviewed deployment, restart a stateful Postgres container, or forward your Bearer token to an untrusted host.
3. **"Running" gets read as "safe".** Raw agents often see a `running` container or an `enabled: true` backup cron toggle and declare production safe, or treat a `403` permission error on one resource group as an empty inventory.

`legends-coolify` puts a zero-dependency, strictly read-only Python 3.11+ CLI between your agent and your self-hosted [Coolify](https://coolify.io/) control plane, with a source-cited runbook library beside it ([wiki/index.md](wiki/index.md) and `knowledge/coolify/pack.json`). Secret values and build logs are stripped locally before output. A failed collection is reported as `partial` instead of being counted as zero resources. A deployment plan comes back as a preflight and rollback checklist marked `executed: false`, and a human makes the live change through Coolify's official CLI, API, or UI.

## Ask in plain english

Once [`cto-legends`](https://github.com/avalonreset/cto-legends) is installed, you ask your coding agent in plain english. It verifies authenticated HTTPS readiness, collects secret-free metadata, and consults the source-cited Coolify runbooks before proposing any rollout:

![Say the job in plain words](assets/cards/r1/slot-3-plain-english-chains.svg)

- **"Audit our Coolify apps and health."** Runs `legends-coolify doctor --live`, then `inventory` and `health` across applications, databases, services, servers, and projects. Parses compound Docker statuses (`running:healthy`, `running:unhealthy`, `exited`) while explicitly separating container state from real application uptime.
- **"Check env keys without secret leaks."** Runs `legends-coolify env --uuid <app-uuid>` to list configured environment variable names and boolean lifecycle flags (`is_preview`, `is_runtime`, `is_buildtime`) with `values_included: false`, so your agent can verify Dockerfile and Docker Compose variable parity without ever seeing a secret value.
- **"Inspect recent deploys and backups."** Runs `legends-coolify deployments` (active queue, `--uuid` bounded history window, or `--deployment-uuid` single-commit outcome with logs stripped) and `legends-coolify backups --uuid <db-uuid>` (cron frequency, enabled state, and S3 flags with `restore_verified: false` until proven).
- **"Build a rollout plan & attach runbooks."** Runs `legends-coolify plan --uuid <app-uuid>` to generate a 7-point deployment, schema-migration, and rollback checklist, and resolves `legends-coolify resources` so you can read the runbooks directly or attach the SHA-256 hash-locked knowledge pack to [`legends-empire`](https://github.com/avalonreset/legends-empire).

## Architecture: pinned read-only API plane and SHA-256 runbook vault

![How read-only Coolify governance and Empire runbooks work](assets/cards/r1/slot-4-coolify-architecture.svg)

### 1. Pinned read-only HTTPS transport and SSRF guard (`legends_coolify/client.py`)

Every live request passes through a hardened standard-library transport before a socket opens:

- **Fixed GET allowlist:** Only `/health`, `/version`, `/applications`, `/databases`, `/services`, `/servers`, `/projects`, `/applications/<uuid>`, `/applications/<uuid>/envs`, `/databases/<uuid>/backups`, `/deployments`, `/deployments/<uuid>`, paginated `/deployments/applications/<uuid>?skip=M&take=N`, `/vulnerabilities`, `/(applications|databases|services)/<uuid>/vulnerabilities`, `/servers/<uuid>/image-scanning`, `/dns/zones`, and `/(applications|services)/<uuid>/dns` are permitted (see [routes.json](routes.json)). Every mutating or log-export endpoint is rejected offline before network access.
- **DNS pinning, redirect refusal, and proxy isolation:** The client requires verified `https://` origins without credentials, paths, or query strings, ignores ambient proxy environment variables, refuses all `3xx` redirects (`NoRedirect`), caps responses at `8 MiB`, and rejects duplicate JSON keys.
- **Loopback, metadata, and private-LAN controls:** Loopback (`localhost`, `127.0.0.0/8`, `::1`), unspecified (`0.0.0.0/8`), multicast, and cloud link-local metadata (`169.254.0.0/16`, `fe80::/10`) addresses are blocked unconditionally. Private RFC1918, IPv6 ULA, and Tailscale (`100.64.0.0/10`, `.ts.net`) origins are rejected by default unless you explicitly pass `--allow-private-host` (or set `COOLIFY_ALLOW_PRIVATE_HOST=1`) for an authorized private-LAN Coolify server.

### 2. CLI command surfaces (`legends-coolify`)

| Surface | `legends-coolify` Command | What It Verifies |
| :--- | :--- | :--- |
| **Offline & Live Readiness** | `doctor`, `doctor --live` | Offline package and knowledge-pack SHA-256 verification (`doctor`), or live `/health` check plus authenticated `/applications` UUID verification and `/version` readback (`doctor --live`). |
| **Estate Inventory & Health** | `inventory`, `health` | Whitelisted summaries across `applications`, `databases`, `services`, `servers`, and `projects`. Records per-endpoint errors as `"status": "partial"` (exit code `1`) rather than hiding failed collections as zero resources. |
| **Secret-Free Env Hygiene** | `env --uuid <app-uuid>` | Emits variable key names and `is_preview`, `is_runtime`, `is_buildtime` scope booleans with `values_included: false`. Never exports secret values even for variables marked public. |
| **Database Backup Schedules** | `backups --uuid <db-uuid>` | Emits schedule UUIDs, `enabled`, `frequency`, and `save_s3` flags alongside `restore_verified: false` and `execution_success_verified: false`. |
| **Deployment Queue & History** | `deployments [--uuid \| --deployment-uuid]` | Inspects queued/in-progress deployments, bounded per-app history windows (`--limit 1..50`, `--skip 0..100000`), or a single deployment UUID with normalized outcomes (`active`, `finished`, `failed`, `cancelled`), zero build-log leakage, and explicit resource-scoped API token visibility notes. |
| **Vulnerability & Image Scan Audit** | `vulnerabilities`, `image-scanning --uuid <server-uuid>` | Inspects team-wide or per-resource (`--application`, `--database`, `--service`) vulnerability summaries and server image-scanning config/status; handles both wrapped JSON envelopes and plain JSON arrays with `X-Total-Count`. |
| **Read-Only DNS Inspection** | `dns [--application \| --service <uuid>]` | Inspects Coolify `/dns/zones` and resource DNS metadata read-only; enforces the single-writer DNS boundary where [`legends-cloudflare`](https://github.com/avalonreset/legends-cloudflare) owns Cloudflare DNS writes. |
| **Advisory Rollout Checklist** | `plan --uuid <app-uuid>` | Verifies target application UUID identity and returns a 7-point pre-deployment, single-writer migration, and rollback checklist with `executed: false`. |
| **Knowledge Pack Discovery** | `resources` | Offline JSON resolution of `root`, `recipe`, `pack_dir`, `pack_manifest`, and `pack_files` across wheel installs (`package_data`) and source checkouts (`checkout`), verifying every file's SHA-256 hash. |

### 3. Attachable Empire knowledge pack and operational runbooks (`wiki/` & `knowledge/coolify/`)

Source and wheel installations bundle the complete source-cited Coolify operational library. You can browse [wiki/index.md](wiki/index.md) directly in GitHub or your code editor without credentials, or attach `knowledge/coolify/pack.json` (`legends.knowledge-pack/v1`) into a [`legends-empire`](https://github.com/avalonreset/legends-empire) vault shelf (`wiki/library/legends-coolify/coolify`) via hash-locked preview and apply. Runbooks cover API permissions, inventory and health layers, environment/TLS/CORS parity, database backup and restore proofs, single-writer migrations, PaaS version drift, and the boundary between [`legends-hetzner`](https://github.com/avalonreset/legends-hetzner), [`legends-cloudflare`](https://github.com/avalonreset/legends-cloudflare), and Coolify.

## Ad-hoc docker ssh & dashboard clicks vs `legends-coolify`

![Comparison: Ad-hoc docker ssh & dashboard clicks vs Verified PaaS control plane // legends-coolify](assets/cards/r1/slot-5-adhoc-vs-coolify.svg)

## Quick start

Set `COOLIFY_BASE_URL` to your HTTPS instance origin (for example `https://coolify.example.com`) and `COOLIFY_API_TOKEN` to a read-permission token loaded from your secret manager. Pass `--allow-private-host` (or `COOLIFY_ALLOW_PRIVATE_HOST=1`) only when inspecting an authorized private-LAN or Tailscale Coolify origin.

```sh
# 1. Verify offline knowledge pack integrity and live authenticated Coolify readiness
legends-coolify doctor
legends-coolify doctor --live

# 2. Audit full estate inventory and container health across apps, databases, and services
legends-coolify inventory
legends-coolify health

# 3. Inspect application environment variable keys and build/runtime scopes (zero secret values)
legends-coolify env --uuid YOUR_APPLICATION_UUID

# 4. Check database backup schedules and deployment queues or history windows
legends-coolify backups --uuid YOUR_DATABASE_UUID
legends-coolify deployments
legends-coolify deployments --uuid YOUR_APPLICATION_UUID --limit 10 --skip 0
legends-coolify deployments --deployment-uuid YOUR_DEPLOYMENT_UUID

# 5. Audit vulnerabilities, server image scanning, and read-only Coolify DNS zones
legends-coolify vulnerabilities
legends-coolify vulnerabilities --application YOUR_APPLICATION_UUID
legends-coolify image-scanning --uuid YOUR_SERVER_UUID
legends-coolify dns

# 6. Generate a 7-point pre-deployment and rollback checklist or resolve knowledge-pack paths
legends-coolify plan --uuid YOUR_APPLICATION_UUID
legends-coolify resources
```

Inspection commands emit JSON to standard output or write to a new private file with `--out /path/to/private/report.json` (`O_CREAT | O_EXCL`, mode `0600` on POSIX, refusing existing files, symlinks/junctions across the full ancestor chain, and Windows Controlled Folder Access directories).

## Reference

<details>
<summary><strong>Agent setup (via <code>cto-legends</code>) and standalone installation</strong></summary>

### Agent setup (via `cto-legends`)

The shared [`cto-legends`](https://github.com/avalonreset/cto-legends) skill discovers the module and loads its [agent recipe](docs/AGENT-RECIPE.md) on demand. It is the only registered skill; no additional module skill or model subscription is required by this package. Coolify itself ships a built-in Streamable HTTP `/mcp` server (off by default on self-hosted instances) and an official [`coolify-cli`](https://github.com/coollabsio/coolify-cli) for live execution; `legends-coolify` intentionally remains a deterministic, strictly read-only HTTPS CLI so agents can audit infrastructure with a fixed GET allowlist, local secret/log stripping, forward-compatible response parsing, and offline runbooks before any authorized mutation. See [docs/AGENT-RECIPE.md](docs/AGENT-RECIPE.md) and [references/sources.md](references/sources.md) for pinned upstream compatibility versions.

```sh
cto-legends sync --apply
cto-legends install legends-coolify --apply
cto-legends handoff legends-coolify
cto-legends run legends-coolify -- doctor
```

For an existing managed installation, use `cto-legends update legends-coolify --apply`. Omit `--apply` to preview installation or updates.

### Standalone install

Requires Python 3.11 or newer on Windows, macOS, or Linux using only the Python standard library. See [validation](docs/VALIDATION.md) for tested platforms and limits.

```sh
git clone https://github.com/avalonreset/legends-coolify.git
cd legends-coolify
python -m pip install .
legends-coolify doctor
legends-coolify resources
```

</details>

<details>
<summary><strong>Where it fits in the Legends ecosystem and optional <code>legends-empire</code> attachment</strong></summary>

| Component | Responsibility |
| :--- | :--- |
| [`legends-hetzner`](https://github.com/avalonreset/legends-hetzner) | Inspect, size, and provision Hetzner Cloud servers through hash-locked provider workflows. |
| [`legends-cloudflare`](https://github.com/avalonreset/legends-cloudflare) | Audit and govern DNS records, zone settings, and edge TLS routing (single-writer owner of Cloudflare DNS writes; Coolify `/dns` routes stay read-only in `legends-coolify`). |
| [Coolify](https://coolify.io/) | Build and run applications, services, and databases on your chosen servers. |
| `legends-coolify` | Audit that Coolify platform over read-only HTTPS and guide your agent through source-cited operational runbooks. |
| [`legends-empire`](https://github.com/avalonreset/legends-empire) | Attach reusable module reference packs alongside your private project notes, decisions, and receipts. |
| [`cto-legends`](https://github.com/avalonreset/cto-legends) | Discover, install, update, and hand off every module through one central skill router. |

For optional [`legends-empire`](https://github.com/avalonreset/legends-empire) attachment, follow [the knowledge guide](docs/KNOWLEDGE.md) and [the attachment procedure](docs/KNOWLEDGE-PACK.md). Managed references remain separate from your private inventory, decisions, and receipts; updates preserve user notes and refuse conflicting reference edits fail-closed.

</details>

<details>
<summary><strong>Repository layout, verification, and FAQ</strong></summary>

| Location | Purpose |
| :--- | :--- |
| `routes.json` | Machine-readable catalog of every read-only command, endpoint, required Coolify token ability, and `$0` cost tag ([routes.json](routes.json)) |
| `wiki/` | Reusable source-cited Coolify operational runbooks and navigation ([wiki/index.md](wiki/index.md)) |
| `references/` | Dated source evidence and claim coverage ([references/sources.md](references/sources.md)) |
| `templates/` | Starting points for private operational records ([templates/private-operation-receipt.md](templates/private-operation-receipt.md)) |
| `knowledge/coolify/` | Versioned, SHA-256-pinned `legends-empire` reference pack ([knowledge/coolify/pack.json](knowledge/coolify/pack.json)) |
| `legends_coolify/` | Portable zero-dependency read-only Python CLI (`cli.py`, `client.py`, `resources.py`) |
| `tests/` | Hermetic transport, SSRF, output-safety, packaging-mirror, and knowledge-pack test suite |
| `skills/cto-legends/SKILL.md` | Pinned copy of the central [`cto-legends`](https://github.com/avalonreset/cto-legends) router skill |

```sh
python -m unittest discover -s tests -v
python scripts/check_release.py
python -m legends_coolify doctor
```

**Does `legends-coolify` deploy, restart, or mutate Coolify resources?**
No. `legends-coolify` is strictly read-only. It audits applications, databases, services, servers, environment variable metadata (never secret values), backup schedules, and deployment history, and generates advisory 7-point deployment checklists.

**Why does `legends-coolify` refuse HTTP, redirects, or unapproved private IPs?**
The transport requires verified HTTPS origins, pins resolved DNS IPs, refuses `3xx` redirects, and ignores ambient proxy variables so Bearer tokens are never forwarded over unverified links or leaked to internal metadata endpoints.

</details>

## Contributing, security, and license

Read [CONTRIBUTING.md](CONTRIBUTING.md), [AGENTS.md](AGENTS.md), [SECURITY.md](SECURITY.md), [PRIVACY.md](PRIVACY.md), and [docs/RELEASE.md](docs/RELEASE.md).

MIT licensed. Documentation links to upstream sources; no Coolify source code is bundled. See [NOTICE](NOTICE), [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md), and [SUPPORT.md](SUPPORT.md).

## Start here

Paste the [agent handoff block](#top) at the top of this page into your coding agent, let it wire the `cto-legends` router skill, and say "audit our Coolify apps and health". Every command it runs against Coolify is read-only. The one-time `cto-legends install legends-coolify --apply` step writes the module to your machine; nothing after that changes your Coolify instance.

Running a business and not a terminal? Message Avalon Reset at [cto-legends.com/dm](https://cto-legends.com/dm) by text or voice note. It is free, and it goes straight to his desk. If you already know you want your own stack looked at, the $1,024 business intelligence plan is a written diagnosis with the evidence behind every call, plus a 10-15 minute recorded walkthrough of what to cut, fix and automate first, within 48 hours of getting your details. It is on [cto-legends.com/home#home-offer](https://cto-legends.com/home#home-offer).

<p align="center"><a href="https://cto-legends.com/dm"><img src="assets/cards/r1/slot-7-message-avalon-reset.svg" width="100%" alt="Want this way of working applied to your own stack? Message Avalon Reset at cto-legends.com/dm"></a></p>

<p align="center"><a href="https://github.com/stars/avalonreset/lists/cto-legends"><img src="assets/cards/r1/slot-collection-star-shrine.svg" width="100%" alt="GitHub Star List: The complete cto-legends collection on one page. Bookmark or star the router and every module from a single GitHub list."></a></p>

**Specification & benchmarks on cto-legends.com:**
- **Module specification & architecture matrix:** [cto-legends.com/modules/legends-coolify](https://cto-legends.com/modules/legends-coolify)
- **Related engineering dispatches:** [Hetzner vs DigitalOcean: The $850 Cloud Invoice Audit](https://cto-legends.com/blog?post=hetzner-vs-digitalocean) · [How Zapier Alternatives Bill a 500-Item Webhook Loop](https://cto-legends.com/blog?post=zapier-alternatives) · [How to Choose MCP vs CLI Tools Without Context Bloat](https://cto-legends.com/blog?post=mcp-vs-cli)
- **Ecosystem hub:** [cto-legends.com/home](https://cto-legends.com/home)
