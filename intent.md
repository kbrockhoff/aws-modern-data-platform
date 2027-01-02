# Intent: Modern Data Platform on AWS Reference Environment

**Status:** Draft
**Date:** 2026-12-26 (revised 2026-12-26: all open questions decided)
**Owner:** Kevin Brockhoff

## 1. Summary

Build a monorepo that provisions a complete, working data platform in one AWS
account, then provisions one or more **tenants** on it. **Customer 360** is
the first tenant. Everything is defined as code with open standards. Any
operator can bring the whole environment up from nothing, use it, and tear it
down again, with nothing left behind.

The environment uses the Brockhoff Cloud **`Ephemeral`** environment type. It
exists only while someone needs it, holds no data that cannot be regenerated,
and costs as little as possible while it is up and nothing once it is gone.

## 2. Problem

The Brockhoff Cloud tools and modules are each tested on their own, but not
together:

- **`authorization-aidlc-tools`** compiles Cedar policy to Lake Formation,
  IAM and agent-gateway targets and proves the result has no access holes.
  Its holes only show up against real grants, real roles and real data.
- **`data-product-aidlc-tools`** (`dpspec`) lints and translates ODPS and
  ODCS specifications into platform definitions. Its translators need a real
  platform to deploy to, and its outputs need real queries to check them.
- The Terraform modules (`terraform-aws-vpc`, `-pgaurora`, `-lakehouse`,
  `-redshift`, `-sagemaker-unified-studio`, `-cicdrole`) and
  `terraform-provider-context` each have examples, but no example wires them
  into one platform with real data flowing through it.

There is also no environment to show the platform to an audience. Conference
demos and Substack articles on data platforms and systems of intelligence need
a realistic, repeatable environment with believable data, whose cost the
author can afford to run often.

## 3. Goals

1. **Complete platform, end to end.** Operational source database, near
   real-time CDC into the lakehouse, raw/curated/consumption zones built
   with dbt, a Redshift Serverless warehouse, and analyst access through
   SageMaker Unified Studio. This covers the platform features in the
   README: CDC, fine-grained access, SOC 2 separation of duties, open
   standards and analyst workbooks. The semantic/ontology layer and agent
   access come later (section 9).
2. **Multi-tenant from the start.** The platform and its tenants are separate
   stacks. A tenant is added by adding a folder of specifications, not by
   changing platform code. Customer 360 proves the pattern. A second tenant
   must be possible without platform changes.
3. **Customer 360 as the first tenant.** A realistic customer domain: source
   systems with customers, accounts, orders and interactions; identity
   resolution into a golden customer record; and published data products for
   analytics (and, later, agents). Data is **synthetic** and generated reproducibly from
   a seed. No real personal data ever enters the environment.
4. **Test bed for the AI-DLC tools.**
   - Tenant data products are written in ODPS/ODCS and deployed through
     `dpspec` translators. Nothing is hand-written that `dpspec` can generate.
   - Tenant and platform access is written in Cedar and deployed and verified
     through `authorization-aidlc-tools`. Deliberately seeded access holes
     (in a test fixture, not the default deployment) confirm the verifier
     catches them.
   - Each tool version can be tested against the environment by running
     the apply workflow with that version pinned.
5. **Ephemeral by design.** One manually run workflow brings the environment
   up, and another tears it down (section 6e). Teardown is complete: nothing
   is left except the no-cost bootstrap resources, so no orphaned buckets,
   snapshots, ENIs, KMS keys outside their deletion window or log groups.
   Rebuild time from bootstrap state is measured and within the `Ephemeral`
   RTO of 48 hours (target: well under 2 hours).
6. **Lowest practical cost.** See section 7. Cost is a design constraint, not
   an afterthought.
7. **Demo-ready.** A scripted demo path (load data, watch a CDC change flow
   through, query as two personas who see different rows and columns in
   Athena and in Redshift from Unified Studio) that works the same every
   time and can be reset quickly.
8. **Publishable.** The repository is public-quality: no secrets, account IDs
   or personal data in code. Diagrams and walkthroughs can be lifted into
   articles and talks.

