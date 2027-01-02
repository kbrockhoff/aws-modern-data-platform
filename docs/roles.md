# Role Catalog: SOC 2 Platform, Tenant and Agent Roles

**Status:** Draft
**Date:** 2026-12-26 (revised 2027-01-02: customer, employee and platform agent roles, section 6a)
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
| Staffing of conflicting roles | **Synthetic personas.** Every human role is an Entra group with one synthetic user per persona, emails plus-addressed on one mailbox. The operator signs in as each persona, so the personas demonstrate the role boundaries and generate per-persona evidence, but they do not separate duties between real people (risk R-13). |
| Change approval with one maintainer | **GitHub environment gate plus a compensating control.** The apply and destroy workflows run in protected environments with a required reviewer; branch protection allows no admin bypass. Self-approval is recorded in the risk register (section 8). |
| Lake Formation admins | **The platform deployer and each tenant deployer**, as `terraform-aws-lakehouse` requires: creating a tenant's LF-tag and grants needs data-lake admin authority, and `modules/tenant` (pinned v0.6.0) keeps `verify_deployer_admin = true`. Deployers can never read data: an IAM deny on `lakeformation:GetDataAccess`, Athena query actions and S3 Tables data reads, no human can assume them (SOD-1), and `authztools` drift flags any grant outside the plan. |
| Who sets LF-tags on tenant tables | **The tenant deployer only**, from the ODCS specs and Cedar policies, through a reviewed PR. Stewards approve the PR but hold no tagging rights. |
| Audit logging | **In bootstrap.** A management-events CloudTrail trail with log file integrity validation, and its log bucket, live in the bootstrap stack and survive every destroy. |
| Tenant binding for people working directly | **By permission set.** A person who queries directly (Athena, Unified Studio, Redshift) uses a tenant permission set whose policies name its own tenant, persona and region, around Lake Formation as defense in depth. Identity Center session tags are single-valued and per user, so they are not used for tenant scoping. See [identity/session-tags.md](../identity/session-tags.md). |
| Consumer systems | **Run under their own role across all tenants, restricted by the initiating user** (section 6b). A consumer system (a reporting portal, an application, an agent) has one carrier role with no data rights. Each request carries the user to AWS with a context token and enhanced trusted identity propagation, and Lake Formation applies each tenant's grants to the user's groups and attributes. There is no consumer role per tenant. |
| Development environments | **In practice, a complete separate deployment**, in the same or a different account. **In this reference environment**, each tenant's dev work uses separate namespaces on the single platform (`<tenant>_dev` in each zone, LF-tag `env = dev`), with synthetic data only. |
| Agent classes | **Customer, employee and platform agents**, each acting on behalf of one human: the customer, the employee, or the platform's accountable owner (section 6a). |
| Agent access | **Only through an AgentCore Gateway**, one gateway per agent class per tenant, each with its own authorizer, Cedar policy engine in `ENFORCE` mode, interceptor and signing key. Agent runtimes and the applications behind the gateway run under their own roles and hold no data rights. |
| Identity propagation | **Token exchange to a signed context token, then `AssumeRoleWithWebIdentity`.** The data session carries the human as STS source identity, as session tags and as an enhanced trusted identity propagation identity, so Lake Formation authorizes the human and CloudTrail records them at every hop. The user's own token is never passed through. |
| Per-customer data for agents | **A Lake Formation row filter on the caller's `customer_id` attribute** (enhanced trusted identity propagation), so one shared role serves every customer. Fallback if attribute filters do not fit: a serving table keyed by customer with `dynamodb:LeadingKeys` (open question Q-6). |
| Sovereign regions | **Served only by components deployed in the sovereign AWS Region**, for every agent class, with in-Region models only. |
| Identity Center to Lake Formation bridge | Each human role gets its own permission set, per tenant for tenant roles (`mdp-<tenant>-<role>`). The lakehouse module receives the resulting `AWSReservedSSO_*` role ARNs as its tenant principals, so no extra IAM roles are needed. Trusted identity propagation records the individual user in CloudTrail where the service supports it (Unified Studio, Athena through Unified Studio, Redshift). |

## 3. Separation-of-Duties Rules

These are the rules auditors test (CC5.1, CC6.3, CC8.1). Each one is checked in
the ci workflow against this catalog and by `authorization-aidlc-tools` against the
deployed grants.

