# AWS Session Tags: Entra ID and IAM Identity Center Setup

**Audience:** the identity administrator (Entra ID and the organization
root account). This repository does not perform these steps.
**Related:** [prerequisites.yaml](prerequisites.yaml) (`session_tags` and the
`tags` of each synthetic user), [docs/roles.md](../docs/roles.md).

## 1. What Session Tags Are For

When a user signs in through Identity Center, AWS can attach **session tags**
to their session. Policies read them as `aws:PrincipalTag/<key>` and compare
them with resource tags (`aws:ResourceTag/<key>`). This is attribute-based
access control (ABAC).

In this platform, session tags are **defense in depth**, not the main
control:

- **Lake Formation** still decides table, column and row access, through
  grants to each permission set's `AWSReservedSSO_*` role (that is why every
  tenant role and regional analyst has its own permission set).
- **Session tags** restrict the IAM-level resources around the data: a
  persona's Athena workgroup, its query results location, its Unified Studio
  project resources and its secrets. A user whose `Tenant` tag does not
  match a resource's `Tenant` tag is denied, even if a permission set is
  assigned by mistake.
- Session tags are recorded in CloudTrail with each session, which gives
  per-user attribution for access reviews (CC6.3, CC7.2).

## 2. Tags

| Key | Entra source attribute | Values | Matched to resource tag |
|-----|------------------------|--------|-------------------------|
| `Tenant` | `extensionAttribute1` | `platform`, or the tenant key (`c360`) | `Tenant` |
| `Region` | `extensionAttribute2` | `all`, or the region (`us`, `eu`) | `Region` |
| `Persona` | `extensionAttribute3` | the role name, for example `analyst` | none; used in conditions and visible in CloudTrail |

Each tag has **one value**. Identity Center does not support multi-value
session tags, so a user who needs two tenants needs two Entra users. The
synthetic personas are single-tenant by design.

The apply workflow tags every tenant-owned AWS resource with `Tenant` and,
where it is regional, `Region`, so the resource side of each comparison
exists.

## 3. Setup

Session tags are sent from Entra ID in the SAML assertion. They are **not**
mapped on the Identity Center attributes page (see step 3.2).

### 3.1 Set the attribute values in Entra ID

For each synthetic user in [prerequisites.yaml](prerequisites.yaml), set
`extensionAttribute1` to `3` to the values in that user's `tags`. In a
cloud-only Entra tenant these are set through Microsoft Graph
(`onPremisesExtensionAttributes`) or the Entra admin center.

### 3.2 Enable attributes for access control in Identity Center

In the **organization root account**, us-east-1:

1. Open the IAM Identity Center console and choose **Settings**.
2. On the **Attributes for access control** tab, enable the feature.
3. **Do not add mappings** for `Tenant`, `Region` or `Persona`. A mapping
   defined in Identity Center takes precedence over, and replaces, the
   value sent in the SAML assertion. Leaving them unmapped lets the Entra
   values through.

### 3.3 Add the SAML claims in Entra ID

In the Microsoft Entra admin center:

1. Go to **Identity > Applications > Enterprise applications** and choose
   the **AWS IAM Identity Center** application.
2. Choose **Single sign-on**, then **Edit** in **Attributes & Claims**.
3. For each tag, choose **Add new claim** and set:

   | Field | Value |
   |-------|-------|
   | Name | `AccessControl:Tenant` (then `AccessControl:Region`, `AccessControl:Persona`) |
   | Namespace | `https://aws.amazon.com/SAML/Attributes` |
   | Source | Attribute |
   | Source attribute | `user.extensionattribute1` (then `2`, `3`) |

4. Choose **Save**.

### 3.4 Write permission set policies with `aws:PrincipalTag`

**One workgroup per data-rights persona.** Lake Formation does not govern
stored query results, so personas with different row and column rights
must never share a workgroup or a results location. Each tenant permission
set that queries data (`analyst-<region>`, `pii-analyst`, `privacy-ops`)
gets its own Athena workgroup, named `<tenant>-<persona>-<region>` (for
example `c360-analyst-us`, `c360-pii-analyst-all`). Each workgroup:

- is tagged `Tenant`, `Persona` and `Region`;
- has its own results prefix,
  `s3://<results-bucket>/<tenant>/<persona>/<region>/`;
- has `EnforceWorkGroupConfiguration = true`, so a query cannot choose
  another results location.

