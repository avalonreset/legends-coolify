# Operating legends-coolify

This is an on-demand module recipe, not a registered skill. The central `cto-legends` router owns discovery.

## Select knowledge first

Read `wiki/index.md`. Choose the runbook matching the requested outcome. Follow its source links when versions or deployment behavior matter. The vault is reusable knowledge; the user's own private workspace holds selected instance, team, resource IDs, evidence and decisions.

## Readiness

1. Run `legends-coolify doctor` (or `cto-legends run legends-coolify -- doctor`). This is offline and does not prove connectivity.
2. For authorized read-only work, ensure `COOLIFY_BASE_URL` and `COOLIFY_API_TOKEN` are supplied securely by the user's environment. No automatic secret-file loading.
3. Run `doctor --live`. A successful health page alone is insufficient; this also requires an authenticated application list.
4. Run the chosen command. Return its exact collection errors and limitations. If the API response shape differs, report it rather than calling missing data an empty success.

| Goal | Command | Interpretation |
|---|---|---|
| Packaged resources | `resources` | Installed recipe and knowledge-pack paths (offline, no `--out`) |
| Inventory | `inventory` | Team-visible resources, selected fields only |
| Resource status | `health` | Container/resource state, not business function |
| Environment review | `env --uuid UUID` | Names and flags, no values |
| Database backups | `backups --uuid UUID` | Schedule metadata, not success or restore proof |
| Deployment planning | `plan --uuid UUID` | Advisory checklist only |
| Running deployments | `deployments` | Queued and in-progress only, selected metadata, no logs; may be scope-limited by Coolify v4.6+ resource-scoped API tokens |
| Deployment history | `deployments --uuid UUID [--limit N] [--skip M]` | Bounded newest-first window with totals; `--limit` 1-50, `--skip` 0-100000; subject to v4.6+ token scoping |
| Single deployment | `deployments --deployment-uuid UUID` | One deployment; response UUID must match |
| Vulnerabilities | `vulnerabilities [--application \| --database \| --service UUID] [--page N] [--per-page M]` | Read-only vulnerability scan metadata; handles v4.7.x wrapped `resources` (full summary with nested `security` status/counts; global route ignores pagination) and scoped paginated `findings`, plus v4.8.0-rc.1 plain arrays with `X-Total-Count` |
| Server image scanning | `image-scanning --uuid SERVER_UUID` | Read-only server Syft+Grype image-scanning settings (`is_image_scan_enabled`, `scanner_state`, memory/CPU/timeout limits) and scan metadata (`--server` alias accepted); never triggers scans |
| DNS inspection | `dns [--application \| --service UUID]` | Read-only Coolify `/dns/zones` or resource DNS metadata (`default_address`, `public_addresses`, `hostnames`); single-writer boundary applies (`legends-cloudflare` owns DNS writes) |

Machine-readable route metadata, required Coolify token abilities (`read` only; never `read:sensitive` or mutating scopes), and `$0` cost tags live in [routes.json](../routes.json).

All inspection commands (everything except `resources`) accept `[--out PATH]` and `[--allow-private-host]` (or `COOLIFY_ALLOW_PRIVATE_HOST=1` in the environment when connecting to a self-hosted private-LAN or Tailscale Coolify origin; loopback, unspecified, and link-local `169.254.0.0/16` / `fe80::/10` metadata addresses are always refused). Reports go to a new private file with `--out PATH`, outside managed sources. Report names and UUIDs may still be sensitive. Do not upload reports to a public issue. Ask only for missing target or material authority, not routine read-only confirmation within an authorized task.

## Optional knowledge pack

The vault also ships as an attachable Empire knowledge pack (`knowledge/coolify/pack.json`, schema `legends.knowledge-pack/v1`, suggested home `wiki/library/legends-coolify/coolify`). Attachment is optional and explicit: preview the transaction into a selected vault, review it, then apply with the reviewed plan hash. Managed reference files update with the module; the shelf index and all user notes are never overwritten, and a locally edited reference blocks an update before any mutation. See [knowledge packs](KNOWLEDGE-PACK.md) for the exact commands and ownership table.

## Adjacent official Coolify surfaces and boundaries

Coolify upstream provides official execution surfaces outside this read-only module:

- **Coolify built-in Streamable HTTP MCP server (`https://<instance>/mcp`):** Added in Coolify `v4.5.0`, off by default on self-hosted instances (`Settings > Advanced > MCP server`), enabled on Coolify Cloud, and independent of the REST API toggle. It exposes upstream control-plane tools directly and can include mutating capabilities depending on token abilities.
- **Official `coolify-cli` (`v1.11.0`):** Supports operational commands (such as `audit list`, `database import`, and deployments) under explicit user authorization.
- **Why `legends-coolify` remains a deterministic read-only CLI:** `legends-coolify` enforces a fixed read-only GET allowlist, pinned HTTPS without redirects or ambient proxies, local secret-value and build-log stripping, forward-compatible envelope checks (`v4.7.10` wrapped JSON and `v4.8.0-rc.1` plain arrays with `X-Total-Count`), and an offline SHA-256-verified knowledge pack without opening a mutating MCP tool surface.
- **Single-writer DNS boundary alongside `legends-cloudflare`:** Coolify `v4.5+` Cloudflare Tunnel and `/dns/zones` routes overlap DNS management. `legends-coolify dns` is strictly read-only inspection; `legends-cloudflare` owns Cloudflare DNS writes and zone record mutations.

## Limits

- HTTPS instance origin only. Certificate verification stays enabled; redirects and implicit proxies are disabled.
- No generic endpoint runner, mutation flag, logs export, environment values, public app probing, remote shell or schema migration.
- Coolify versions differ (current vault coverage targets `v4.7.10` with forward compatibility for `v4.8.0-rc.1`). Coolify `v4.6+` supports resource-scoped API tokens (`read`, `read:sensitive`, `write`, `delete`, `deploy`, `root`, plus `v4.8.0-rc.1` `terminal`), so fewer or empty results in `deployments`, `inventory`, or `vulnerabilities` can reflect token scope limits rather than an empty estate. `read` permission is sufficient for all commands in this module.
- For execution outside this read-only module, select an official Coolify surface (`coolify-cli`, UI, API, or self-hosted `/mcp` if explicitly enabled) under the user's exact authorization. Do not pretend the advisory plan performed a change.

## Learn from the work

Keep the private receipt in the selected workspace. Propose a sanitized general lesson for `wiki/` with dated sources and a reproducible check; never copy raw incidents, secrets or client resource IDs into the distributed vault.

## EDR and Security Guardrails

- Never spawn hidden consoles, execution-policy bypass shell wrappers, or background localhost daemons.
- Never read local browser profile databases, DPAPI stores, or third-party credential stores.
- Never print raw API keys or tokens in stdout, stderr, or logs.
- Never follow symlinks or overwrite existing files when writing `--out` reports (`O_CREAT | O_EXCL` new-file semantics only).
- Use only the explicit `COOLIFY_BASE_URL` and `COOLIFY_API_TOKEN` environment variables over verified HTTPS origins with redirects disabled.
