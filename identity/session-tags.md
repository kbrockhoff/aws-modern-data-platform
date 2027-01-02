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
  tenant's Athena workgroup, its query results location, its Unified Studio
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

Add conditions to each tenant permission set. Example for the Athena
workgroup and its results location:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "UseOwnTenantWorkgroup",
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
          "aws:ResourceTag/Tenant": "${aws:PrincipalTag/Tenant}"
        }
      }
    },
    {
      "Sid": "DenyWithoutTenantTag",
      "Effect": "Deny",
      "Action": "*",
      "Resource": "*",
      "Condition": {
        "Null": { "aws:PrincipalTag/Tenant": "true" }
      }
    }
  ]
}
```

The second statement denies everything to a session that arrives without a
`Tenant` tag, so a broken claim configuration fails closed.

For regional analysts, add `"aws:ResourceTag/Region":
"${aws:PrincipalTag/Region}"` where a resource is regional, and allow
`Region = all` only for non-regional personas.

## 4. Verification

1. Sign in as each synthetic user and check, in CloudTrail, that the
   `AssumeRoleWithSAML` event for the session carries the expected
   `principalTags`.
2. As `c360.analyst.us`, starting a query in another tenant's workgroup is
   denied.
3. Temporarily clear a test user's `extensionAttribute1`: every action is
   denied by `DenyWithoutTenantTag`.
4. The access-review export (docs/roles.md section 9) includes each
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
