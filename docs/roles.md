# Role Catalog: SOC 2 Platform and Tenant Roles

**Status:** Draft
**Date:** 2026-12-26
**Owner:** Kevin Brockhoff
**Related:** [intent.md](../intent.md) sections 6a, 6b and 6e;
[identity/prerequisites.yaml](../identity/prerequisites.yaml)

This catalog defines every role the repository creates, for the platform and
for each tenant, and the separation-of-duties rules between them. It is
designed to be a realistic model of a SOC 2 compliant data platform. The
environment is ephemeral and uses synthetic data, so it models the controls
and generates their evidence; it does not claim a Type II operating period.

## 1. Criteria That Drive the Design

AICPA 2017 Trust Services Criteria (revised points of focus, 2022).
Descriptions are paraphrased; check the AICPA text before quoting.

| Criterion | What it requires of roles |
|-----------|---------------------------|
| CC1.3 | Defined structures, authorities and responsibilities: this catalog, with an owner per role |
| CC5.1 | Control activities that address segregation of duties |
| CC5.3 | Controls deployed through policies and procedures: this catalog plus policy as code |
| CC6.1 | Logical access restricted to authorized users; least privilege |
| CC6.2 | Users registered and authorized before credentials are issued; removed when no longer authorized |
| CC6.3 | Access granted, changed and removed by role, with least privilege, segregation of duties and periodic review |
| CC6.6 | Protection against threats from outside the boundary: OIDC trust conditions |
| CC6.7 | Data movement restricted to authorized users and processes: CDC, Redshift and export rights |
| CC7.2 | Monitoring, with logs operators cannot tamper with |
| CC8.1 | Changes authorized, tested, approved and deployed: author, approver and deployer kept apart |
| C1.1, C1.2 | Confidential data identified (classification tags) and disposed of |
| P4.1, P4.3, P5 | Use limited to the consented purpose, disposal, and data-subject requests (Customer 360 PII) |

## 2. Design Decisions

| Decision | Choice |
|----------|--------|
| Identity source | Users and groups are managed in **Microsoft Entra ID**, provisioned by SCIM into IAM Identity Center, which is administered from the **organization root account**, not the data platform account. |
| Identity provisioning | **Prerequisite manifest.** This repository declares the required groups, synthetic users and permission sets in [identity/prerequisites.yaml](../identity/prerequisites.yaml). An identity administrator creates them outside the repository. Bootstrap only looks up the resulting `AWSReservedSSO_*` roles in the data platform account and fails if one is missing. The organization-root and Entra administrators stay outside the platform pipeline. |
| Staffing of conflicting roles | **Synthetic personas.** Every human role is an Entra group with one synthetic user per persona, emails plus-addressed on one mailbox. The operator signs in as each persona; no real person holds two conflicting roles. |
| Change approval with one maintainer | **GitHub environment gate plus a compensating control.** The apply and destroy workflows run in protected environments with a required reviewer; branch protection allows no admin bypass. Self-approval is recorded in the risk register (section 8). |
| Who sets LF-tags on tenant tables | **The tenant deployer only**, from the ODCS specs and Cedar policies, through a reviewed PR. Stewards approve the PR but hold no tagging rights. |
| Audit logging | **In bootstrap.** A management-events CloudTrail trail with log file integrity validation, and its log bucket, live in the bootstrap stack and survive every destroy. |
| Session tags (ABAC) | `Tenant`, `Region` and `Persona` session tags sent from Entra ID as SAML claims, used in permission set policies as defense in depth around Lake Formation. See [identity/session-tags.md](../identity/session-tags.md). |
| Identity Center to Lake Formation bridge | Each human role gets its own permission set, per tenant for tenant roles (`mdp-<tenant>-<role>`). The lakehouse module receives the resulting `AWSReservedSSO_*` role ARNs as its tenant principals, so no extra IAM roles are needed. Trusted identity propagation records the individual user in CloudTrail where the service supports it (Unified Studio, Athena through Unified Studio, Redshift). |

