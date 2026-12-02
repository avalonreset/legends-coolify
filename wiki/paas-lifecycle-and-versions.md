# PaaS lifecycle and version drift

Coolify ships fast and documents a rolling surface. This note explains how to plan a PaaS lifecycle (deploy, operate, migrate) without assuming that today's validated behavior matches tomorrow's release.

## Version drift is normal

Coolify moved from `v4.4.6` (317 API routes, 2026-10-09) to **`v4.7.10`** stable (349 API routes, 2026-11-28) and **`v4.8.0-rc.1`** pre-release (385 API routes, 2026-11-29). Key behavior shifts across that window include: [Release notes](https://github.com/coollabsio/coolify/releases)

- **Scoped API tokens & `write`/`delete` split (`v4.6+`):** Tokens support per-project, per-environment, and per-resource scoping alongside `read`, `read:sensitive`, `write`, `delete`, `deploy`, and `root` (`DELETE` requires `delete` or `root`). Deployment and vulnerability queries return only resources inside the token's scope.
- **Built-in Streamable HTTP `/mcp` server (`v4.5.0+`):** Self-hosted instances keep `/mcp` off by default (`Settings > Advanced > MCP server`); it operates independently of the REST API toggle. Pair that awareness with `coolify-cli v1.11.0` for authorized mutations while keeping `legends-coolify` as the deterministic read-only inspection layer.
- **Changed defaults (`v4.7.0`, `v4.7.9`, `v4.7.10`):** `v4.7.0` enables `is_auto_cancel_queued_deployments_enabled` for webhooks by default; `v4.7.9` changes the default proxy image for new proxies from `traefik:v3.7` to **`traefik:v3.8`**; `v4.7.10` binds new Pi-hole template DNS ports to `127.0.0.1` and fixes `POST /api/v1/deploy` returning a non-existent `deployment_uuid` when a commit is already queued.
- **Security hardening (`v4.7.7`, `v4.7.10`):** `v4.7.7` blocks `{{team.KEY}}` resolution in public PR previews and hardens SSO invite linking; `v4.7.10` updates Laravel (`12.74.0`), `serversideup/php` (`v5.2.2`), and `cloudflared` (`2026.11.2`), and restricts PR preview git credentials to the target repository.
- **Forward compatibility for `v4.8.0-rc.1` (`2026-11-29`):** `GET /api/v1/vulnerabilities`, `GET /api/v1/audit-events`, and backup executions switch from wrapped envelopes (`data`, `resources`, `findings`, `executions`, `pagination`) to **plain JSON arrays** with totals in the `X-Total-Count` response header plus `page`/`per_page` parameters. Note that on Coolify `v4.7.x`, global `GET /api/v1/vulnerabilities` returns the full `resources` summary array (with nested `security` status and severity counts) and ignores `page`/`per_page`, while scoped `/applications/{uuid}/vulnerabilities` and `/databases/{uuid}/vulnerabilities` paginate `findings` alongside `off_reason`, `security`, `images`, and `pagination`; `/servers/{uuid}/image-scanning` returns Syft+Grype settings (`is_image_scan_enabled`, `scanner_state`, memory/CPU/timeout fields); and `/applications/{uuid}/dns` returns `default_address`, `public_addresses`, and `hostnames`. `v4.8.0-rc.1` also adds `api.ability:terminal` for `exec`, requires admin approval per commit on fork PR previews by default, returns HTTP 404 instead of 503 for unknown hosts on new servers, and introduces `coolify.json` Config-as-Code export routes (`/environments/{uuid}/config/export`, `/applications/{uuid}/config/export`) plus resource metrics/traffic endpoints.

Consequences for this module:

- Record the target Coolify version privately before any consequential reading (`doctor --live` reports `instance_version`). A receipt without a version cannot be compared with later behavior.
- Treat older live validation targets as dated evidence, not a compatibility promise across minor releases.
- `legends-coolify` handles both `v4.7.x` wrapped envelopes and `v4.8.0-rc.1` plain JSON arrays with `X-Total-Count` on new collection commands (`vulnerabilities`, `dns`, `image-scanning`), while still refusing unrecognized or malformed shapes rather than reporting empty success.
- Recheck permission, schema, backup, and rollback guidance against the installed version before relying on it. See [maintenance](knowledge-maintenance.md).

## Lifecycle planning

Coolify separates image preparation from container replacement. Saving configuration updates stored settings; deploy, redeploy, restart, and rollback each recreate runtime state through different paths with different cache and image behavior. [Configuration overview](https://coolify.io/docs/applications/configuration/overview)

Plan each lifecycle step with its own acceptance and recovery boundary:

1. **Deploy.** Name the exact resource, immutable source or image revision, configuration changes, and the user flow that proves success. Use [deployment and rollback](deployment-and-rollback.md).
2. **Operate.** Know which log answers which question: deployment logs for build and rollout failures, runtime logs for application failures. Viewing container logs needs resource-update permission; API log reads need `read:sensitive` or `root`. Metrics need Sentinel and are unavailable for Compose applications. [Application operations](https://coolify.io/docs/applications/operations/overview)
3. **Move within an instance.** Clone or move resources between projects, environments, and destinations on the same control plane through Resource Operations.
4. **Move between instances.** Coolify provides no single export/import for an application (though `v4.8.0-rc.1` introduces `coolify.json` Config-as-Code export endpoints): recreate the application on the destination, verify it on a temporary domain, move each stateful dependency through its own supported path, then transfer traffic after a final sync with writes stopped. [Migrate an application](https://coolify.io/docs/applications/operations/migrate-between-instances)
5. **Recover.** Instance backup, workload backup, and restore testing are separate evidence items. See [backups and restore](backups-and-restore.md).

This module stays read-only through all five steps: it collects bounded evidence and advisory plans. Execution belongs to an explicitly authorized operator workflow (`coolify-cli`, UI, API, or self-hosted `/mcp` if enabled) under the user's exact authorization, never to the advisory plan itself.

See [migration and single writer](migration-and-single-writer.md) for the writer-ownership rule that every move must satisfy, and [sources S05, S07, S15-S16, S23-S29](../references/sources.md).
