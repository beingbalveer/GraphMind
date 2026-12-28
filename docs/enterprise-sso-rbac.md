# Enterprise SSO and Role-Based Access Control

## Role matrix

Roles are canonicalized from least to most privileged. Legacy `owner` membership rows are
treated as `admin`. Unknown/legacy role strings are normalized to `viewer` on read and by the
additive migration.

| Permission | Viewer | Contributor | Editor | Admin (incl. owner) |
| --- | --- | --- | --- | --- |
| `workspace.read` — workspace, graph, chats, files, roadmap reads | Yes | Yes | Yes | Yes |
| `content.contribute` — chat turns, node creation, own topic sessions/progress/practice/self-assessment/teach-back | No | Yes | Yes | Yes |
| `content.edit` — workspace rename/viewport, chat/node edits and deletes, canvas layout, file upload/delete, flashcards, concepts, curator adopt, roadmap revisions/restores/copies/refinements | No | No | Yes | Yes |
| `workspace.admin` — delete workspace, members/roles, branch overrides, SSO configuration | No | No | No | Yes |

Non-members receive `404` for workspace-scoped routes (existence is not disclosed). Members
without the required permission receive `403`.

### Branch overrides

`PUT/DELETE /api/v1/workspaces/{workspace_id}/members/{member_id}/branches/{branch_id}` stores
an optional `viewer`/`contributor`/`editor` role for an existing member on a node subtree.
The nearest override on an ancestor chain applies to `content.contribute` and `content.edit`
inside that subtree only. Overrides:

- can never grant `workspace.admin` or widen workspace membership/read access;
- are ignored for workspace admins (admin access is not downgraded per branch);
- must reference a branch node in the same workspace and are removed with the node;
- are removed when the member is removed.

### Management API

- `GET /api/v1/workspaces/{workspace_id}/access` — current user role, permissions, branch overrides.
- `GET/POST /api/v1/workspaces/{workspace_id}/members` — list/add existing accounts only.
- `PATCH/DELETE /api/v1/workspaces/{workspace_id}/members/{member_id}` — change role/remove.
  The workspace owner cannot be demoted/removed, and the last-admin invariant is enforced.
- `PUT/DELETE /api/v1/workspaces/{workspace_id}/members/{member_id}/branches/{branch_id}`.
- `GET/POST /api/v1/workspaces/{workspace_id}/sso/providers`
- `GET/PATCH/DELETE /api/v1/workspaces/{workspace_id}/sso/providers/{provider_id}`

All member/branch/SSO administration endpoints require `workspace.admin`.

## Single sign-on (OIDC / SAML 2.0)

### Admin configuration fields

Each workspace configures one or more providers bound to globally unique normalized email
domains. The settings UI is under **Settings → Access** for workspace admins.

OIDC fields:

- `issuer`, `authorizationEndpoint`, `tokenEndpoint`, `jwksUri`
- `clientId`, write-only `clientSecret` (`hasClientSecret` is returned; blank updates preserve
  the stored secret; the secret is never returned or logged)
- `scopes` (default `openid email profile`)
- claim mapping: `emailClaim`, `nameClaim`, `groupsClaim`, `emailVerifiedClaim`
- `allowedDomains`, `defaultRole` (`viewer`/`contributor`/`editor`), `groupRoleMap`

SAML 2.0 fields:

- `ssoUrl` (IdP SSO endpoint), `entityId` (IdP entity ID), optional `spEntityId` (defaults to
  the callback URL), `certificate` (X.509 IdP signing certificate, PEM or base64 DER)
- attribute mapping: `emailAttribute`/`emailClaim`, `nameAttribute`/`nameClaim`,
  `groupsAttribute`/`groupsClaim`
- `allowedDomains`, `defaultRole`, `groupRoleMap`

Group role mapping values and default roles cannot be `admin`. Admin is never auto-assigned by
SSO.

### Callback URLs

The server builds the callback URL per provider as:

```
{SSO_CALLBACK_BASE_URL or FRONTEND_URL}/api/v1/auth/sso/{provider_id}/callback
```

Set `SSO_CALLBACK_BASE_URL` when the API is reached through a different public origin than the
frontend. The provider response returns the exact `callbackUrl` to enter in the IdP.

### IdP examples