## 3. Separation-of-Duties Rules

These are the rules auditors test (CC5.1, CC6.3, CC8.1). Each one is checked in
CI against this catalog and by `authorization-aidlc-tools` against the
deployed grants.

| ID | Rule |
|----|------|
| SOD-1 | No human persona can assume a deployer role. Deployer roles trust only GitHub OIDC for a protected environment. |
| SOD-2 | The author of a change cannot be its only approver without a recorded compensating control (risk R-1). |
| SOD-3 | Roles that administer access (SecurityAdmin, deployers, Lake Formation admins) are never granted data reads. |
| SOD-4 | Readers are never writers or stewards of the same tenant. |
| SOD-5 | No human role can set or change LF-tags. Only tenant deployers apply tags, from specs. |
| SOD-6 | Only LogAdmin and BreakGlass can change the trail, the log bucket or its policy. Everyone else is explicitly denied. |
| SOD-7 | Auditor is read-only everywhere and holds no data reads. |
| SOD-8 | Stewards approve access to their tenant's data but are not routine PII consumers. |
| SOD-9 | Access to PII columns is a separate role, approved by the steward and reviewed more often than ordinary analyst access. |
| SOD-10 | Machine roles are scoped to one tenant and one zone direction (CDC writes raw only; dbt never grants). |
| SOD-11 | BreakGlass is sealed, outside Identity Center, and every use raises an alert and needs a review. |

## 4. Platform Machine Roles (IAM)

| Role | Created by | Trusted by | May | May not | Criteria |
|------|-----------|------------|-----|---------|----------|
| `bootstrap` | bootstrap | GitHub OIDC, `environment:bootstrap` | Manage the bootstrap stack | Touch platform or tenant stacks | CC8.1 |
| `platform-deployer` | bootstrap | GitHub OIDC, `environment:platform` | Apply and destroy the platform stack; the only Lake Formation admin; KMS key administrator | Change bootstrap or audit resources, or its own trust policy (permissions boundary); read data | CC6.1, CC8.1 |
| `tenant-deployer-<tenant>` | bootstrap | GitHub OIDC, `environment:<tenant>` | Apply and destroy one tenant stack (lakehouse deployer `scope = "tenant"`); apply that tenant's LF-tags and grants from specs | Change platform resources or other tenants; read data | CC6.3, CC8.1 |
| CDC roles (pgaurora `cdc-dms`) | apply | DMS, Data Firehose | `secrets_access` (DMS reads the `cdc_replicator` secret), `kinesis_target` (DMS writes the stream), `<prefix>-cdc-dms-firehose` (writes the raw table; granted `ALL` on that table only by the module), plus the account-level `dms-vpc-role` and `dms-cloudwatch-logs-role` | Read or write curated or consumption; any other raw table | CC6.7 |
| `dbt-<tenant>` | apply | Runner of the tenant's dbt jobs | Read raw and curated; create and write curated and consumption, for its own tenant | Grant Lake Formation permissions; touch other tenants | CC6.3 |
| `redshift-lakehouse-reader` | apply | Redshift Serverless | Read consumption-zone tables | Write to S3; read raw or curated | CC6.7 |
| Module roles | apply | AWS services | Unified Studio integration roles, Redshift workload and operations roles, VPC flow logs, as each module defines them | — | CC6.1 |

Destroy uses the same deployer roles as apply, gated by the same protected
environments.

## 5. Platform Human Roles (Identity Center)

Each is an Entra group (`mdp-<Role>`), synced to Identity Center, with a
permission set of the same name assigned to the data platform account and
one synthetic user. All are declared in
[identity/prerequisites.yaml](../identity/prerequisites.yaml).

