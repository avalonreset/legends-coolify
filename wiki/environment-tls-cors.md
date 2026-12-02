# Environment, TLS and CORS

Treat configuration correctness as multiple independent checks.

## Environment

`env --uuid` lists variable names; it does not verify values or expose them. Distinguish build-time, runtime, preview, and shared configuration. A saved variable can differ from what a running container uses until the appropriate recreation or build occurs. Note that Coolify `v4.7.7` blocks `{{team.KEY}}` resolution in public PR previews and `v4.7.10` limits PR preview git credentials to the target repository. [Environment variables](https://coolify.io/docs/applications/configuration/environment-variables)

Recommendation: compare required names against application documentation, then validate behavior using an authorized private workflow. Do not infer that a present name has a valid value, or publish connection strings to prove configuration.

## Routing, DNS, and TLS

Confirm the hostname resolves to the intended ingress and that the configured route points to the actual internal listening port. Coolify's HTTPS routing can request certificates through its proxy (new proxies default to `traefik:v3.8` starting in Coolify `v4.7.9`, upgraded from `traefik:v3.7`), but issuance depends on DNS and network reachability. A working dashboard certificate says nothing about a different application's domain. [Domains](https://coolify.io/docs/core/networking/domains)

**Read-only DNS inspection and single-writer boundary:** `legends-coolify dns` inspects `GET /api/v1/dns/zones`, `/api/v1/applications/{uuid}/dns`, and `/api/v1/services/{uuid}/dns` strictly read-only. Coolify `v4.5+` Cloudflare Tunnel and `/dns/zones` features overlap DNS management, so enforce a single-writer DNS boundary: Coolify `/dns` routes remain read-only in `legends-coolify`, while `legends-cloudflare` owns Cloudflare DNS record writes and zone mutations.

## Browser access

CORS is browser enforcement of cross-origin access. A successful command-line request does not establish browser success. Check the actual frontend origin, requested method and headers, preflight result when applicable, and credentials policy. Credentialed access cannot use a wildcard allowed origin. [MDN CORS](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/CORS)

Module recommendation: change application or proxy CORS configuration only after identifying which layer owns the response. Do not disable browser security or widen origins indiscriminately to hide a routing failure.

See [health layers](inventory-and-health.md), [boundaries](coolify-hetzner-boundary.md), [troubleshooting](troubleshooting.md), and [sources S11-S14, S23, S25](../references/sources.md).
