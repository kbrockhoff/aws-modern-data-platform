# Lakehouse Policy Development Lifecycle

**Status:** Draft
**Date:** 2027-01-02
**Related:** [docs/bpmn](bpmn/README.md) (foundation and derived policy
workflows); [docs/roles.md](roles.md) (role catalog and SOD rules)

How access policy for the lakehouse is developed, verified, deployed and
reviewed, for the platform and two tenants, and who owns what.

## Assumptions

- **Development environments.** In practice, dev is a complete separate
  deployment, in the same account or a different one. For this example,
  each tenant's dev work uses separate namespaces on the single platform
  (`a_dev`, `b_dev`, tagged `env = dev`), with synthetic data only.
- **Break-glass is platform-level only.** The `BreakGlass` role (SOD-11) is
  the one emergency override. Tenants have no break-glass of their own.
- **Access follows the initiating user.** A consumer system often runs
  under its own role and serves users of every tenant. That role has no
  data rights. Each request carries the user, and Lake Formation applies
  each tenant's grants to the user's groups and attributes
  ([roles.md](roles.md) section 6b). Tenant policies grant user groups,
  never a system's role.

![Lakehouse policy development lifecycle](lakehouse-policy-lifecycle.svg)

## Ownership

"Owns" means the team decides the policy for that resource: its pull
requests need that team's approval, and it answers for access to it.

| Resource | Owner | Create, update, delete | Read |
|----------|-------|------------------------|------|
| Platform metadata: catalog integration, zones, table buckets, LF-tag keys, data-lake settings | Platform dev team (`PlatformAdmin`) | Platform dev team, through pull requests applied by `platform-deployer` | Platform dev team; tenant deployers read what they need |
| Deployer telemetry: `platform-deployer` and `tenant-deployer-*` sessions, apply runs, `authztools` evidence | Platform dev team (`PlatformAdmin`) | Nobody: append-only, under Object Lock | Platform dev team, and whoever its policy grants |
| Platform telemetry: metrics, logs, Athena query history, Lake Formation audit | Platform ops team (`PlatformOps`) | Nobody deletes; `PlatformOps` sets retention | `PlatformOps`, and whoever its policy grants |
| Tenant metadata (prod): namespaces, table schemas, LF-tag values, data contracts, tenant policy | Tenant owner, per tenant | Tenant owner's team, through pull requests applied by that tenant's deployer | Tenant team; consumers see the metadata of what they may read |
| Tenant data (prod): raw, curated, consumption | Tenant owner, per tenant | **ELT process only** (CDC delivery, dbt), with one scoped exception: `<tenant>-privacy-ops` may update and delete rows in the consent and subject-request tables to handle data-subject requests. The only override is the platform `BreakGlass` role, alerted and reviewed | Users granted by that tenant's policy, directly or through a consumer system |
| Tenant dev namespaces (`<tenant>_dev`): metadata and synthetic data | Tenant dev team (`<tenant>-data-engineer`) | Tenant dev team, **in dev namespaces only** | Tenant dev team |

**Consumers** read only. What they see is decided by the **user**, with
the row and column filters in each tenant's policy:
- all of one tenant's consumption data (Consumer 1, Consumer 4);
- part of one tenant, for example US rows without PII columns (Consumer 2);
- **a consumer system across both tenants** (Consumer 3), such as a
  reporting portal. It runs under one role with no data rights and carries
  each user's identity:
  - user X is in `mdp-a-reporting` and `mdp-b-reporting-eu`, and sees all
    of Tenant A's reporting data and Tenant B's EU rows;
  - user Y is in `mdp-a-reporting` only, and sees nothing of Tenant B
    through the same system.

Each tenant owner grants only their own tenant's groups. The system's
reach into a tenant is exactly what that tenant has granted to the
system's users, so no single approval can open another tenant's data.

## Lifecycle

1. **Author.** The owning team edits Cedar in a branch:
   - `policies/platform/` (platform dev team);
   - `policies/telemetry/deployer.cedar` (platform dev team);
   - `policies/telemetry/platform.cedar` (platform ops team);
   - `tenants/<t>/policies/` (tenant owner);
   - `tenants/<t>/policies/dev/` (tenant dev team).