| Role | May | May not | Synthetic user |
|------|-----|---------|----------------|
| `PlatformAdmin` | Read-only console access to infrastructure; changes only through PRs | Write infrastructure in the console; grant data access; read data | `platform.admin` |
| `SecurityAdmin` | Manage Identity Center assignments and the Lake Formation and IAM configuration review; map to Redshift `sys:secadmin` | Read data; set LF-tags; change logs | `security.admin` |
| `LogAdmin` | Manage the trail, the log bucket and its policy | Change infrastructure; read data | `log.admin` |
| `Auditor` | Read-only across configuration, IAM, Lake Formation permissions (Lake Formation read-only admin) and CloudTrail | Write anything; read data | `auditor` |
| `DomainOwner` | Manage the Unified Studio domain, domain units and project profiles | Join tenant projects; read data | `domain.owner` |
| `BreakGlass` | Emergency administrative access | Be used without an alert and a follow-up review | IAM role, not Identity Center; credentials sealed |

## 6. Per-Tenant Human Roles (Identity Center)

Declared for every tenant as Entra group and permission set
`mdp-<tenant>-<role>`, for example `mdp-c360-steward`. Analysts are split
by region: `mdp-<tenant>-analyst-<region>`, for example `mdp-c360-analyst-eu`.

| Role | Lakehouse principal | Unified Studio | Redshift | May | May not | Synthetic user |
|------|--------------------|----------------|----------|-----|---------|----------------|
| `<tenant>-data-owner` | none | project owner | none | Accountable for the data products; approves ODPS/ODCS changes | Read PII as routine | `<tenant>.owner` |
| `<tenant>-steward` | metadata reader | project owner | none | Approve subscriptions and access PRs; review classification in specs | Set LF-tags; read PII as routine | `<tenant>.steward` |
| `<tenant>-data-engineer` | metadata reader | project contributor | none | Develop dbt models and specs through PRs | Deploy; grant access; read PII | `<tenant>.engineer` |
| `<tenant>-analyst-<region>` | reader, consumption zone, non-PII sensitivity, row filter for its region and consent | project contributor | role from Identity Center group mapping | Query consumption data products for its region in Athena and Redshift | See PII columns, other regions or non-consented rows; write | `<tenant>.analyst.<region>` |
| `<tenant>-pii-analyst` | reader, consumption zone, including PII sensitivity, consent row filter | project contributor | role from Identity Center group mapping | Query consumption including PII columns, for the consented purpose | Write; grant | `<tenant>.pii.analyst` |
| `<tenant>-privacy-ops` | reader and narrow writer on consent and subject-request tables | none | none | Handle data-subject access and deletion requests; every action logged | Broad reads or writes outside those tables | `<tenant>.privacy` |

**Regional analysts are separate roles.** Each region in a tenant's
`regions` list (Customer 360: `us`, `eu`) gets its own group and permission
set, and so its own `AWSReservedSSO_*` role. The lakehouse module grants to
role ARNs only, so this is what lets a Lake Formation row filter restrict
each analyst to their region, and gives `authorization-aidlc-tools` distinct
principals for its row-filter tests. Adding a region adds one group and one
permission set.

## 7. Mapping to AWS Services

- **Entra ID and Identity Center:** Entra groups and synthetic users,
  synced by SCIM; permission sets and account assignments in the
  organization root account. Groups are the unit of assignment and review.
  None of these are created by this repository.
- **AWS session tags:** Entra ID sends `Tenant`, `Region` and `Persona` as
  SAML `AccessControl:` claims. Permission set policies compare
  `aws:PrincipalTag/Tenant` and `Region` with the same resource tags on
  IAM-level tenant resources (Athena workgroups, results locations,
  secrets), and deny sessions without a `Tenant` tag. This is defense in
  depth; Lake Formation grants remain the data control. Setup:
  [identity/session-tags.md](../identity/session-tags.md).
- **IAM:** machine roles; GitHub OIDC trust conditions scoped by repository
  and environment; permissions boundaries on every role that can create
  roles.