| ID | Rule |
|----|------|
| SOD-1 | No human persona can assume a deployer role. Deployer roles trust only GitHub OIDC for a protected environment. |
| SOD-2 | The author of a change cannot be its only approver without a recorded compensating control (risk R-1). |
| SOD-3 | Roles that administer access (SecurityAdmin, deployers, Lake Formation admins) are never granted data reads. Deployers are Lake Formation admins, so an IAM deny on `lakeformation:GetDataAccess`, Athena query actions and S3 Tables data reads enforces this even if they grant themselves a permission. |
| SOD-4 | Readers are never writers or stewards of the same tenant's prod data. The one exception is the tenant data engineer, who reads and writes the tenant's dev namespaces (`env = dev`), which hold synthetic data only. The CI policy check treats `env = dev` resources as outside this rule and fails any dev grant that reaches prod. |
| SOD-5 | No human role can set or change LF-tags. Only tenant deployers apply tags, from specs. |
| SOD-6 | Only LogAdmin and BreakGlass can change the trail, the log bucket or its policy. Everyone else is explicitly denied. |
| SOD-7 | Auditor is read-only everywhere and holds no data reads. PlatformOps reads platform telemetry and holds no data reads; it cannot change the trail, the log bucket or infrastructure. |
| SOD-8 | Stewards approve access to their tenant's data but are not routine PII consumers. |
| SOD-9 | Access to PII columns is a separate role, approved by the steward and reviewed more often than ordinary analyst access. |
| SOD-10 | Machine roles are scoped to one tenant and one zone direction (CDC writes raw only; dbt never grants). |
| SOD-11 | BreakGlass is sealed, outside Identity Center, and every use raises an alert and needs a review. |
| SOD-12 | Agent runtimes, gateways, interceptors and the applications behind the gateway hold no data rights. Data is reached only through a data session created from a context token for one human. |
| SOD-13 | Each agent class has its own gateway, authorizer issuer and audience, interceptor, context-token signing key and data-access roles. A token for one class is rejected by every other gateway, and no interceptor can sign for another class. |
| SOD-14 | An agent's effective scope is the intersection of its human's scope and its registration. Customer agents: that customer's own records. Employee agents: the employee's own group grants, proven identical to their permission sets' grants. Platform agents: that platform's data and write-back tables only. Data-access roles never grant and hold no Lake Formation grants of their own. |
| SOD-15 | No action without a responsible human. Every data session has an STS source identity naming the customer, the employee or the platform's accountable owner; data-access roles deny sessions without one. |
| SOD-16 | The human's identity and scope attributes come only from validated tokens and the registry, signed into the context token by the interceptor. Tool input, model output and application code cannot set or change them. |
| SOD-17 | Agent and platform registrations, tool catalogs, Cedar policies, signing keys and gateway settings change only through reviewed PRs applied by the tenant deployer; policy engines run in `ENFORCE` mode only. No human role can change them in the console. |
| SOD-18 | Agent operators see metrics, not payloads: prompts, tool inputs and tool results are not logged, or are redacted before any operator-readable log. |
| SOD-19 | A sovereign region is served only by components deployed in its AWS Region, which deny every other AWS Region and use in-Region models only. |
| SOD-20 | No token passthrough. The user's token ends at the gateway; every application receives a context token with its own audience. |
| SOD-21 | A consumer system's role holds no data rights and no Lake Formation grants. It reaches data only in a session created from a context token naming the initiating user, and sees only what that user's groups and attributes are granted, tenant by tenant. |

## 4. Platform Machine Roles (IAM)

| Role | Created by | Trusted by | May | May not | Criteria |
|------|-----------|------------|-----|---------|----------|
| `bootstrap` | bootstrap | GitHub OIDC, `environment:bootstrap` | Manage the bootstrap stack | Touch platform or tenant stacks | CC8.1 |
| `platform-deployer` | bootstrap | GitHub OIDC, `environment:platform` | Apply and destroy the platform stack; Lake Formation admin, and lists the tenant deployers as admins in the authoritative data-lake settings; KMS key administrator | Change bootstrap or audit resources, or its own trust policy (permissions boundary); read data | CC6.1, CC8.1 |
| `tenant-deployer-<tenant>` | bootstrap | GitHub OIDC, `environment:<tenant>` | Apply and destroy one tenant stack (lakehouse deployer `scope = "tenant"`, `modules/tenant` v0.6.0); Lake Formation admin, as the module requires, to create that tenant's LF-tags and grants from specs | Change platform resources or other tenants; read data (IAM deny on `lakeformation:GetDataAccess`, Athena queries and S3 Tables data reads, SOD-3) | CC6.3, CC8.1 |
| CDC roles (pgaurora `cdc-dms`) | apply | DMS, Data Firehose | `secrets_access` (DMS reads the `cdc_replicator` secret), `kinesis_target` (DMS writes the stream), `<prefix>-cdc-dms-firehose` (writes the raw table; granted `ALL` on that table only by the module), plus the account-level `dms-vpc-role` and `dms-cloudwatch-logs-role` | Read or write curated or consumption; any other raw table | CC6.7 |
| `dbt-<tenant>` | apply | The tenant's dbt CodeBuild project, started by apply and by the tenant's EventBridge Scheduler schedule | Read raw (including `<tenant>_cdc`) and curated; create and write curated and consumption, for its own tenant | Grant Lake Formation permissions; touch other tenants | CC6.3 |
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
| `PlatformAdmin` | The platform dev team: read-only console access to infrastructure; owns platform metadata and platform and tenant deployer telemetry; changes only through PRs | Write infrastructure in the console; grant data access; read data | `platform.admin` |
| `SecurityAdmin` | Review Identity Center assignments, Lake Formation and IAM configuration (read-only); map to Redshift `sys:secadmin` | Change Identity Center assignments (administered from the organization root account by the identity administrator); read data; set LF-tags; change logs | `security.admin` |
| `PlatformOps` | Own platform telemetry: read CloudWatch metrics, logs and alarms, Athena query history and Lake Formation audit for the platform; set telemetry retention; acknowledge alerts and run documented runbooks | Change infrastructure outside PRs; change the trail or log bucket (LogAdmin); read tenant data or deployer telemetry (platform dev team) | `platform.ops` |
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
| `<tenant>-data-engineer` | metadata reader in prod; create, read, update and delete on metadata and data in the tenant's dev namespaces (`env = dev`) | project contributor | none | The tenant dev team: develop dbt models and specs through PRs, and test them in dev | Deploy; grant access; read PII; write anything in prod | `<tenant>.engineer` |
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