## 4. Non-Goals

- **Production use.** Nothing is tuned for availability, durability or real
  workloads. No backups, cross-Region copies or DR.
- **Real customer data.** Synthetic data only.
- **A general-purpose multi-account landing zone.** The platform lives in one
  account. Account vending, Control Tower and Organizations belong in
  `bkffllc-aws-infra`.
- **New Terraform modules.** The monorepo composes the existing modules.
  Gaps found are fixed in the module repositories, not worked around here.
- **Comparing vendors or engines.** One stack is chosen per layer.
- **In the first release: any semantic/ontology layer component, agent
  gateway or agent access** (see section 9).

## 5. Users and Use Cases

| User | Use case |
|------|----------|
| Tool developer | Run `authorization-aidlc-tools` or `dpspec` against a real platform and confirm the output is correct and complete |
| Module developer | Integration-test a Brockhoff Cloud Terraform module alongside the others |
| Speaker | Bring up the environment before a talk, run the demo, tear it down after |
| Writer | Reproduce a scenario for a Substack article and capture queries, results and diagrams |
| Platform operator (persona) | Watch platform telemetry, acknowledge alerts and run runbooks, without reading tenant data |
| Tenant data engineer (persona) | Add or change a data product by editing ODPS/ODCS specs and test it in the tenant's dev namespaces |
| Analyst (persona) | Query consumption-zone products in a workbook, seeing only permitted rows and columns |
| AI agent (persona, later phase) | Answer questions over published data products through a governed gateway |
| Auditor (persona) | See who can access what and the evidence that separation of duties holds |

## 6. Scope

### 6a. Platform (shared by all tenants)

- **Context and naming:** `terraform-provider-context` with
  `environment_type = "Ephemeral"`.
- **Deployment:** plain Terraform stacks (no Nx; `brockhoff-cloud-nx-plugins`
  is not ready), deployed and destroyed by the GitHub Actions workflows in
  section 6e.
- **Deployment identity:** GitHub Actions OIDC roles from
  `terraform-aws-cicdrole` with the least-privilege `deployer` submodule
  policy of each module, created by the bootstrap workflow; separate roles
  for the platform and tenant stacks (separation of duties).
- **Network:** `terraform-aws-vpc`, minimal: no NAT gateway by default, gateway
  endpoints for S3 and DynamoDB, interface endpoints only where a service has
  no alternative. The DMS replication instance needs Secrets Manager and
  Kinesis Data Streams interface endpoints (pgaurora creates none), in a
  single AZ.
- **Operational source:** `terraform-aws-pgaurora` (v0.2.0 or later),
  Aurora PostgreSQL Serverless v2. With CDC on, Aurora does not pause the
  writer, so it idles at 0.5 ACU instead of scaling to zero. Requires the
  `awscc` provider.
- **CDC:** pgaurora's built-in change data capture with
  `cdc_config.mode = "dms"`: the `cdc_replicator` user and publication, a
  `dms.t3.small` single-AZ replication instance, a Kinesis stream, and Data
  Firehose delivery into an append-only Iceberg table (`cdc_raw_dms`) in a
  **CDC namespace of its own**, `<tenant>_cdc` in the raw-zone table
  bucket. The platform stack owns that namespace as an explicit
  `aws_s3tables_namespace` and passes it to pgaurora as
  `cdc_config.namespace`, so pgaurora never creates it and the lakehouse
  `modules/tenant`, which creates a namespace named after the tenant in
  each zone, never collides with it. dbt reads `<tenant>_cdc.cdc_raw_dms`
  and writes the tenant's own namespaces. The table is created at apply, so
  the tenant deployer can tag it in the same run. With
  `catalog_access = "lake_formation"` the module grants the Firehose role
  `ALL` on the table, so it runs under the platform deployer (a Lake
  Formation admin). `remove_tables_on_destroy = true`, so destroy leaves no
  raw table behind. **Destroy order:** the destroy workflow first disables
  each tenant's dbt schedule, waits for any running dbt build to finish,
  and, under the tenant deployer, drops every table in the tenant's own
  namespaces, including `<tenant>_dev`, because dbt and the dev team create those tables outside
  Terraform and S3 Tables deletes only empty namespaces. The tenant stacks
  then delete their now-empty namespaces, which never hold the CDC table. The platform
  stack then destroys pgaurora, which removes `cdc_raw_dms`, and only then
  the `<tenant>_cdc` namespace, which depends on it.