- **Google Workspace (OIDC):** issuer `https://accounts.google.com`, authorization endpoint
  `https://accounts.google.com/o/oauth2/v2/auth`, token endpoint `https://oauth2.googleapis.com/token`,
  JWKS `https://www.googleapis.com/oauth2/v3/certs`, claim `email_verified` (true).
- **Okta (OIDC):** issuer `https://{org}.okta.com/oauth2/default`, endpoints and JWKS from
  `/.well-known/openid-configuration`, `groups` claim mapped to workspace roles.
- **Microsoft Entra ID (OIDC):** issuer
  `https://login.microsoftonline.com/{tenantId}/v2.0`, authorization/token endpoints under
  `/oauth2/v2.0/authorize` and `/oauth2/v2.0/token`, JWKS under
  `https://login.microsoftonline.com/{tenantId}/discovery/v2.0/keys`, optional `groups` claim.
- **SAML 2.0 (Okta / Entra / Google):** copy the IdP SSO URL, IdP entity ID, and signing
  certificate into the provider form; set the IdP Audience/SP entity ID to the provider's
  `spEntityId` (default: callback URL), and ACS URL to `callbackUrl`. Map `email`,
  `displayName`, and optionally `groups` attributes.

### Sign-in flow

1. The login page sends the entered work email to
   `GET /api/v1/auth/sso/discover?email=...` and only receives enabled provider metadata
   (`providerId`, `name`, `protocol`, `startUrl`).
2. `GET /api/v1/auth/sso/{provider_id}/start?next=...` validates `next` to a relative/same-origin
   path, creates a single-use expiring flow row, and:
   - OIDC: redirects to the IdP authorization endpoint with state, nonce, and PKCE S256.
   - SAML: returns an auto-submitting POST form to the IdP SSO URL with `SAMLRequest` and
     `RelayState`.
3. Callback:
   - OIDC: `GET /api/v1/auth/sso/{provider_id}/callback` locks and consumes the single-use
     state, exchanges the code with the PKCE verifier, fetches JWKS through the injectable HTTP
     client, validates signature/algorithm/issuer/audience/expiry/nonce, requires a verified
     email in an allowed domain, rejects replayed `jti` (or token hash), then JIT-provisions or
     links the user and sets the normal auth cookies.
   - SAML: `POST /api/v1/auth/sso/{provider_id}/callback` consumes the RelayState flow, rejects
     DTD/entities, requires exactly one signed assertion (or signed Response covering it),
     verifies the XML-DSig digest/signature against the configured certificate, checks
     status/issuer/destination/recipient/audience/NotBefore/NotOnOrAfter/InResponseTo, and
     rejects replayed assertion IDs via a unique constraint.
4. Successful callbacks redirect only to the server-validated return path and establish the
   same HttpOnly `access_token`/`refresh_token` cookies as email/Google login.

### JIT provisioning and role mapping

- An existing `sso_identities` link resolves the user directly.
- Otherwise an existing account with the same verified email is linked without changing its
  password or existing workspace role.
- Missing users are created without a password, receive a personal workspace, and receive a
  membership in the provider's workspace only if none exists. Membership role is the highest
  mapped group role (by privilege) or the provider default; admin is clamped/never assigned.
- Existing manual workspace membership roles are preserved on subsequent SSO logins.

### Security notes and limitations

- Flows expire after `SSO_STATE_TTL_SECONDS` (default 600s) and are consumed under a row lock.
- Redirect/return URLs reject protocol-relative, external-origin, backslash, encoded-backslash,
  and control-character inputs; invalid values fall back to `/`.
- Logs include only provider/user IDs and failure reason codes, never secrets, tokens, codes, or
  raw assertions.
- SAML XML-DSig canonicalization implements a deterministic exclusive-canonicalization subset
  that matches the project's fixtures; IdPs using other canonicalization profiles (for example
  C14N 1.1 with comments or namespace reshuffling) may be rejected. XML encryption, signed
  AuthnRequests, IdP-initiated SAML, and automatic IdP metadata fetching are not implemented.
- OIDC requires a verified email claim for linking/JIT provisioning.
- OIDC `clientSecret` is stored write-only in the database (not CMEK-encrypted; CMEK/audit
  logging are tracked separately in BD-127). No external network calls are made by tests; the
  HTTP transport and JWKS/certificates are injected deterministically.
- SCIM provisioning and email invitations are out of scope; member addition requires an
  existing account or JIT SSO login.
