# Tenant Binding and AWS Session Tags

**Audience:** the identity administrator (Entra ID and the organization
root account) and authors of permission set policies.
**Related:** [prerequisites.yaml](prerequisites.yaml) (permission sets and
groups), [docs/roles.md](../docs/roles.md) (decision "Tenant binding for
people", section 6a for agents).

## 1. Two Ways to Reach Tenant Data

- **Consumer systems** (reporting portals, applications, agents) run under
  **their own role** and serve users of every tenant. They carry the
  initiating user to AWS in a signed context token. Lake Formation then
  authorizes the **user's groups and attributes**, tenant by tenant
  ([docs/roles.md](../docs/roles.md) section 6b). Groups are multi-valued,
  so a user entitled to parts of two tenants is served in one session, and
  each tenant's grant decides its own part.
- **People working directly** (Athena, Unified Studio, Redshift) sign in
  through Identity Center to a **tenant permission set**. The rest of this
  document covers them.

Identity Center session tags are **per user, not per role**, and allow only
**one value** per tag. They cannot describe a user entitled to several
tenants, so they are not used for tenant scoping at all:

- **The permission set carries the tenant.** Every tenant permission set's
  policy is rendered with its own tenant, persona and region as literal
  values, and compares them with the resource tags on IAM-level tenant
  resources: Athena workgroups, results locations, secrets, Unified Studio
  project resources.
- **Lake Formation stays the data control.** It grants to each permission
  set's `AWSReservedSSO_*` role, which is why every tenant role and regional
  analyst has its own permission set.
- **Attribution.** CloudTrail records the Identity Center user in the role
  session name of every event, and the role names the tenant and persona.
- **No Entra claims are needed** for human sessions. No `AccessControl:`
  claims and no Identity Center attribute mappings are configured.

## 2. Permission Set Policies

### 2.1 One workgroup per data-rights persona

Lake Formation does not govern stored query results, so personas with
different row and column rights must never share a workgroup or a results
location. Each tenant permission set that queries data (`analyst-<region>`,
`pii-analyst`, `privacy-ops`, and `data-engineer` for dev testing) gets its
own Athena workgroup, named `<tenant>-<persona>-<region>` (for example
`c360-analyst-us`, `c360-pii-analyst-all`, `c360-data-engineer-dev`). Each
workgroup:

- is tagged `Tenant`, `Persona` and `Region`;
- has its own results prefix,
  `s3://<results-bucket>/<tenant>/<persona>/<region>/`;
- has `EnforceWorkGroupConfiguration = true`, so a query cannot choose
  another results location.

The data engineer's workgroup, `<tenant>-data-engineer-dev`, is tagged
`Region = dev`. It is where the tenant dev team runs dbt against the dev
namespaces, under its own `<tenant>-data-engineer` session (dbt with the
Athena adapter, from a workstation or the Unified Studio project). Its Lake
Formation grants cover only `env = dev` resources plus prod metadata
reads, so a dev query cannot read prod data. The `dbt-<tenant>` CodeBuild
role is not used for dev testing.

### 2.2 Policy template

Rendered once per permission set, replacing `{tenant}`, `{persona}` and
`{region}` with that permission set's values:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "UseOwnPersonaWorkgroup",
      "Effect": "Allow",
      "Action": [
        "athena:StartQueryExecution",
        "athena:GetQueryExecution",
        "athena:GetQueryResults",
        "athena:StopQueryExecution",
        "athena:GetWorkGroup"
      ],
      "Resource": "arn:aws:athena:us-east-1:*:workgroup/*",
      "Condition": {
        "StringEquals": {
          "aws:ResourceTag/Tenant": "{tenant}",
          "aws:ResourceTag/Persona": "{persona}",
          "aws:ResourceTag/Region": "{region}"
        }
      }
    },
    {
      "Sid": "ReadOwnResultsPrefix",
      "Effect": "Allow",
      "Action": ["s3:GetObject", "s3:PutObject"],
      "Resource": "arn:aws:s3:::<results-bucket>/{tenant}/{persona}/{region}/*"
    },
    {
      "Sid": "DenyOtherTenantWorkgroups",
      "Effect": "Deny",
      "Action": "athena:*",
      "Resource": "arn:aws:athena:us-east-1:*:workgroup/*",
      "Condition": {
        "StringNotEquals": { "aws:ResourceTag/Tenant": "{tenant}" }
      }
    },
    {
      "Sid": "DenyOtherPersonaWorkgroups",
      "Effect": "Deny",
      "Action": "athena:*",
      "Resource": "arn:aws:athena:us-east-1:*:workgroup/*",
      "Condition": {
        "StringNotEquals": { "aws:ResourceTag/Persona": "{persona}" }
      }
    },
    {
      "Sid": "DenyOtherRegionWorkgroups",
      "Effect": "Deny",
      "Action": "athena:*",
      "Resource": "arn:aws:athena:us-east-1:*:workgroup/*",
      "Condition": {
        "StringNotEquals": { "aws:ResourceTag/Region": "{region}" }
      }
    }
  ]
}
```

- **`UseOwnPersonaWorkgroup` and `ReadOwnResultsPrefix`** allow only the
  permission set's own workgroup and results prefix.
- **The denies** are one statement per tag, because IAM combines the keys
  in one condition operator with AND: a single statement on `Persona` and
  `Region` would deny only workgroups where both differ. Together they
  block every other tenant's, persona's and region's workgroup, even
  if another policy in the same permission set, such as a broad managed
  policy, would allow it. They are scoped to workgroup ARNs, which always
  carry the tags, so untaggable actions are not blocked.
- **A permission set assigned by mistake** to the wrong person gives that
  person only that permission set's own tenant, persona and region, with
  the matching Lake Formation grants. It never mixes two tenants in one
  session. The mistake itself is caught by the access-review export, which
  compares assignments with the manifest (risk R-6).

### 2.3 Results bucket policy

S3 does not evaluate resource tags on objects, so the results prefixes are
also protected by the results bucket's policy. The tooling generates one
statement per permission set; in a bucket policy, `NotResource` covers only
that bucket's objects:

```json
{
  "Sid": "DenyC360AnalystUsOtherPrefixes",
  "Effect": "Deny",
  "Principal": "*",
  "Action": ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"],
  "NotResource": "arn:aws:s3:::<results-bucket>/c360/analyst/us/*",
  "Condition": {
    "ArnLike": {
      "aws:PrincipalArn": "arn:aws:iam::*:role/aws-reserved/sso.amazonaws.com/*AWSReservedSSO_mdp-c360-analyst-us_*"
    }
  }
}
```

## 3. Users Entitled to More Than One Tenant

Entitlements are **groups per tenant**, for example `mdp-a-reporting` and
`mdp-b-reporting-eu`, each approved by that tenant's owner and granted in
that tenant's policy.

- **Through a consumer system**, the user's groups travel in the context
  token. Lake Formation applies both tenants' grants in the same session:
  all of Tenant A's reporting data and Tenant B's EU rows. A user in only
  `mdp-a-reporting` sees nothing of Tenant B, through the same system and
  the same system role.
- **Working directly**, the same person uses a tenant permission set, one
  tenant per session.

## 4. Verification

The test fixture creates what the checks need, because the first release
has only the `c360` tenant: a workgroup `zz-isolation-test` tagged
`Tenant = isolation-test`, `Persona = analyst` and `Region = us`, with its
own results prefix, and a test permission set rendered for that tenant.
The fixture is created by apply only when the test fixture is enabled, and
destroyed with the tenant stack.

1. **Positive control:** as `c360.analyst.us`, a query in
   `c360-analyst-us` succeeds and its results are readable. Without this,
   a general access failure would look like isolation.
2. As `c360.analyst.us`, a query in `zz-isolation-test` (another tenant)
   is denied, and reading the `c360/pii-analyst/all/` results prefix is
   denied.
3. **Region only differs:** as `c360.analyst.us`, a query in
   `c360-analyst-eu` (same persona) is denied.
4. **Persona only differs:** as `c360.pii.analyst`, a query in
   `c360-privacy-ops-all` (same region, `all`) is denied.
5. As `c360.engineer`, a query in `c360-data-engineer-dev` can read the
   `c360_dev` namespaces and cannot read any prod table.
6. The access-review export (docs/roles.md section 9) lists each person's
   permission sets and groups, so every tenant owner sees who is entitled
   to their tenant.

Consumer systems are verified separately (docs/roles.md section 6b, later
phase). Through one system, a user in `mdp-a-reporting` reads Tenant A and
nothing of Tenant B. A user in `mdp-a-reporting` and `mdp-b-reporting-eu`
reads Tenant A and only Tenant B's EU rows. A request without a user is
refused.

## 5. Agent Sessions (Later Phase)

AI agents do not sign in through Identity Center. An agent always acts for
one human in one tenant, and the human's attributes reach AWS through a
signed **context token** that the AgentCore Gateway interceptor mints from
the validated user token. The application behind the gateway passes it to
`sts:AssumeRoleWithWebIdentity`, and STS sets:

- **session tags** `Tenant`, `Region`, `AgentClass`, `AgentId` and, by
  class, `CustomerId` or `PlatformId`, from the token's
  `https://aws.amazon.com/tags` claim;
- **source identity**, the responsible human (`cust.<id>` or `emp.<oid>`),
  from the `https://aws.amazon.com/source_identity` claim; it persists
  across role chaining and is in every CloudTrail event;
- the **trusted identity propagation** identity, so Lake Formation
  authorizes the human.

For employee agents, `Tenant` is the tenant of the gateway the request came
through (gateways are per tenant), and `Region` comes from the employee's
group for that tenant (`mdp-<tenant>-analyst-<region>`, or `all`). An agent
that serves several tenants is a consumer system and uses the platform
issuer instead, where the user's groups decide each tenant's part
(docs/roles.md section 6b). The data-access roles'
trust policies require these tags and a source identity. See
[docs/roles.md](../docs/roles.md) section 6a.

## 6. Caveats

- An earlier version of this design sent `Tenant`, `Region` and `Persona`
  from Entra ID as SAML `AccessControl:` claims. It was dropped because
  those tags are single-valued and per user, which cannot represent a
  user entitled to several tenants. If a later design brings session
  tags back for human sessions, they must not be used for tenant scoping.
- The `ArnLike` pattern for `AWSReservedSSO_*` roles follows the path
  Identity Center uses for provisioned roles; check it in the account
  before use.