- **Lakehouse:** `terraform-aws-lakehouse`: S3 Tables (Iceberg), Lake
  Formation with LF-tags, and one Athena workgroup and results prefix per
  data-rights persona of each tenant (for example `c360-analyst-us`,
  `c360-pii-analyst-all`), because Lake Formation does not govern stored
  query results ([identity/session-tags.md](identity/session-tags.md)).
- **Transformations:** dbt on Athena for raw → curated → consumption. dbt
  builds lakehouse tables only, never Redshift models. The tenant stack
  creates an **EventBridge Scheduler** schedule (every 5 minutes while the
  environment is up) in the `DISABLED` state, controlled by the variable
  `dbt_schedule_enabled` (default `false`). It runs an incremental dbt
  build in a CodeBuild project under the `dbt-<tenant>` role, so CDC
  changes reach the consumption zone within minutes (success criterion 2).
  Apply deploys the tenant stack, runs the full dbt build once, and only
  after it succeeds applies the tenant stack again with
  `dbt_schedule_enabled = true`. It is an in-account schedule, not a
  GitHub workflow, and destroy disables it first and removes it with the
  tenant stack.
- **Warehouse:** `terraform-aws-redshift`, Redshift Serverless at minimum base
  capacity with RPU usage limits, always deployed. Redshift stores no
  tables of its own: it only reads the consumption zone through the
  lakehouse catalog, under the same Lake Formation grants.
- **Analyst workspace:** `terraform-aws-sagemaker-unified-studio` domain with
  Identity Center sign-in (us-east-1), connected to the lakehouse and to the
  Redshift Serverless workgroup.
- **Roles and personas:** every platform and tenant role, and the
  separation-of-duties rules between them, are defined in the SOC 2 role
  catalog, [docs/roles.md](docs/roles.md). Human roles are Entra ID groups
  synced to Identity Center, with permission sets in the organization root
  account and one synthetic persona user each. They are declared in
  [identity/prerequisites.yaml](identity/prerequisites.yaml) and created
  outside this repository. People who query directly are bound to a
  tenant by permission set, not by session tags
  ([identity/session-tags.md](identity/session-tags.md)). Consumer systems
  (later phase) run under their own role across all tenants and carry the
  initiating user, whose groups and attributes each tenant's grants
  authorize ([docs/roles.md](docs/roles.md) section 6b).
- **Development environments:** in practice a complete separate
  deployment, in the same or a different account. In this reference
  environment each tenant's dev work uses separate namespaces
  (`<tenant>_dev`, LF-tag `env = dev`) on the single platform, with
  synthetic data only.

### 6b. Tenants

- Each tenant lives in `tenants/<name>/` with its ODPS/ODCS data product
  specs, Cedar policies, dbt project, synthetic data generator and its own
  Terraform stack.
- The tenant stack uses the lakehouse `modules/tenant`, pinned to
  `terraform-aws-lakehouse` v0.6.0 with `verify_deployer_admin` left at its
  default `true`, and the Unified Studio
  project submodule. It is deployed by the tenant deployer role, which cannot
  change platform resources and is the only principal that applies the
  tenant's LF-tags, from its specs. As the module requires, the tenant
  deployer is a Lake Formation data-lake admin, listed by the platform stack
  in the data-lake settings; an IAM deny on data access keeps it from
  reading data ([docs/roles.md](docs/roles.md) SOD-3).
- Each tenant gets the per-tenant roles in [docs/roles.md](docs/roles.md)
  section 6 (data owner, steward, data engineer, analyst, PII analyst,
  privacy operations), with analysts split into one role per region
  (Customer 360: US and EU).

### 6c. Customer 360 tenant

- Source schema in Aurora: customers, addresses, accounts, orders, support
  interactions, marketing consent.