Every agent acts **on behalf of one human**. It reaches data only through
an **Amazon Bedrock AgentCore Gateway**, which exposes tenant applications
to agents as MCP tools. The applications behind the gateway run under their
own IAM roles, which hold no data rights (SOD-12). The initiating human's
identity and attributes travel with every request, through every hop to the
data. As a result every action, read or write, is traceable to a
**responsible human** (SOD-15).

### 6a.1 Agent Classes

| Class | Acts for | Responsible human | May access and act on | Authenticated by |
|-------|----------|-------------------|-----------------------|------------------|
| **Customer agent** | One end customer of the tenant (for example a self-service assistant) | That customer | That customer's own records, including their own PII, and actions on them (for example consent changes, subject requests) | Tenant customer IdP (an Amazon Cognito user pool per tenant): the customer's own access token, issued to the agent's app client |
| **Employee agent** | One workforce user (for example an analyst asking through an assistant) | That employee | Exactly the data and actions the employee is entitled to through their Entra groups, and nothing their groups do not grant | Entra ID: a delegated (on-behalf-of) token for the employee, issued to the agent's app registration. App-only tokens are rejected |
| **Platform agent** | One software platform integrated with the tenant (for example a SaaS application that sends data to and receives data from the tenant) | The platform's **accountable owner**, a named workforce user of the tenant recorded in the platform's registration | Data that originates from or belongs to that platform (tagged `platform = <id>`), and actions on that platform's own write-back tables | Tenant platform IdP (a Cognito user pool per tenant for machine clients): client credentials with a client secret (`client_secret_basic`, the method Cognito supports), one app client per platform |

**Effective scope is an intersection.** An agent can do what its human may
do **and** what the agent's registration allows (tools, read or write,
models, region), and never more than either (SOD-14). An employee agent for
`c360.analyst.us` sees what that analyst sees in Athena, or less.

**Except for platform agents.** The accountable owner is the human of
record for a platform agent, not the source of its access: the owner's
`platform-owner` role has no data rights of its own. A platform agent is
bounded instead by the platform's registration and its data contract, as
the `workload:` grants to `platform:<id>` and its write-back tables. Both
are approved by the data owner and steward through a reviewed PR
(SOD-14).

**The platform's own end users.** A platform may pass the identifier of its
own user who triggered a request. It is recorded (`PlatformUser`) so the
platform's logs can be joined to ours, but it is asserted by the platform,
not verified, so it is never used for authorization. Responsibility rests
with the accountable owner (risk R-10). A platform whose owner is no longer
an active workforce user is suspended (CC6.2).

**Region.** Each request carries the human's region (the customer's home
region, the region of the employee's group for that tenant, the platform's registered
region). A region in the tenant's `sovereign_regions` list is served only
by the gateway, applications and models deployed in its AWS Region
(SOD-19). Customer 360's sovereign region is assumed to be `eu` (open
question Q-1).

### 6a.2 Identity Propagation: From the Human to the Data

```
human ─▶ agent runtime ──MCP + user token──▶ AgentCore Gateway (one per class)
                                              1. inbound JWT authorizer
                                              2. AgentCore Policy (Cedar, ENFORCE)
                                              3. REQUEST interceptor: token exchange
                                                 ─▶ context token (aud = app)
          app (own role, no data rights) ◀────┘
            4. AssumeRoleWithWebIdentity(context token) ─▶ data session:
               source identity = human, session tags, TIP user identity
            5. Lake Formation / Athena / DynamoDB authorize the human
            6. calls to other apps forward a new context token (aud = that app)
          CloudTrail, gateway and app logs: human, agent, request id on every record
```

1. **Inbound authorizer** (`CUSTOM_JWT`). Each gateway trusts exactly one
   issuer, so a token for one class is rejected by the others (SOD-13).
   The employee gateway also checks the audience (`allowedAudience`, the
   gateway's app ID URI). Cognito access tokens carry no `aud` (resource
   binding is not available for client credentials), so the customer and
   platform gateways check `allowedClients` instead, set to the app client
   IDs in the registry. The token must name a human: a customer token with a
   `customer_id` claim, an employee token with `oid` and `scp` (delegated),
   or a platform token whose `client_id` is in the registry with an active
   owner.
