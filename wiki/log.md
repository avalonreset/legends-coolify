# Knowledge log

## 2026-12-02: Live Coolify v4.7.x schema alignment for vulnerabilities, image-scanning, and DNS

Aligned the read-only `vulnerabilities`, `image-scanning`, and `dns` parsers, `routes.json`, [PaaS lifecycle and version drift](paas-lifecycle-and-versions.md), and the [agent recipe](../docs/AGENT-RECIPE.md) with observed Coolify `v4.7.x` response schemas: scoped `wrapped:findings` envelopes (with `off_reason`, `security`, `images` count, and `pagination`), nested `security` status/counts on global `/vulnerabilities` (noting that global `/vulnerabilities` returns the full summary while scoped `findings` paginates), Syft+Grype `is_image_scan_enabled` and `scanner_state` configuration on `/servers/{uuid}/image-scanning`, and `wrapped:hostnames` (`default_address`, `public_addresses`, `hostnames`) on resource `/dns` routes, while preserving `v4.8.0-rc.1` plain-array + `X-Total-Count` support. Rebuilt `knowledge/coolify/pack.json` hashes for `0.3.0`.

Evidence level: read-only live Coolify `v4.7.x` response shapes verified alongside hermetic regression tests. This entry does not attest to live deployments, backup execution, restore drills, or production security certification.

## 2026-12-02: Coolify v4.7.10 / v4.8.0-rc.1 refresh and read-only security/DNS routes

Upgraded upstream Coolify coverage from `v4.4.6` to **`v4.7.10`** (349 API routes) with forward compatibility for **`v4.8.0-rc.1`** (385 API routes) across the [source ledger](../references/sources.md) (S23-S29), [API and permissions](api-and-permissions.md), [PaaS lifecycle and version drift](paas-lifecycle-and-versions.md), [deployment and rollback](deployment-and-rollback.md), [environment, TLS and CORS](environment-tls-cors.md), [Coolify and Hetzner boundary](coolify-hetzner-boundary.md), and the [agent recipe](../docs/AGENT-RECIPE.md). Added read-only `vulnerabilities`, `image-scanning`, and `dns` CLI commands with forward-compatible parsing for both wrapped envelopes and `v4.8.0-rc.1` plain JSON arrays (`X-Total-Count`), added `routes.json`, documented Coolify `v4.6+` resource-scoped API tokens (`read`, `read:sensitive`, `write`, `delete`, `deploy`, `root`, plus `v4.8.0-rc.1` `terminal`), Traefik `v3.8` default, Coolify's built-in Streamable HTTP `/mcp` server (`v4.5.0+`) and `coolify-cli v1.11.0`, and the explicit single-writer DNS boundary alongside `legends-cloudflare`. Rebuilt `knowledge/coolify/pack.json` hashes for `0.3.0`.

Evidence level: documentation and pinned upstream releases/routes reviewed. This entry does not attest to live deployments, backup execution, restore drills, or production security certification.

## 2026-10-10: deployment status reads

Covered the `deployments` command (running list, bounded history with `--limit`/`--skip`, single by UUID) in the [deployment note](deployment-and-rollback.md), the [vault index](index.md), and the [agent recipe](../docs/AGENT-RECIPE.md). Route shapes, `read` ability, skip/take behavior, and the `{count, deployments}` envelope are pinned to Coolify v4.4.6 in ledger sources S20-S22 ([sources](../references/sources.md)). Rebuilt the optional Empire knowledge pack from current sources after the QA staging deletion.

Evidence level: documentation and pinned upstream source reviewed. This entry does not attest to live deployments, backup execution, restore drills, router distribution, or Brainstein audit completion.

## 2026-10-10: second source review plus lifecycle and boundary notes

Re-read all fourteen original sources; every URL still resolves and supports its claims, with behavior refinements noted in the [source ledger](../references/sources.md). Added a migration source, the release-notes feed, two Hetzner app sources, and the Empire knowledge-packs contract. Added [PaaS lifecycle and version drift](paas-lifecycle-and-versions.md) and [Coolify and Hetzner boundary](coolify-hetzner-boundary.md); strengthened health-versus-status, backup-versus-restore, permission, and troubleshooting notes from the re-read. Shipped the optional Empire knowledge pack under `knowledge/coolify/`.

Evidence level: documentation reviewed. This entry does not attest to live backups, restore drills, deployment success, router distribution, or Brainstein audit completion.

## 2026-09-26: initial public baseline

Created linked guidance and a dated source ledger from current official Coolify documentation and MDN's CORS reference. Added templates for private operational receipts and public source updates. Kept house infrastructure and earlier private implementation outside this vault.

Evidence level: documentation reviewed. This entry does not attest to live backups, restore drills, deployment success, router distribution, or Brainstein audit completion.

Return to [index](index.md).
