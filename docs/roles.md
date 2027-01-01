# Role Catalog: SOC 2 Platform, Tenant and Agent Roles

**Status:** Draft
**Date:** 2026-12-26 (revised 2027-01-01: AI agent roles, section 6a)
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
| CC6.6 | Protection against threats from outside the boundary: OIDC trust conditions; agent gateway authorizers for callers outside the account |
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
| Agent access | **Only through an AgentCore Gateway**, one gateway per agent class per tenant, each with its own authorizer, Cedar policy engine in `ENFORCE` mode and reader roles (section 6a). Agent runtimes hold no data rights. |
| Per-customer data for agents | **A serving table keyed by customer**, with `dynamodb:LeadingKeys` bound to a `CustomerId` session tag, because Lake Formation row filters cannot be parameterized per caller. |
| Sovereign regions | **Served only by the sovereign agent class**, with every component and the data in the sovereign AWS Region. Tenant agents never see sovereign rows. |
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
| SOD-12 | Agent runtimes hold no data rights. Agents reach data only through their gateway, using reader roles that only that gateway's interceptor can assume. |
| SOD-13 | Each agent class has its own gateway, authorizer audience, interceptor and reader roles. A token for one class is rejected by every other gateway, and no interceptor can assume another class's reader role. |
| SOD-14 | Agent reader roles never write or grant. Tenant and sovereign agents never see PII; the customer agent sees PII only in the authenticated customer's own records. |
| SOD-15 | Sovereign regions are served only by sovereign-class components, which deny every AWS Region but the sovereign one and use in-Region models only. |
| SOD-16 | A customer agent's customer identity comes only from the validated token, set by the interceptor as a session tag and enforced by IAM; tool input cannot change it. |
| SOD-17 | Agent registrations, tool catalogs, Cedar policies and gateway settings change only through reviewed PRs applied by the tenant deployer; policy engines run in `ENFORCE` mode only. No human role can change them in the console. |
| SOD-18 | Agent operators see metrics, not payloads: prompts, tool inputs and tool results are not logged, or are redacted before any operator-readable log. |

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

## 6a. AI Agent Roles (Later Phase)

Agents are a later phase ([intent.md](../intent.md) section 9). This
section fixes their roles now so that the Cedar policies, the Lake Formation
grants and the SOD checks are designed with them. Nothing here is created in
the first release, and bootstrap does not check for these identities yet.

Agents retrieve data only through an **Amazon Bedrock AgentCore Gateway**,
which exposes tenant data products to agents as MCP tools. No agent holds
data rights of its own (SOD-12).

### 6a.1 Agent Classes

| Class | Acts for | Sees | Authenticated by | Where it runs |
|-------|----------|------|------------------|---------------|
| **Tenant agent** | The tenant organization (for example an insights agent for the Customer 360 team), not any one user | Consumption data products of its tenant, non-PII, consented rows, **one non-sovereign region** | Tenant workforce IdP (Entra ID app registration, client credentials) | us-east-1 |
| **Sovereign tenant agent** | The tenant organization, for a sovereign region | As tenant agent, for **the sovereign region only** | As tenant agent, with its own app registration | Entirely inside the sovereign region's AWS Region: gateway, interceptor, targets, data, model inference and logs |
| **Customer agent** | **One end customer** of the tenant (for example a self-service assistant) | That customer's own records only, including their own PII | Tenant customer IdP (an Amazon Cognito user pool per tenant), the customer's own access token | us-east-1, or the sovereign AWS Region when the customer's home region is sovereign |

An agent acting for one named **workforce** user (an analyst asking through
an agent) is none of these classes. It would use trusted identity
propagation, so Lake Formation evaluates the user's own grants; it is left
for later.

Customer 360's sovereign region is assumed to be `eu` (open question Q-1).
Any region in a tenant's `sovereign_regions` list is served only by the
sovereign class; tenant agents never see its rows.

### 6a.2 Request Path and Where Each Control Sits

```
agent runtime ──MCP + JWT──▶ AgentCore Gateway (one per class)
                              1. inbound JWT authorizer: issuer, audience
                              2. AgentCore Policy (Cedar, ENFORCE): agent × tool
                              3. REQUEST interceptor: assume reader role with
                                 session tags taken from the validated token
                              4. target (Lambda tool) with those credentials
                                 ──▶ Lake Formation / Athena, or serving table
                              5. RESPONSE interceptor: drop rows outside the
                                 principal's scope, then return
```

1. **Inbound authorizer** (`CUSTOM_JWT`): each gateway trusts exactly one
   issuer and one audience, so a token minted for one class is rejected by
   the others (SOD-13).