2. **AgentCore Policy** (Cedar, compiled by `authorization-aidlc-tools`
   from the tenant's Cedar policies and the agent registry). Default deny;
   each agent is permitted only its registered tools, with write tools
   listed separately from read tools. Policies guard every JWT claim with
   `hasTag`, because a `forbid` that reads a missing tag is skipped.
3. **REQUEST interceptor: token exchange, never passthrough.** The user's
   token is not forwarded to applications (SOD-20, as the MCP
   authorization specification requires). The interceptor exchanges it
   (OAuth 2.0 token exchange, RFC 8693, semantics) for a **context token**:
   a JWT signed with its class's AWS KMS asymmetric key, valid for five
   minutes, with the target application as audience. The token is built
   only from the validated inbound token and the registry, never from tool
   input, so the model cannot choose whose data is read (SOD-16). Its
   claims are listed in 6a.3.
4. **Application.** The target application runs under its own role,
   `app-<tenant>-<app>`, which has no data rights. To touch data it calls
   `sts:AssumeRoleWithWebIdentity` on its class's data-access role with the
   context token. STS validates the signature against the context-token
   issuer, which is an IAM OIDC identity provider, and produces a session
   with:
   - **source identity** set from the `https://aws.amazon.com/source_identity`
     claim. It cannot be changed afterwards, persists across role chaining
     and appears in every CloudTrail event of the session;
   - **session tags** from the `https://aws.amazon.com/tags` claim
     (`Tenant`, `Region`, `AgentClass`, `AgentId` and `CustomerId` or
     `PlatformId`), marked transitive;
   - **enhanced trusted identity propagation**: STS attaches the user (or,
     for platforms, workload) identity and the mapped claims to the
     session, so Lake Formation authorizes the human, not the role, and
     CloudTrail records the user next to the role.

   The application cannot invent or change any of these: they are signed
   by the interceptor. It can only relay them.
5. **Data.** Lake Formation evaluates grants to the human: `group:` grants
   for employees (membership resolved from the Identity Center identity
   store, below), attribute-based row filters for customers and `workload:`
   grants for platforms (6a.4). The data-access roles hold **no Lake
   Formation grants** of their own, because Lake Formation adds a carrier
   role's grants to every user of that role.
6. **Onward calls.** Inside AWS, an application passes work on with the
   same data session, whose source identity and transitive tags follow it
   through role chaining. To call another application it exchanges its
   context token at the interceptor for one addressed to that application.
   The exchange changes only the audience and a new `jti` linked to the
   parent; it never changes the human, the agent or the scope.

**Traceability.** Every record in the chain carries the same three keys:
the responsible human (source identity), the agent (`AgentId`) and a
request id (the context token's `jti`, propagated as the trace id). The
application passes the `jti` as the `RoleSessionName` of
`AssumeRoleWithWebIdentity`, so it appears in the assumed-role ARN of every
CloudTrail event of that data session. An onward call that reuses the
session keeps the parent `jti` as its session name; the child context
token's `jti` and `parent_jti` claims, written to the application log,
link the two. Gateway
logs, application logs and CloudTrail data events can be joined on them, so
an auditor can start from any S3 object read, Lake Formation credential
vend or DynamoDB write and reach the human and the agent that caused it
(CC7.2). Payloads stay out of operator-readable logs (SOD-18).

### 6a.3 Context Token Claims

| Claim | Customer agent | Employee agent | Platform agent |
|-------|----------------|----------------|----------------|
| `sub` (the human) | `customer_id` | Entra `oid` | accountable owner's Entra `oid` |
| `act.sub` (the agent, RFC 8693) | agent app client id | agent app registration (`azp`) | platform app client id |
| `https://aws.amazon.com/source_identity` | `cust.<customer_id>` | `emp.<oid>` | `emp.<owner oid>` |
| `https://aws.amazon.com/tags` | `Tenant`, `Region`, `AgentClass=customer`, `AgentId`, `CustomerId` | `Tenant`, `Region`, `AgentClass=employee`, `AgentId` | `Tenant`, `Region`, `AgentClass=platform`, `AgentId`, `PlatformId` |
| Identity for Lake Formation | user, with attribute `customer_id` | Identity Center user (token subject = the user's Identity Center `Username`); groups resolved from the Identity Center identity store | workload `platform:<id>` |
| `platform_user` | — | — | the platform's asserted end user, if sent (recorded only) |
| `aud`, `exp`, `jti` | target app, 5 minutes, request id | same | same |

Source identity values stay within the STS limit of 64 characters and its
character set. The platform agent's source identity is its owner, so
CloudTrail shows a human for every platform action; `AgentClass` and
`PlatformId` tell it apart from the owner's own work.

### 6a.4 Machine Roles (IAM), per Tenant

Created by the tenant stack (the tenant deployer), like the other tenant
machine roles. `<class>` is `customer`, `employee` or `platform`.

| Role | Trusted by | May | May not | Criteria |
|------|-----------|-----|---------|----------|
| `agent-runtime-<tenant>-<agent>` | AgentCore Runtime | Invoke the Bedrock models its registration allows; write its own logs and traces | Hold any Lake Formation grant, S3 data access, Athena or DynamoDB access; reach any application except through its gateway | CC6.1 |
| `agent-gateway-<tenant>-<class>` | AgentCore Gateway | Invoke its own interceptor and its targets | Sign context tokens; assume data-access roles; read data | CC6.1 |
| `agent-interceptor-<tenant>-<class>` | Lambda | `kms:Sign` with its own class's context-token key; read the agent and platform registry | Use any other key; assume any role; read data | CC6.3 |
| `app-<tenant>-<app>` | The application's compute (Lambda, ECS task or AgentCore Runtime) | Run the application; write its own logs; read its own configuration. (`AssumeRoleWithWebIdentity` needs no permission of its own: the context token is the credential.) | Hold any data right; reach data except through a data session created from a context token | CC6.1 |
| `agent-customer-data-<tenant>` | The context-token OIDC provider, with `aud` one of the customer class's registered applications, with `CustomerId`, `AgentClass = customer` and a source identity starting `cust.` | Read consumption data products through Lake Formation, where an attribute row filter limits rows to `customer_id` equal to the caller's; write the caller's own items in the consent and subject-request intake tables (`dynamodb:LeadingKeys` = `${aws:PrincipalTag/CustomerId}`) | Act without `CustomerId` or source identity (explicit deny); read another customer's rows; write any other table; grant | CC6.1, CC6.7, P4.1, P5 |
| `agent-employee-data-<tenant>` | The context-token OIDC provider, with `aud` one of the employee class's registered applications, with `AgentClass = employee` and a source identity starting `emp.` | Be the carrier role: Lake Formation applies the grants made to the employee's `group:` names, which mirror their permission sets' grants exactly; use the tenant's agent Athena workgroup | Hold any Lake Formation grant itself; act without a source identity; grant; reach another tenant's workgroup (`aws:ResourceTag/Tenant`) | CC6.1, CC6.3, CC6.7 |
| `agent-platform-data-<tenant>-<platform>` | The context-token OIDC provider, with `aud` one of the platform class's registered applications, with `PlatformId` equal to `<platform>` | Read data tagged `tenant = <tenant>, platform = <platform>` through `workload:` grants (row filter on `platform_id` in shared tables); write that platform's write-back tables | Read another platform's data or PII not in its data contract; write curated or consumption zones; grant | CC6.1, CC6.7, C1.1 |

One platform data-access role per platform is practical because platforms
are few; customers are many, so the customer role is shared and the row
limit comes from the caller's attribute. Every role that serves a sovereign
region also denies every other AWS Region (`aws:RequestedRegion`) and may
invoke only in-Region foundation models.

**Employee grants mirror human grants.** `authorization-aidlc-tools`
compiles each Cedar grant for a tenant group to two Lake Formation
principals: the group's `AWSReservedSSO_*` role (for the human in Athena and
Unified Studio) and `group:mdp-<tenant>-<role>` (for an agent acting for a
member of that group). Its tests prove the two are identical, so an
employee agent can never be granted what the employee's own role lacks
(SOD-14).

### 6a.5 Human Roles, per Tenant

| Role | Lakehouse principal | May | May not | Synthetic user |
|------|--------------------|-----|---------|----------------|
| `<tenant>-agent-operator` | none | Read gateway, runtime, interceptor and application metrics, health and error counts; disable an agent or platform registration in an incident | Read prompts, tool inputs or tool results; change Cedar policies, tool catalogs or registrations; read data | `<tenant>.agent.operator` |
| `<tenant>-platform-owner` | none | Be named as accountable owner of a platform registration; review that platform's activity report (who, what, when; no payloads); request its suspension | Read the platform's data through the platform's identity; change its registration outside a PR | `<tenant>.platform.owner` |

Existing roles take on the agent duties:

- **Data owner** approves which data products and actions are exposed as
  tools, and to which agent classes, and approves each platform's data
  contract.
- **Steward** approves each agent and platform registration and its Cedar
  policy PR, as for human access (SOD-8).
- **Tenant deployer** is the only identity that creates gateways, targets,
  interceptors, signing keys, policy engines and agent roles, from specs
  (SOD-17).
- **Privacy ops** handles a customer's complaint about the customer agent
  as a subject request, using the traceability keys in 6a.2.
- **Every employee** is responsible for what an employee agent does on
  their behalf, as for their own queries; access reviews of their groups
  cover both.

### 6a.6 Registrations and Identities

- **Agent registry.** Each tenant declares its agents and platforms in its
  specs folder (`tenants/<name>/agents.yaml`, later): agent id, class,
  region, IdP client id, allowed tools (read and write), allowed models
  and, for platforms, platform id, data contract and accountable owner.
  Cedar policies, gateway authorizer settings, data-role trust conditions
  and platform grants are generated from it, so an agent or platform that
  is not in the registry cannot call a tool.
- **Customer agents** are app clients of the tenant's customer Cognito
  user pool. Customers are not workforce identities and never enter Entra
  ID or Identity Center. The pool holds synthetic customers generated from
  the same seed as the golden customer records; a pre token generation
  trigger adds `customer_id` and the home region to the access token.
- **Employee agents** are Entra ID app registrations
  (`mdp-<tenant>-agent-<agent>`), created by the identity administrator and
  declared in [identity/prerequisites.yaml](../identity/prerequisites.yaml).
  The employee signs in to the agent, which obtains an on-behalf-of token
  for the employee gateway's app ID URI. Entra v2 tokens name the calling
  app in `azp`, so Cedar matches `azp` against the registry. Lake Formation
  does **not** read group membership from the context token. The employee
  issuer's IAM OIDC provider is associated with the organization's IAM
  Identity Center instance (group-based access for trusted identity
  propagation), and the context token's trusted identity propagation
  subject is the employee's Identity Center `Username` (their Entra UPN, as
  synced by SCIM). Identity Center then resolves the employee's current
  groups. The synthetic employees are the existing personas.
- **Platforms** are app clients of the tenant's platform Cognito user pool
  (machine clients, client credentials authenticated with a client secret
  by `client_secret_basic`, the method Cognito supports). The secret is
  handed to the platform out of band and rotated by the tenant deployer by
  replacing the app client at least every 90 days. A pre token
  generation trigger adds `platform_id`; the owner comes from the
  registry, never from the platform. Platform data carries an LF-tag
  `platform` set by the tenant deployer from the data contracts. The
  synthetic platform is `c360-crm`, a CRM application.
- **Context-token issuers.** One issuer and one KMS signing key per class
  and tenant, each registered as an IAM OIDC identity provider whose
  client ID list holds the audiences of that class's registered
  applications (generated from the registry). Each data-access role's trust
  policy allows the same list in `<issuer>:aud`, so a per-application
  context token is accepted only by its own class's roles. The
  issuer's discovery document and JWKS are published at a public HTTPS
  location (an S3 bucket behind CloudFront), because STS fetches them.

## 6b. Consumer Systems (Later Phase)

Many consumers are **systems**, not people: a reporting portal, a
customer-facing application, an agent. A system runs under **its own
role** and serves users of **any tenant**, so it cannot be given one role
per tenant. Instead, data access is restricted by the **initiating user**:
the system carries the user to AWS on every request, and each tenant's
policy decides what that user may see.

This is the identity propagation of section 6a.2, used by every consumer
system, not only by applications behind an agent gateway.

### 6b.1 Request Path

```
user ──sign-in──▶ consumer system (own role, no data rights)
                    1. exchange the user's token at the platform
                       token-exchange service ─▶ context token (aud = system)
                    2. AssumeRoleWithWebIdentity(context token)
                       ─▶ data session: source identity = user,
                          TIP identity; groups from Identity Center
                    3. query Athena / Redshift / Lake Formation
                       ─▶ each tenant's grants to the user's groups apply
```

1. **Token exchange.** The system sends the user's token (Entra ID for
   employees, the tenant's Cognito pool for customers) to the platform's
   token-exchange service. The service checks that the system is
   registered and then issues a five-minute **context token** for that
   system's audience. The token carries:
   - the trusted identity propagation subject, the user's Identity Center
     `Username` (for employees, their Entra UPN as synced by SCIM);
   - `act.sub`, the system;
   - single-valued attributes for attribute-based filters, such as
     `customer_id`;
   - source identity and a `jti`.

   The token is signed with the platform's consumer key. The system cannot
   change the subject or attributes. The token carries **no group list**:
   the consumer issuer's IAM OIDC provider is associated with the
   organization's IAM Identity Center instance, and Identity Center
   resolves the user's current groups from its identity store (group-based
   access for trusted identity propagation). A subject that matches no
   Identity Center user gets no group grants.
