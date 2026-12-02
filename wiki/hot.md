# Current focus

Knowledge baseline: 2026-12-02 (Coolify `v4.7.10` stable pin with `v4.8.0-rc.1` forward compatibility; prior baselines 2026-10-10 and 2026-09-26).

The vault covers safe inspection and planning across API access, health, vulnerabilities, server image scanning, read-only DNS inspection, configuration, recovery, migration, lifecycle planning, and the Hetzner/Cloudflare/Coolify boundaries. It contains no private infrastructure inventory and no production execution receipts.

Before declaring a target ready, record its version privately (`doctor --live` reads `instance_version`), run the implemented checks, and identify unsupported or unobserved evidence explicitly. Backup schedule metadata alone does not prove recoverability. API reachability alone does not prove application health. On Coolify `v4.6+`, resource-scoped API tokens can make `deployments`, `inventory`, or `vulnerabilities` appear smaller or empty without indicating an empty team estate.

Next knowledge improvements should follow real user failures or an upstream behavior change (such as `v4.8.0` GA stabilization of plain-array `X-Total-Count` pagination and `coolify.json` Config-as-Code exports). Publish only sanitized, reusable findings.

See [maintenance](knowledge-maintenance.md), [source ledger](../references/sources.md), and [log](log.md).