2. **AgentCore Policy** (Cedar, compiled by `authorization-aidlc-tools`
   from the tenant's Cedar policies): default deny; each registered agent is
   permitted only the tools of its data products. Policies guard every JWT
   claim with `hasTag`, because a `forbid` that reads a missing tag is
   skipped.
3. **REQUEST interceptor**: calls `sts:AssumeRole` with `sts:TagSession`
   on the class's reader role, setting `Tenant`, `Region`, `AgentClass`,
   `AgentId` and, for customers, `CustomerId` from the **validated token**.
   For customer agents it also overwrites any customer identifier in the
   tool input with the token's value, so the model cannot choose whose data
   to read (SOD-16).
4. **Target and data**: Lake Formation grants to the reader role decide
   tables, columns and rows, as for human analysts. Customer data uses a
   serving table keyed by customer, where IAM enforces the key (6a.3).
5. **RESPONSE interceptor**: a second check that every returned row belongs
   to the principal's tenant, region and, for customers, customer. It
   never widens a result.

### 6a.3 Machine Roles (IAM), per Tenant

Created by the tenant stack (the tenant deployer), like the other tenant
machine roles. `<class>` is `tenant`, `sovereign` or `customer`; `<region>`
is a region in the tenant's `regions` list that is not sovereign; `<sov>` is
one of its `sovereign_regions`.

| Role | Trusted by | May | May not | Criteria |
|------|-----------|-----|---------|----------|
| `agent-runtime-<tenant>-<agent>` | AgentCore Runtime | Invoke the Bedrock models its registration allows; write its own logs and traces | Hold any Lake Formation grant, S3 data access or Athena access; reach any target except through its gateway | CC6.1 |
| `agent-gateway-<tenant>-<class>` | AgentCore Gateway | Invoke its own interceptor and target Lambdas | Assume reader roles; read data | CC6.1 |
| `agent-interceptor-<tenant>-<class>` | Lambda | `sts:AssumeRole` and `sts:TagSession` on its own class's reader roles only | Assume any other role; read data | CC6.3 |
| `agent-reader-<tenant>-<region>` | The tenant-class interceptor role, only with `Tenant`, `Region`, `AgentClass = tenant` and `AgentId` session tags | Read consumption-zone data products, non-PII sensitivity, row filter for its region and consent (as `<tenant>-analyst-<region>`) | Write; grant; see PII columns, other regions, sovereign regions or non-consented rows | CC6.3, CC6.7, C1.1 |
| `agent-sovereign-reader-<tenant>-<sov>` | The sovereign-class interceptor role, in the sovereign AWS Region only | As the tenant reader, for the sovereign region's data held in that AWS Region | Any action outside the sovereign AWS Region (`aws:RequestedRegion` deny); write; grant; see PII | CC6.3, CC6.7, C1.1 |
| `agent-customer-reader-<tenant>` | The customer-class interceptor role, only with a `CustomerId` session tag | Read items of the customer serving table whose partition key equals `${aws:PrincipalTag/CustomerId}` | Act without a `CustomerId` tag (explicit deny); read any lakehouse table; write; grant | CC6.1, CC6.7, P5 |

The sovereign class's runtime, gateway and interceptor roles also deny
every AWS Region except the sovereign one, and may invoke only in-Region
foundation models: no cross-Region or global inference profiles.

**Why a serving table for customers.** Lake Formation row filters are static
per principal, so they cannot express "rows where `customer_id` is the
caller" for thousands of customers. The tenant publishes a
`customer-self-service` output port (from its ODPS/ODCS specs) into a
DynamoDB table keyed by `customer_id`, and the reader role's policy applies
the `dynamodb:LeadingKeys` condition to the `CustomerId` session tag. The
record-level control is then IAM, independent of the agent, the target's
query and the model.

### 6a.4 Human Roles, per Tenant

| Role | Lakehouse principal | May | May not | Synthetic user |
|------|--------------------|-----|---------|----------------|
| `<tenant>-agent-operator` | none | Read gateway, runtime and interceptor metrics, health and error counts; disable an agent registration in an incident | Read prompts, tool inputs or tool results (payload logging is off or redacted); change Cedar policies, tool catalogs or registrations; read data | `<tenant>.agent.operator` |

Existing roles take on the agent duties:

- **Data owner** approves which data products are exposed as tools, and to
  which agent classes.
- **Steward** approves each agent registration and its Cedar policy PR, as
  for human access (SOD-8).
- **Tenant deployer** is the only identity that creates gateways, targets,
  interceptors, policy engines and agent roles, from specs (SOD-17).
- **Privacy ops** handles a customer's complaint about the customer agent
  as a subject request.

### 6a.5 Agent Registrations and Customer Identities

- **Agent registry.** Each tenant declares its agents in its specs folder
  (`tenants/<name>/agents.yaml`, later): agent id, class, region, IdP
  client id, allowed tools and allowed models. Cedar policies, gateway
  authorizer settings and reader-role trust conditions are generated from
  it, so an agent that is not in the registry cannot call a tool.
- **Tenant and sovereign agents** are Entra ID app registrations
  (`mdp-<tenant>-agent-<agent>`), created by the identity administrator and
  declared in [identity/prerequisites.yaml](../identity/prerequisites.yaml).
  Each gateway has its own app ID URI as audience. Entra v2 tokens name the
  calling app in `azp`, not `client_id`, so the gateway authorizer checks
  the audience and Cedar matches `azp` against the registry.
- **Customers** are not workforce identities and never enter Entra ID or
  Identity Center. The tenant stack creates a Cognito user pool with
  synthetic customers generated from the same seed as the golden customer
  records. A pre token generation trigger adds `customer_id` to the access
  token. The customer agent is an app client of that pool; its gateway
  accepts only that pool's tokens, and Cedar requires both the customer
  agent's `client_id` and a `customer_id` claim.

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
- **Amazon Bedrock AgentCore (later phase):** one Gateway per agent class
  per tenant, with a `CUSTOM_JWT` authorizer (Entra ID for tenant and
  sovereign agents, the tenant's Cognito user pool for customer agents), a
  policy engine holding the Cedar policies compiled by
  `authorization-aidlc-tools`, and one REQUEST and one RESPONSE interceptor.
  Runtimes run with roles that have no data rights. The sovereign class is
  deployed in the sovereign AWS Region. See section 6a.
- **Alerts:** EventBridge rules on IAM and Identity Center changes, Lake
  Formation `PutDataLakeSettings` and `GrantPermissions`, CloudTrail
  `StopLogging`, any BreakGlass sign-in, and (later phase) any change to an
  AgentCore gateway, target, interceptor or policy engine made by anyone
  but a tenant deployer.

## 8. Risk Register (Single-Account and Single-Maintainer Compensations)

| ID | Risk | Compensating control |
|----|------|----------------------|
| R-1 | One maintainer approves their own changes (CC8.1) | Protected environments with a required reviewer; no admin bypass; all changes through PRs and workflow runs; workflow run history joined to CloudTrail `AssumeRoleWithWebIdentity` events as evidence |
| R-2 | No organization SCPs, so an IAM admin could override controls | Permissions boundaries; explicit denies on audit resources; no standing human admin; alerts on IAM and Lake Formation admin changes |
| R-3 | Logs live in the same account as operators | Integrity validation; deny rules; Object Lock (governance mode); alerts on `StopLogging` and bucket policy changes |
| R-4 | The workstation administrator used for the first bootstrap and its removal is unrestricted | Used only for those two steps; every use visible in CloudTrail |
| R-5 | Ephemeral environment cannot show controls operating over time | The repository models the controls and generates evidence on each apply; no Type II claim |
| R-6 | Identity objects are created outside the repository and can drift from the manifest | Bootstrap fails on a missing permission set role; the access-review export compares Identity Center with the manifest |
| R-7 | A prompt injection makes an agent request data outside its scope | The model never holds credentials; Cedar limits tools per agent; the interceptor sets scope from the token; Lake Formation grants and `LeadingKeys` enforce it; the RESPONSE interceptor checks results again |
| R-8 | Tool results leak into traces or logs that operators can read | Payload logging off or redacted (SOD-18); operator role has no access to trace payloads |
| R-9 | The one account is in us-east-1 and the bootstrap trail, Identity Center and Entra ID are global or US-based, so sovereignty is only partial | The sovereign class keeps data, inference, tools and application logs in the sovereign AWS Region; management-event metadata and identity remain outside it, and this is stated, not hidden (open questions Q-1 to Q-3) |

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
- (Later phase) Export of AgentCore gateways, authorizer settings, policy
  engines and their Cedar policies, compared with each tenant's agent
  registry; results of `authorization-aidlc-tools` agent-gateway tests,
  including a customer agent failing to read another customer's record and
  a tenant agent failing to read a sovereign region's rows.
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
| (none) | No Brockhoff Cloud module yet for AgentCore Gateway, policy engine, interceptors and agent roles; needed before the agent phase |
| `data-product-aidlc-tools` | No DynamoDB serving output port for the `customer-self-service` data product |
| `authorization-aidlc-tools` | Agent-gateway target must emit AgentCore Policy Cedar (`AgentCore::OAuthUser` principals, `hasTag` guards) and the reader-role session-tag trust conditions |

## 11. Open Questions

| ID | Question |
|----|----------|
| Q-1 | Which of a tenant's regions are sovereign, and which AWS Region serves each? Assumed: Customer 360 `eu`, served from eu-central-1. |
| Q-2 | The platform is one account in us-east-1 ([intent.md](../intent.md) section 10). The sovereign class needs the sovereign region's data stored in its AWS Region, not row-filtered in us-east-1. Add a sovereign regional stack, or model the sovereign class without true residency? |
| Q-3 | Is an EU geographic cross-Region inference profile acceptable for sovereign agents, or only single-Region model IDs (which limits model choice)? |
| Q-4 | Does the customer agent need write actions (consent changes, subject requests)? This catalog assumes read-only. |