2. **Data session.** The system calls `AssumeRoleWithWebIdentity` on its
   own data-access role, `consumer-data-<system>`, with the `jti` as the
   session name. STS sets the source identity (the user, persisting across
   role chaining) and the enhanced trusted identity propagation identity.
   Identity Center supplies the user's groups.
3. **Authorization per tenant.** Lake Formation evaluates grants to the
   **user**, not the role:
   - `group:` grants that each tenant owner makes in their tenant policy,
     for example `group:mdp-a-reporting` on Tenant A's consumption zone,
     or `group:mdp-b-reporting-eu` on Tenant B with an EU row filter;
   - attribute-based row filters on user attributes.

   A user in both groups can read both tenants, even in one query; a user
   in neither sees nothing. The system's role holds **no Lake Formation
   grants**, because Lake Formation adds a carrier role's grants to every
   user of that role (SOD-21).

### 6b.2 What the System Must Do

- **Never serve results after the user's access may have changed.** Lake
  Formation checks each new query, not a cache hit or a stored result. The
  system delivers a cached or stored result only within the lifetime of
  the context token it was produced under (five minutes); after that it
  runs the query again in a new data session, so a revoked grant takes
  effect. Stored result objects expire by an S3 lifecycle rule after one
  day, and the system deletes a user's results when it receives a
  deprovisioning event from Identity Center.