- **Lake Formation:** `platform-deployer` is the single data lake admin;
  `Auditor` is the read-only admin; all tenant grants are LF-tag expressions
  (`tenant`, `zone`, `sensitivity`, `regulation`) written in Cedar and
  deployed by the tenant deployer.
- **Redshift Serverless:** Identity Center groups mapped to database roles;
  `SecurityAdmin` mapped to `sys:secadmin`; `sys:superuser` used only by the
  module's own setup.
- **SageMaker Unified Studio:** `DomainOwner` for the domain; tenant roles as
  project owners and contributors; subscription approval by stewards.
- **CloudTrail and logging (bootstrap):** one management-events trail with
  log file integrity validation; an S3 log bucket with SSE-S3 encryption, a
  bucket policy denying changes to everyone except `LogAdmin` and
  `BreakGlass`, and Object Lock in governance mode so it can still be removed
  by hand.
- **Alerts:** EventBridge rules on IAM and Identity Center changes, Lake
  Formation `PutDataLakeSettings` and `GrantPermissions`, CloudTrail
  `StopLogging`, and any BreakGlass sign-in.

## 8. Risk Register (Single-Account and Single-Maintainer Compensations)

| ID | Risk | Compensating control |
|----|------|----------------------|
| R-1 | One maintainer approves their own changes (CC8.1) | Protected environments with a required reviewer; no admin bypass; all changes through PRs and workflow runs; workflow run history joined to CloudTrail `AssumeRoleWithWebIdentity` events as evidence |
| R-2 | No organization SCPs, so an IAM admin could override controls | Permissions boundaries; explicit denies on audit resources; no standing human admin; alerts on IAM and Lake Formation admin changes |
| R-3 | Logs live in the same account as operators | Integrity validation; deny rules; Object Lock (governance mode); alerts on `StopLogging` and bucket policy changes |
| R-4 | The workstation administrator used for the first bootstrap and its removal is unrestricted | Used only for those two steps; every use visible in CloudTrail |
| R-5 | Ephemeral environment cannot show controls operating over time | The repository models the controls and generates evidence on each apply; no Type II claim |
| R-6 | Identity objects are created outside the repository and can drift from the manifest | Bootstrap fails on a missing permission set role; the access-review export compares Identity Center with the manifest |

## 9. Evidence Generated as Code (CC6.2, CC6.3)

- This catalog in machine-readable form (`docs/roles.yaml`, later), checked
  in CI for SOD rule violations in assignments.
- Export of Identity Center group memberships, account assignments and
  permission-set policies (read from the organization root account by the
  identity administrator), compared with
  [identity/prerequisites.yaml](../identity/prerequisites.yaml).
- Export of Lake Formation permissions, LF-tags and data cells filters per
  tenant, compared with Terraform state, and verified by
  `authorization-aidlc-tools`.
- Export of Redshift role grants (`SVV_ROLE_GRANTS`, `SVV_USER_GRANTS`).
- Unified Studio project memberships and subscription approvals.
- IAM Access Analyzer unused and external access findings; IAM credential
  report showing no IAM users except BreakGlass.
- GitHub branch protection, ruleset and environment protection settings, and
  the PR merge log.

## 10. Gaps in the Composed Modules

| Module | Gap |
|--------|-----|
| `terraform-aws-pgaurora` | Resolved in v0.2.0 (`cdc_config`). Its Firehose `ALL` grant on the raw table is made by the module, outside Cedar, and must be declared to `authorization-aidlc-tools` |
| `terraform-aws-lakehouse` | Tenant principals accept IAM ARNs only (handled by the permission set bridge); stewards are granted LF-tag rights by default, which SOD-5 forbids, so the module needs an option to turn them off |
| `terraform-aws-sagemaker-unified-studio` | No viewer designation; read-only stakeholders use contributor |
| `terraform-aws-cicdrole` | Creates one role per call; the repository calls it once per deployer role |

## 11. Open Questions

None at present.
