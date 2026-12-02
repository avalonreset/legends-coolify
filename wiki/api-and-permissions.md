# API and permissions

Coolify's protected API uses Bearer authentication. Tokens are bound to their creating user and team. Self-hosted instances also require API access to be enabled; IP restrictions can apply. A `401` commonly means invalid authentication, while `403` can indicate permissions, role, resource scope, or instance access restrictions. Send the complete token value exactly as shown at creation, including its ID and separator. [Authorization](https://coolify.io/docs/api/authorization)

## Token abilities and resource scoping (Coolify v4.6+ / v4.7.10 / v4.8.0-rc.1)

Coolify v4.6+ documents six API token permissions plus per-resource scoping, and `v4.8.0-rc.1` adds a seventh `terminal` ability for `exec` endpoints. [API tokens](https://coolify.io/docs/core/security/credentials/api-tokens) [Permissions](https://coolify.io/docs/api/permissions)

| Permission | Scope in Coolify | Used by `legends-coolify`? |
| --- | --- | --- |
| `read` | Standard read-only GET inspection endpoints | **Yes (only ability required)** |
| `read:sensitive` | Sensitive fields such as secret env values and container/build logs | No (stripped locally even if present) |
| `write` | Create and update mutations; cannot perform `DELETE` requests on v4.6+ | No |
| `delete` | Destructive `DELETE` requests (split from `write` in v4.6+; `delete` or `root` required) | No |
| `deploy` | Triggering or cancelling deployments and server-path database imports | No |
| `root` | Broad administrative authority across API endpoints | No |
| `terminal` | Container `exec` endpoints (`api.ability:terminal`, added in `v4.8.0-rc.1`) | No |

Resource scoping (v4.6+): tokens can be scoped either to **All resources in the team** or to **Selected** projects, environments, or individual resources. A resource-scoped token returns only deployments, vulnerabilities, and resources within its grant. Fewer results or an empty list in `deployments`, `inventory`, or `vulnerabilities` can reflect token scope limits rather than an empty estate. Do not solve a failed or partial read by reflexively increasing privilege; verify team, resource scope, endpoint support, and target version first.

## Built-in `/mcp` server and `coolify-cli`

Coolify added an official Streamable HTTP MCP server at `https://<instance>/mcp` in `v4.5.0`. It is enabled on Coolify Cloud, **off by default on self-hosted instances** (`Settings > Advanced > MCP server = Enabled`), and operates independently even when REST API access is disabled. [MCP overview](https://coolify.io/docs/mcp/overview) [MCP setup](https://coolify.io/docs/mcp/setup)

Coolify also ships the official [`coolify-cli`](https://github.com/coollabsio/coolify-cli/releases/tag/v1.11.0) (`v1.11.0`), which supports live operational workflows (`audit list`, `database import`, masked sensitive JSON). `legends-coolify` intentionally stays a deterministic, strictly read-only HTTPS CLI with a fixed GET allowlist (`routes.json`), local secret/log stripping, forward-compatible response parsing, and offline runbooks so coding agents can inspect and plan safely before any authorized execution surface is invoked.

## Credential and output hygiene

Store the complete credential in the caller's secret store or process environment. Never put it in a command argument, URL, transcript, example, or receipt. The module uses `COOLIFY_API_TOKEN` and `COOLIFY_BASE_URL`; consult the repository usage instructions for accepted URL syntax.

An allowlisted output schema reduces accidental disclosure; it does not make every name or identifier public. Handle inventory as private operational data. Treat unexpected response shapes as incomplete evidence rather than printing the raw payload.

See [inventory and health](inventory-and-health.md), [troubleshooting](troubleshooting.md), [lifecycle and versions](paas-lifecycle-and-versions.md), and [sources S01-S03, S16, S24-S29](../references/sources.md).