**Policy for each tenant permission set.** The template below is rendered
once per permission set, with `{tenant}` replaced by its literal tenant
key:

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
          "aws:ResourceTag/Tenant": "${aws:PrincipalTag/Tenant}",
          "aws:ResourceTag/Persona": "${aws:PrincipalTag/Persona}",
          "aws:ResourceTag/Region": "${aws:PrincipalTag/Region}"
        }
      }
    },
    {
      "Sid": "ReadOwnResultsPrefix",
      "Effect": "Allow",
      "Action": ["s3:GetObject", "s3:PutObject"],
      "Resource": "arn:aws:s3:::<results-bucket>/${aws:PrincipalTag/Tenant}/${aws:PrincipalTag/Persona}/${aws:PrincipalTag/Region}/*"
    },
    {
      "Sid": "DenyOtherTenantOrPersonaWorkgroups",
      "Effect": "Deny",
      "Action": "athena:*",
      "Resource": "arn:aws:athena:us-east-1:*:workgroup/*",
      "Condition": {
        "StringNotEquals": {
          "aws:ResourceTag/Tenant": "${aws:PrincipalTag/Tenant}"
        }
      }
    },
    {
      "Sid": "DenyOtherPersonaWorkgroups",
      "Effect": "Deny",
      "Action": "athena:*",
      "Resource": "arn:aws:athena:us-east-1:*:workgroup/*",
      "Condition": {
        "StringNotEquals": {
          "aws:ResourceTag/Persona": "${aws:PrincipalTag/Persona}"
        }
      }
    },
    {
      "Sid": "BindPermissionSetToItsTenant",
      "Effect": "Deny",
      "Action": "*",
      "Resource": "*",
      "Condition": {
        "StringNotEquals": { "aws:PrincipalTag/Tenant": "{tenant}" }
      }
    }
  ]
}
```

- **`UseOwnPersonaWorkgroup` and `ReadOwnResultsPrefix`** allow only the
  persona's own workgroup and results prefix.
- **The explicit denies** (`DenyOther...`) block another tenant's or
  persona's workgroup, even if another policy in the same permission set,
  such as a broad managed policy, would allow it. They are scoped to
  workgroup ARNs, which always carry the tags, so untaggable actions are
  not blocked.
- **Results prefixes** are protected by the results bucket's policy, because
  S3 does not evaluate resource tags on objects. In a bucket policy,
  `NotResource` covers only that bucket's objects:

  ```json
  {
    "Sid": "DenyOtherPersonaResults",
    "Effect": "Deny",
    "Principal": "*",
    "Action": ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"],
    "NotResource": "arn:aws:s3:::<results-bucket>/${aws:PrincipalTag/Tenant}/${aws:PrincipalTag/Persona}/${aws:PrincipalTag/Region}/*",
    "Condition": { "Null": { "aws:PrincipalTag/Persona": "false" } }
  }
  ```

  It applies to every session that carries a `Persona` tag, whatever its
  IAM policies allow.
- **`BindPermissionSetToItsTenant`** rejects any session whose `Tenant` tag
  is not this permission set's own tenant. If a `c360` user is assigned
  another tenant's permission set by mistake, the session is denied
  outright. A workgroup-tag comparison alone would let it through, with
  the other tenant's Lake Formation grants. This statement also denies a
  session with no `Tenant` tag at all, so a broken claim configuration
  fails closed.

Platform permission sets, which have `Tenant = platform`, use the same
statement with `{tenant}` set to `platform`.

## 4. Verification

The test fixture creates what the checks need, because the first release
has only the `c360` tenant: a workgroup `zz-isolation-test` tagged
`Tenant = isolation-test`, `Persona = analyst` and `Region = us`, with its
own results prefix. The fixture is created by apply only when the test
fixture is enabled, and destroyed with the tenant stack.

1. Sign in as each synthetic user and check, in CloudTrail, that the
   `AssumeRoleWithSAML` event for the session carries the expected
   `principalTags`.
2. **Positive control:** as `c360.analyst.us`, a query in
   `c360-analyst-us` succeeds and its results are readable. Without this,
   a general access failure would look like isolation.
3. As `c360.analyst.us`, a query in `zz-isolation-test` (another tenant)
   and in `c360-pii-analyst-all` (another persona) is denied, and reading
   the `c360/pii-analyst/all/` results prefix is denied.
4. Assign `c360.analyst.us` a test permission set rendered with
   `{tenant} = isolation-test`: every action in that session is denied by
   `BindPermissionSetToItsTenant`.
5. Temporarily clear a test user's `extensionAttribute1`: every action is
   denied.
6. The access-review export (docs/roles.md section 9) includes each
   persona's session tags next to its group memberships.

## 5. Agent Sessions (Later Phase)

AI agents do not sign in through Identity Center, so none of the setup above
applies to them. An agent always acts for one human, and the human's
attributes reach AWS through a signed **context token** that the AgentCore
Gateway interceptor mints from the validated user token. The application
behind the gateway passes it to `sts:AssumeRoleWithWebIdentity`, and STS
sets:

- **session tags** `Tenant`, `Region`, `AgentClass`, `AgentId` and, by
  class, `CustomerId` or `PlatformId`, from the token's
  `https://aws.amazon.com/tags` claim;
- **source identity**, the responsible human (`cust.<id>` or `emp.<oid>`),
  from the `https://aws.amazon.com/source_identity` claim; it persists
  across role chaining and is in every CloudTrail event;
- the **trusted identity propagation** identity, so Lake Formation
  authorizes the human.

For employee agents the `Tenant` and `Region` values are the employee's own
Entra attributes, the same as in their Identity Center sessions. The
data-access roles' trust policies require these tags and a source identity.
See [docs/roles.md](../docs/roles.md) section 6a.

## 6. Caveats

- These steps were written from the AWS IAM Identity Center user guide
  ("Attributes for access control" and "Configure SAML and SCIM with
  Microsoft Entra ID"). The Entra claim source names
  (`user.extensionattribute1` to `3`) should be checked in your Entra
  tenant before use.
- If a later decision maps attributes in Identity Center instead (from
  SCIM-synced attributes), remove the matching Entra claims: the Identity
  Center mapping would silently override them.