2. **Validate (ci).** On the pull request, `authztools` runs lint, verify,
   translate and the access diff. Besides each policy's own invariants, it
   proves:
   - every tenant policy stays inside the platform envelope (it cannot
     create LF-tag keys or touch another tenant's resources);
   - no dev policy grants anything in prod;
   - only the ELT principals can create, update or delete prod data,
     except privacy operations on the consent and subject-request tables
     (the platform `BreakGlass` role is outside tenant policies);
   - no tenant policy grants anything to another tenant's groups or roles;
   - no tenant policy grants anything to a consumer system's role.
3. **Approve.** The owning team approves. Each tenant owner approves the
   user groups granted their tenant's data.
4. **Deploy (apply).**
   - `platform-deployer` applies the platform and telemetry policies.
   - `tenant-deployer-a` and `tenant-deployer-b` each apply only their own
     tenant's prod and dev policies.
   - Derived policies follow (see [docs/bpmn](bpmn/README.md), workflow 2).
5. **Verify.** A drift check runs against the plan, and `authztools` writes
   a signed evidence bundle to the audit evidence store.
6. **Operate and review.**
   - Platform telemetry goes to `PlatformOps`, and deployer telemetry to the
     platform dev team (`PlatformAdmin`).
   - Any `BreakGlass` use raises an alert and needs a review.
   - Owners run periodic access reviews. Their findings, and any new access
     requests, become the next pull request.

This is the foundation policy workflow of [docs/bpmn](bpmn/README.md),
applied to the lakehouse. The platform policy is the foundation for the
platform's own resources. Each tenant policy is the foundation for its
tenant's data.

## Policy Sketch

Illustrative Cedar for Tenant A (entity and attribute names are not
final):

```cedar
// ELT owns create, update and delete on prod data.
permit (
  principal in Role::"a-elt",
  action in [Action::"create", Action::"update", Action::"delete"],
  resource in Tenant::"a"
) when { resource.env == "prod" && resource.kind == "data" };

// Privacy operations: the one scoped exception to ELT-only writes.
permit (
  principal in Role::"a-privacy-ops",
  action in [Action::"read", Action::"update", Action::"delete"],
  resource in Tenant::"a"
) when {
  resource.env == "prod" && resource.kind == "data" &&
  (resource.table == "consent" || resource.table == "subject_request")
};

// The dev team: data and metadata operations in dev, never governance.
permit (
  principal in Role::"a-dev",
  action in [Action::"create", Action::"read", Action::"update", Action::"delete"],
  resource in Tenant::"a"
) when { resource.env == "dev" };
// In prod it may read metadata only.
permit (
  principal in Role::"a-dev",
  action == Action::"read",
  resource in Tenant::"a"
) when { resource.env == "prod" && resource.kind == "metadata" };
forbid (
  principal in Role::"a-dev",
  action in [Action::"create", Action::"update", Action::"delete"],
  resource in Tenant::"a"
) when { resource.env == "prod" };
forbid (
  principal in Role::"a-dev",
  action in [Action::"grant", Action::"set_lf_tag"],
  resource in Tenant::"a"
);

// Users in the a-reporting group read part of A, through any registered
// consumer system. Tenant B's policy grants its own groups, such as
// b-reporting-eu with an EU row filter. No consumer system is a principal.
permit (
  principal in Group::"a-reporting",
  action == Action::"read",
  resource in Tenant::"a"
) when {
  resource.zone == "consumption" && resource.sensitivity != "pii"
};
```

## Mapping to the Role Catalog

| Team or process | Roles in [docs/roles.md](roles.md) |
|-----------------|-------------------------------------|
| Platform dev team | `PlatformAdmin` (read-only console; changes through pull requests), `DomainOwner` |
| Platform ops team | `PlatformOps` |
| Emergency override | `BreakGlass` (platform only) |
| Tenant owner | `<tenant>-data-owner` |
| Tenant dev team | `<tenant>-data-engineer`, with write rights in `<tenant>_dev` only |
| ELT process | pgaurora CDC roles and `dbt-<tenant>` |
| Consumers, direct | Tenant permission sets: `<tenant>-analyst-<region>`, `<tenant>-pii-analyst` |
| Consumers, through systems | Consumer systems (section 6b) and agents (section 6a), authorized by the user's groups, such as `mdp-<tenant>-reporting` |

## Open Points

- **Reporting groups.** The manifest has only Customer 360. A second tenant
  and its consumer groups (`mdp-<tenant>-reporting`,
  `mdp-<tenant>-reporting-<region>`) are added with that tenant.
- **Consumer system plumbing.** The token-exchange service, consumer issuer
  and registry (roles.md section 6b) have no module yet.