- **Never serve one user's results to another.** Lake Formation filters at
  query time, but a system that caches results or writes them to a shared
  location could leak rows across users and tenants. Query results go to a
  per-user location (the user's prefix through S3 Access Grants, or the
  system's results prefix partitioned by the context token's `sub`). A
  cache, if any, is keyed by user.
- **Never query without a user.** The data-access role's trust policy
  requires a source identity; the system has no other path to data.
- **Log the traceability keys**: source identity, the system, and the
  `jti`, as in section 6a.2.

### 6b.3 Roles

| Role | Trusted by | May | May not | Criteria |
|------|-----------|-----|---------|----------|
| `consumer-app-<system>` | The system's compute | Run the system; call the token-exchange service; write its own logs | Hold any data right | CC6.1 |
| `consumer-data-<system>` | The platform consumer issuer (an IAM OIDC provider), with `aud` the system's registered audience and a source identity present | Be the carrier role for the user's trusted identity propagation session; use the system's Athena workgroup and per-user results prefixes | Hold any Lake Formation grant; act without a source identity; write; grant | CC6.1, CC6.3, CC6.7 |
| `token-exchange` (platform) | Lambda | `kms:Sign` with the platform consumer key; read the consumer system registry and validate user tokens | Use any other key; read data | CC6.3 |

- **The platform dev team** owns the consumer system registry
  (`policies/consumers/`): system id, audience, allowed identity
  providers, and the data-access role. Registration is a reviewed PR.
- **Tenant owners** never grant to a system. They grant to user groups and
  attributes in their own tenant policy, so a system's reach into a tenant
  is exactly the union of what that tenant has granted to the system's
  users.
- **If group resolution fails** in the Q-6 spike: the token-exchange
  service resolves the user's `mdp-` groups from the Identity Center
  identity store and the system assumes one carrier role per entitlement
  group (`consumer-data-<system>-<group>`), each holding only that group's
  Lake Formation grants. A user in two tenants' groups then runs one
  session per group, and the system combines the results itself.
- **Agents** (section 6a) are consumer systems too. An employee agent can
  use the platform issuer instead of a per-tenant one when it serves
  several tenants.

## 7. Mapping to AWS Services

- **Entra ID and Identity Center:** Entra groups and synthetic users,
  synced by SCIM; permission sets and account assignments in the
  organization root account. Groups are the unit of assignment and review.
  None of these are created by this repository.