- Raw → curated (cleansed, conformed, identity-resolved) → consumption
  (golden customer, customer lifetime value, churn risk, consent-aware
  marketing audience).
- Sensitivity and regulation tags (PII, GDPR/CCPA-style consent) that drive
  row and column filtering per persona.
- A small, reproducible data volume: large enough to be believable in a demo,
  small enough to load in minutes and cost cents to scan.

### 6d. Monorepo layout (indicative)

```
platform/            # platform Terraform stack(s)
tenants/customer-360/  # specs, policies, dbt project, data generator, stack
policies/            # platform-level Cedar
demos/               # scripted demo scenarios and reset scripts
docs/                # architecture, ADRs, article/talk material
tests/               # end-to-end and tool integration tests
.github/workflows/   # bootstrap, apply and destroy workflows
bootstrap/           # Terraform stack run by the bootstrap workflow
```

### 6e. GitHub Actions workflows

There are exactly four workflows. **ci** runs on every pull request; the
other three are started by hand (`workflow_dispatch`). None runs on a
schedule or a push.

| Workflow | What it does | Lifetime of what it creates |
|----------|--------------|-----------------------------|
| **ci** | On each pull request, with no AWS credentials: validates foundation policies, builds derived policies from them, and runs `authztools` lint, verify, translate, soundness check and access diff, plus `dpspec` lint and test. Posts the access diff to the pull request; a failure blocks the merge. See [docs/bpmn](docs/bpmn/README.md) | Creates nothing in AWS |
| **bootstrap** | Provisions the IAM roles and any other resources the other two workflows need, limited to resources with no ongoing cost (or negligible cost, such as an almost empty state bucket) | Long-lived: kept between sessions, not touched by destroy |
| **apply** | Deploys the platform stack, then each tenant stack (dbt schedule disabled), then loads synthetic data, runs the full dbt build, and enables each tenant's dbt schedule. Policies are regenerated from `main` by the pinned `authztools`: foundation policies are deployed to their sources first, then derived policies to the higher layers, each followed by a drift check and an `authztools` evidence bundle | Ephemeral: only while a session needs it |
| **destroy** | Disables each dbt schedule, waits for running builds and drops the tables created outside Terraform in each tenant's namespaces, then destroys every tenant stack, then the platform stack, then checks that no billable resources remain | Leaves only bootstrap resources |

Candidate bootstrap resources:

- GitHub Actions OIDC identity provider.
- IAM roles for the apply and destroy workflows, with the `deployer`
  submodule policies of each module; separate platform and tenant roles.
- An IAM role for the bootstrap workflow itself, so later bootstrap runs
  happen in GitHub Actions instead of on a workstation.
- The Terraform state bucket (SSE-S3 encryption, so no KMS key cost),
  holding the bootstrap state and the platform and tenant state under
  separate keys.
- Lookups (not creation) of the `AWSReservedSSO_*` roles for every
  first-release permission set in
  [identity/prerequisites.yaml](identity/prerequisites.yaml) (the top-level
  `permission_sets`, not the later-phase `agents` block, which has
  `checked_by_bootstrap: false`), failing if one is missing.
- The BreakGlass IAM role, which works even if federation fails.
- The audit trail: a CloudTrail trail with log file integrity validation,
  recording management events plus the data events listed in
  [docs/roles.md](docs/roles.md) section 7, and its log bucket (SSE-S3, deny rules for all but
  LogAdmin and BreakGlass, Object Lock in governance mode), so the evidence
  of every apply and destroy survives.
- EventBridge alert rules on IAM, Identity Center, Lake Formation admin and
  CloudTrail changes, on log bucket policy and Object Lock changes and
  retention-bypassing deletes, and on BreakGlass use.
- AWS Budget and its alerts (the safety net for a forgotten environment,
  so it must outlive every destroy).

Anything that carries an hourly or monthly charge, such as KMS keys,
VPC endpoints, Secrets Manager secrets or log groups with data, belongs in
the apply workflow, not in bootstrap.

Bootstrap lifecycle:

