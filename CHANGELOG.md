# Changelog

## 0.3.0 - 2026-12-02

- Upgrade upstream Coolify API and runbook coverage from `v4.4.6` to `v4.7.10` with forward compatibility for `v4.8.0-rc.1`.
- Add read-only CLI inspection commands (`$0` cost, `read` ability only):
  - `vulnerabilities` (`GET /api/v1/vulnerabilities`, plus `--application`, `--database`, and `--service` scoped views and optional `--page` / `--per-page` pagination).
  - `image-scanning` (`GET /api/v1/servers/{uuid}/image-scanning` via `--uuid` or `--server`).
  - `dns` (`GET /api/v1/dns/zones`, plus `--application` and `--service` views) with explicit single-writer DNS boundary notes alongside `legends-cloudflare`.
- Add forward-compatible collection parsing (`extract_collection` and `Client.get_with_meta`) that handles both Coolify `v4.7.x` wrapped JSON envelopes (`data`, `resources`, `findings`, `zones`, `records`, `hostnames`) and `v4.8.0-rc.1` plain JSON arrays with `X-Total-Count` response headers.
- Annotate `deployments` reports with `scope_note` documenting Coolify `v4.6+` resource-scoped API token visibility limits.
- Add machine-readable `routes.json` at repository root documenting every read-only command, endpoint, required Coolify token ability, and `$0` cost tag, and ship it in `MANIFEST.in` and wheel `_data/` mirroring.
- Refresh `knowledge/coolify/vault/`, `wiki/`, `references/sources.md`, `docs/AGENT-RECIPE.md`, `README.md`, and `knowledge/coolify/pack.json` hashes: document `v4.6+` scoped API tokens (`read`, `read:sensitive`, `write`, `delete`, `deploy`, `root`, and `v4.8.0-rc.1` `terminal`), Traefik `v3.8` default, `v4.8.0-rc.1` plain-array pagination, Coolify's built-in Streamable HTTP `/mcp` server (`v4.5.0+`), `coolify-cli v1.11.0`, and the single-writer DNS boundary alongside `legends-cloudflare`.
- Sync vendored `cto-legends` router skill pin (`ff90a8bd2348`) and `docs/router-provenance.json`.

## 0.2.5 - 2026-11-22

- Sync vendored `cto-legends` router skill pin (`69ddc4f68faa`), enforce LF line endings via `.gitattributes`, and standardize release artifact checksums.

## 0.2.4 - 2026-11-21

- Add `scripts/render_cards.py` and render 7 outlined Legends Font `r1` SVG architecture and workflow cards under `assets/cards/r1/`, removing the duplicate root `assets/collection-star-shrine.svg`.
- Rewrite `README.md` to the evergreen CTO Legends architecture standard with plain english execution chains, two-chamber architecture documentation, collapsible `<details>` reference drawers, and zero hardcoded version or module-count strings.
- Include `.svg` assets in `MANIFEST.in` and `setup.py` wheel `_data/` mirroring so installed wheel distributions resolve all local card links offline.
- Synchronize package and knowledge-pack version `0.2.4` across `pyproject.toml`, `legends_coolify/__init__.py`, `knowledge/coolify/pack.json`, `docs/KNOWLEDGE-PACK.md`, `CITATION.cff`, and `scripts/check_release.py`.

## 0.2.3 - 2026-11-11

- Enforce DNS resolution and IP pinning in `legends_coolify/client.py`: always block loopback, unspecified, multicast, and link-local metadata (`169.254.0.0/16`, `fe80::/10`) targets, and reject private RFC1918, ULA, and Tailscale/CGNAT addresses unless `--allow-private-host` (`COOLIFY_ALLOW_PRIVATE_HOST=1`) is explicitly supplied.
- Enforce full ancestor-chain symlink/junction refusal (`check_no_symlink_chain` with macOS `/var`, `/tmp`, `/etc` allowance) and Windows Controlled Folder Access (CFA) directory protection on `--out` report paths in `legends_coolify/cli.py`.
- Remove founder path residue in `docs/KNOWLEDGE-PACK.md`, document `legends-coolify resources` and `--allow-private-host` in `docs/AGENT-RECIPE.md` and `AGENTS.md`, and fix CommonMark code-span backtick formatting in `CHANGELOG.md`.
- Add `PRIVACY.md` and include `.legends-router-pin`, `CODE_OF_CONDUCT.md`, and `PRIVACY.md` across `MANIFEST.in`, `setup.py` wheel `_data/` mirroring, and `scripts/check_release.py`.

## 0.2.2 - 2026-11-05

- Add `.legends-module`, `docs/router-provenance.json`, and `THIRD_PARTY_NOTICES.md`, remove duplicate `NOTICE.md` and tracked `.obsidian/app.json`, and standardize the ``## Agent setup (via `cto-legends`)`` section in `README.md`.
- Upgrade `scripts/check_release.py`, `AGENTS.md`, and `docs/AGENT-RECIPE.md` with Windows Defender / EDR anti-ransomware guardrails and knowledge pack hash verification.
- Pin `avalonreset/legends-empire` `v0.3.4` (`1ede96ad670b60b215b66457369691da6c61d017`) and `pip>=26.2.2` in `.github/workflows/checks.yml`.

## 0.2.1 - 2026-10-29

- Raise minimum supported Python runtime to Python 3.11 (`requires-python = ">=3.11"`) across package metadata, documentation, and multi-OS CI.
- Harden `.github/workflows/checks.yml` with 40-character commit SHA action pins and upgrade `pip>=26.2.2` before package installation.

## 0.2.0 - 2026-10-10

- Inspect running deployments, bounded application deployment history and a
  selected deployment without exporting logs or executing changes.
- Reject malformed readiness responses and incomplete list envelopes instead
  of treating them as successful collections. Validate deployment identity
  and history windows.
- Improve HTTP error guidance, credential validation and report-file handling.

- Package the source-cited knowledge library and agent instructions with the
  wheel; expose installed resource paths without requiring credentials.
- Add an optional versioned Empire knowledge pack with explicit reference
  ownership, private-note preservation and conflict-aware updates.
- Refresh official-source guidance and explain the provider/platform boundary
  between Legends Hetzner and Coolify.
- Expand cross-platform artifact and knowledge-attachment verification.
- Improve generic onboarding, repository presentation and release procedures,
  including researched metadata and verified social-preview publication.

The module remains read-only. Deployment plans are advisory, resource status
does not certify application health, and backup metadata does not prove restore
capability. Empire attachment is optional and never occurs during installation.

## 0.1.0 - 2026-09-26

- First portable public edition of legends-coolify.
- Source-cited Coolify vault with reusable operational runbooks and private-record templates.
- Standard-library read-only CLI for inventory, resource status, environment names, backup schedules and advisory deployment planning.
- Offline and authenticated live doctor; explicit partial collection failures.
- Fixed GET allowlist, verified HTTPS, no redirects, names-only environment reports, bounded responses and no provider error-body output.
- Central CTO router recipe; no standalone module skill registration.

The earlier private PowerShell house implementation remains separate. This release does not deploy or modify resources.