- **Tenant binding:** for people working directly, each tenant permission
  set's policies are rendered with its own tenant, persona and region, and
  compare them with the same resource tags on IAM-level tenant resources
  (Athena workgroups, results locations, secrets). Consumer systems run
  under their own role across tenants and carry the initiating user, whose
  groups and attributes Lake Formation authorizes tenant by tenant
  (section 6b). See [identity/session-tags.md](../identity/session-tags.md).
- **Telemetry:** CloudWatch metrics, logs and alarms, Athena query history
  and Lake Formation audit for the platform are read by `PlatformOps`;
  deployer telemetry (deployer role sessions, workflow runs, `authztools`
  evidence) is read by `PlatformAdmin`, the platform dev team.
- **IAM:** machine roles; GitHub OIDC trust conditions scoped by repository
  and environment; permissions boundaries on every role that can create
  roles.
- **Lake Formation:** `platform-deployer` and the tenant deployers are the
  data lake admins, none of them able to read data (SOD-3);
  `Auditor` is the read-only admin; all tenant grants are LF-tag expressions
  (`tenant`, `zone`, `sensitivity`, `regulation`) written in Cedar and
  deployed by the tenant deployer.
- **Redshift Serverless:** Identity Center groups mapped to database roles;
  `SecurityAdmin` mapped to `sys:secadmin`; `sys:superuser` used only by the
  module's own setup.
- **SageMaker Unified Studio:** `DomainOwner` for the domain; tenant roles as
  project owners and contributors; subscription approval by stewards.
- **CloudTrail and logging (bootstrap):** one trail with log file
  integrity validation; an S3 log bucket with SSE-S3 encryption, a bucket
  policy denying changes to everyone except `LogAdmin` and `BreakGlass`,
  and Object Lock in governance mode so it can still be removed by hand.
  The trail records management events, plus data events from advanced
  event selectors: object deletes in the log bucket (to see governance
  retention bypass), and, in the agent phase, S3 and S3 Tables object
  reads and writes in the lake buckets, DynamoDB item writes in the
  agents' tables, and Lambda invocations of gateway targets, as the
  traceability in section 6a needs. Data events cost only while events
  occur, so they add nothing while the environment is down.
- **Amazon Bedrock AgentCore (later phase):** one Gateway per agent class
  per tenant, with a `CUSTOM_JWT` authorizer (the tenant's customer Cognito
  user pool for customer agents, Entra ID for employee agents, the tenant's
  platform Cognito user pool for platform agents), a policy engine holding
  the Cedar policies compiled by `authorization-aidlc-tools`, and a REQUEST
  interceptor that exchanges the user's token for a context token. Runtimes
  and applications run with roles that have no data rights. Components
  serving a sovereign region are deployed in its AWS Region. See section 6a.
- **STS, IAM OIDC providers and KMS (later phase):** one context-token
  issuer per class and tenant, registered as an IAM OIDC identity provider
  and signing with a KMS asymmetric key; `AssumeRoleWithWebIdentity` sets
  source identity, session tags and the trusted identity propagation
  identity; Lake Formation grants to `group:` and `workload:` principals and
  attribute row filters for agent access.
- **Alerts:** EventBridge rules on IAM and Identity Center changes, Lake
  Formation `PutDataLakeSettings` and `GrantPermissions`, CloudTrail
  `StopLogging`, log bucket `PutBucketPolicy`, `DeleteBucketPolicy` and
  `PutObjectLockConfiguration`, any object delete in the log bucket that
  bypasses governance retention, any BreakGlass sign-in, and (later phase) any change to an
  AgentCore gateway, target, interceptor, policy engine, IAM OIDC provider
  or context-token key made by anyone but a tenant deployer, any `kms:Sign`
  with a context-token key by anyone but its interceptor, and any agent
  data session without a source identity.

## 8. Risk Register (Single-Account and Single-Maintainer Compensations)