1. **First run, from a workstation.** An operator with administrative
   credentials runs the bootstrap stack with local state. It creates the
   state bucket and the roles, then the local state is migrated into the
   bucket it created (`terraform init -migrate-state`).
2. **Later runs, from the bootstrap workflow,** using the bootstrap role
   and the state in the bucket, for example to add a tenant role.
3. **Removal, by hand only.** No workflow destroys bootstrap. An operator
   on a workstation migrates the state back to local, then destroys the
   stack, emptying the state bucket last.

## 7. Cost Constraints

The environment uses `Ephemeral` defaults: no RPO, RTO 48 hours, monitoring
and alarms off, KMS deletion window 7 days. On top of that:

- **Idle cost near zero.** Prefer services billed per use or that scale to
  zero: S3 Tables, Athena, Lambda, Aurora Serverless v2 at 0 ACU, Redshift
  Serverless at minimum base capacity (billed only while queries run).
  Avoid always-on compute.
- **Avoid fixed hourly charges.** No NAT gateways, provisioned clusters,
  OpenSearch domains or MSK clusters unless no alternative exists, and then
  behind a flag that is off by default. CDC is the accepted exception: it
  runs at the smallest size (`dms.t3.small`, single AZ, 0.5 ACU Aurora
  floor, two single-AZ interface endpoints) only while the environment is
  up.
  Minimize interface VPC endpoints and use a single AZ where the module
  allows it.
- **Short life.** The normal pattern is up for a session, then destroyed by
  running the destroy workflow by hand. There is no
  scheduled teardown, so budget alerts are the only safety net for a
  forgotten environment.
- **Guardrails.** An AWS Budget with alerts on the account; Athena scan
  limits per workgroup; Redshift RPU usage limits; short log retention.
- **Visible.** Each stack reports its idle monthly estimate (modules already
  produce one), and the README states the expected cost of one demo session
  and of a day left running.
- **Target:** under **US$5 per day** while up and idle, and **$0** after
  teardown (excluding KMS keys awaiting deletion). CDC alone is roughly
  US$3 to US$4 per day (Aurora 0.5 ACU floor, the DMS instance, the
  Kinesis stream and two interface endpoints), leaving little margin; the
  pgaurora cost estimate (`cdc_change_gb_per_day`) and the first measured
  deployment confirm it.

## 8. Success Criteria (first release)

1. In an account where only the bootstrap workflow has run, the apply
   workflow deploys the platform and the Customer 360 tenant, and loads
   synthetic data, with no manual steps.
2. A change in Aurora appears in the consumption zone within minutes.
3. Two analyst personas querying the same product see different rows and
   columns, as the Cedar policy says, in Athena and in Redshift Serverless
   through Unified Studio.
4. `authorization-aidlc-tools` verifies the deployed grants with no holes,
   and flags each seeded hole in the test fixture.
5. Every Customer 360 data product is deployed from ODPS/ODCS through
   `dpspec`, and its ODCS quality checks pass.
6. The destroy workflow removes everything apply created; its inventory
   check finds no billable resources left, only the bootstrap resources.
7. Running bootstrap, then apply, destroy, apply again works without
   changes, and bootstrap costs nothing while the environment is down.
8. Measured idle and session costs are published in the README and meet the
   target.
9. The demo script runs start to finish without manual fixes.

## 9. Later Phases

- **Semantic/ontology layer.** Business metrics, dimensions and relationships
  in **Apache Ossie**, and the domain ontology in **OWL 2**, both kept as
  version-controlled definitions next to the data product specs, translated
  into the platform the same way. Agents answer through the semantic layer
  instead of raw tables, and Cedar governs that access too.
- **Second tenant** in a different domain, to prove the tenant pattern and
  cross-tenant sharing through the consumption zone.
- **Agent scenarios** for system-of-intelligence talks: an agent gateway and
  agents acting on governed data products, with authorization enforced at
  the gateway.
- **Optional components** behind flags: zero-ETL, streaming ingestion.

## 10. Constraints and Assumptions