| ID | Risk | Compensating control |
|----|------|----------------------|
| R-1 | One maintainer approves their own changes (CC8.1) | Protected environments with a required reviewer; no admin bypass; all changes through PRs and workflow runs; workflow run history joined to CloudTrail `AssumeRoleWithWebIdentity` events as evidence |
| R-2 | No organization SCPs, so an IAM admin could override controls | Permissions boundaries; explicit denies on audit resources; no standing human admin; alerts on IAM and Lake Formation admin changes |
| R-3 | Logs live in the same account as operators, and `LogAdmin`, which manages the bucket policy, could grant itself `s3:BypassGovernanceRetention` and delete locked evidence | Accepted for an ephemeral, synthetic-data environment: governance mode is chosen so the bucket can be removed by hand. Integrity validation; deny rules for everyone else; Object Lock (governance mode); alerts on `StopLogging`, bucket policy and Object Lock configuration changes, and on every delete that bypasses retention |
| R-4 | The workstation administrator used for the first bootstrap and its removal is unrestricted | Used only for those two steps; every use visible in CloudTrail |
| R-5 | Ephemeral environment cannot show controls operating over time | The repository models the controls and generates evidence on each apply; no Type II claim |
| R-6 | Identity objects are created outside the repository and can drift from the manifest | Bootstrap fails on a missing permission set role; the access-review export compares Identity Center with the manifest |
| R-7 | A prompt injection makes an agent request data or actions outside its human's scope | The model never holds credentials; Cedar limits tools per agent; the human's scope is signed into the context token from the validated token, not from tool input; Lake Formation and IAM enforce it against the human's identity; a customer or employee agent cannot exceed what its human may do, and a platform agent cannot exceed its platform's registered data contract |
| R-8 | Tool results leak into traces or logs that operators can read | Payload logging off or redacted (SOD-18); operator role has no access to trace payloads |
| R-9 | The one account is in us-east-1 and the bootstrap trail, Identity Center and Entra ID are global or US-based, so sovereignty is only partial | Components serving a sovereign region keep data, inference, tools and application logs in its AWS Region; management-event metadata and identity remain outside it, and this is stated, not hidden (open questions Q-1 to Q-3) |
| R-10 | A platform's own end user cannot be verified, so a platform action cannot be traced past the platform | The platform's accountable owner is the responsible human of record; the asserted `PlatformUser` is logged for joining with the platform's logs; the owner reviews the platform's activity report; an inactive owner suspends the platform |
| R-11 | A stolen or misused context-token signing key could mint any human's identity | One KMS asymmetric key per class and tenant; only that interceptor's role may sign; five-minute tokens with a single audience; alert on any other `kms:Sign`; data-role trust is limited to one class's issuer and its registered application audiences |
| R-12 | An employee agent outlives the employee's entitlement | Each request needs a fresh Entra token, and Lake Formation resolves the employee's groups from the Identity Center identity store on each credential vend; removal from a group or from Entra reaches Identity Center at the next SCIM sync and ends the agent's access; group access reviews cover agent use |
| R-13 | One operator signs in as every synthetic persona, including conflicting ones such as steward and PII analyst | The personas demonstrate each role boundary and produce per-persona evidence; no claim is made that separate people hold conflicting roles. A real deployment staffs them with different people |
| R-14 | A consumer system caches or stores query results and serves them to a user who is not entitled to them, across users or tenants | Results go to per-user locations; caches are keyed by user; the system's role has no data rights of its own, so every query is authorized for the user; registration review checks result handling; Lake Formation and CloudTrail record the user on each credential vend |

## 9. Evidence Generated as Code (CC6.2, CC6.3)

- This catalog in machine-readable form (`docs/roles.yaml`, later), checked
  in the ci workflow for SOD rule violations in assignments.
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
  engines and their Cedar policies, IAM OIDC providers and data-access role
  trust policies, compared with each tenant's agent registry; results of
  `authorization-aidlc-tools` agent-gateway tests, including a customer
  agent failing to read another customer's record, an employee agent
  failing to read what its employee cannot, a platform agent failing to
  read another platform's data, and a request without a human failing
  everywhere.
- (Later phase) A traceability sample: for randomly chosen CloudTrail data
  events from agent sessions, the chain from the event's source identity
  and request id back to the gateway record, the agent and the human.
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
| (none) | No module yet for the platform token-exchange service and consumer issuer used by consumer systems (section 6b) |
| (none) | No Brockhoff Cloud module yet for AgentCore Gateway, policy engine, token-exchange interceptor, context-token issuers (KMS key, JWKS hosting, IAM OIDC provider) and agent roles; needed before the agent phase |
| `terraform-aws-lakehouse` | Grants to enhanced trusted identity propagation principals (`group:`, `workload:`), attribute-based row filters, and a `platform` LF-tag |
| `data-product-aidlc-tools` | Platform data contracts (origin `platform` tag, write-back tables); a DynamoDB serving output port only if the Q-6 fallback is needed |
| `authorization-aidlc-tools` | Agent-gateway target must emit AgentCore Policy Cedar (`AgentCore::OAuthUser` principals, `hasTag` guards), data-role trust conditions, and `group:` grants mirroring each permission set's grants, with a test that they are identical |
| `authorization-aidlc-tools` (new) | Foundation and derived policy workflows ([docs/bpmn](bpmn/README.md)) need `authztools derive` with derivation proofs, signed `authztools evidence` bundles per deployment, and an expected-access baseline with legacy entitlement comparison |

## 11. Open Questions

| ID | Question |
|----|----------|
| Q-1 | Which of a tenant's regions are sovereign, and which AWS Region serves each? Assumed: Customer 360 `eu`, served from eu-central-1. |
| Q-2 | The platform is one account in us-east-1 ([intent.md](../intent.md) section 10). Serving a sovereign region needs its data stored in its AWS Region, not row-filtered in us-east-1. Add a sovereign regional stack, or model sovereignty without true residency? |
| Q-3 | Is an EU geographic cross-Region inference profile acceptable for agents serving a sovereign region, or only single-Region model IDs (which limits model choice)? |
| Q-4 | Do write tools need an explicit human confirmation step (MCP elicitation), recorded with the action, or is the registration's read/write split enough? Assumed: confirmation for deletes and exports. |
| Q-5 | Which software platforms integrate with Customer 360, and is "the platform's data" defined by origin (lineage) as assumed here, or by a contract that can include derived data? |
| Q-6 | Verify in a spike: enhanced trusted identity propagation with `AssumeRoleWithWebIdentity` from a custom issuer; group resolution through the issuer's association with the organization Identity Center instance, with the token subject mapped to the Identity Center `Username`, and `group:` grants applied from it; attribute-based row filters on `customer_id`; `workload:` grants; and Athena honouring them outside Unified Studio. If group resolution fails: per-group carrier roles for consumer systems and employee agents (section 6b). If attribute filters fail: the DynamoDB serving-table fallback for customers. |