- One AWS account in **us-east-1**, the Region of the IAM Identity Center
  instance. The account is dedicated to this environment, so a full teardown
  cannot affect anything else.
- Terraform is the deployment tool, using the Brockhoff Cloud modules at
  pinned versions, run from GitHub Actions workflows.
- CDC comes from `terraform-aws-pgaurora` v0.2.0 (DMS mode); this
  environment is its first integration test.
- Users and groups are managed in Microsoft Entra ID and provisioned by
  SCIM into IAM Identity Center (us-east-1), administered from the
  organization root account. An identity administrator creates the groups,
  synthetic users (plus-addressed email) and permission sets declared in
  [identity/prerequisites.yaml](identity/prerequisites.yaml) before the
  first bootstrap. Everything else the apply and destroy workflows need
  comes from the bootstrap stack (using `terraform-aws-cicdrole` and
  `terraform-aws-s3backend`).
- An operator has administrative credentials for the account on a
  workstation, used for the first bootstrap run and for removing bootstrap.
- Open standards wherever they exist: Iceberg, ODPS, ODCS, Cedar, OpenLineage,
  and later Ossie and OWL 2.
- The repository is public. No account IDs, secrets or personal data in code.

## 11. Risks

| Risk | Mitigation |
|------|------------|
| A forgotten environment runs up a bill (teardown is manual only) | Budget alerts, no fixed-cost services by default, idle cost kept near zero |
| DMS, the Kinesis stream and the Aurora floor carry an hourly cost | Smallest sizes, single AZ, up only during sessions; measure it and state it in the README |
| A DMS source endpoint stays failed after a fix, or the slot is invalidated by the WAL cap | Follow the pgaurora cdc-dms runbook (test connection, resynchronize) |
| Teardown leaves orphans (S3 Tables, Lake Formation grants, Studio domains, ENIs) | Inventory check after destroy as a test; fix gaps in the modules |
| CDC latency is bounded by Firehose buffering (300 s minimum `data_freshness_seconds`) | Success criterion 2 allows minutes; measure end-to-end latency |
| Unified Studio or Identity Center setup is slow or manual | Script what can be scripted; Identity Center is pre-existing in us-east-1 |
| Apache Ossie has no stable release | Later phase only, behind an experimental flag, as in `dpspec` |
| Demo fails live | Rehearsed scripts, a reset command, and a recorded fallback |

## 12. Decisions

| Question | Decision |
|----------|----------|
| CDC mechanism | `terraform-aws-pgaurora` v0.2.0 built-in CDC, `dms` mode (raw table created and grantable at apply) |
| Monorepo tooling | Plain Terraform stacks run by GitHub Actions workflows; Nx plugins are not ready |
| Transformations between zones | dbt on Athena; lakehouse tables only |
| Agent gateway and semantic layer | Not in the first release |
| Redshift | Redshift Serverless in the first release, connected to SageMaker Unified Studio; reads the consumption zone only, holds no tables of its own |
| Workflows | Three GitHub Actions workflows, all run by hand: bootstrap (no-cost prerequisites such as IAM roles), apply, destroy |
| Teardown | The destroy workflow, run by hand only; no schedule |
| Bootstrap credentials | First run from a workstation with administrative credentials; later runs from the bootstrap workflow with its own role |
| Bootstrap state | Bootstrap creates its own state bucket and migrates its local state into it; the platform and tenant stacks use the same bucket |
| Removing bootstrap | By hand from a workstation only; no workflow destroys it |
| Staffing of SOC 2 roles | Synthetic Identity Center persona users, one per role; no real person holds conflicting roles |
| Change approval | Protected GitHub environments with a required reviewer, no admin bypass, and self-approval recorded as a compensating control |
| LF-tags | Applied only by tenant deployers from specs; no human tagging rights |
| Audit logging | CloudTrail trail and log bucket in bootstrap, surviving every destroy |
| Identity | Entra ID groups and users via SCIM to Identity Center in the organization root account; declared in a prerequisite manifest, created outside the repo; synthetic users use plus-addressing |
| Region | us-east-1, where the IAM Identity Center instance is |

## 13. Open Questions

None at present.
