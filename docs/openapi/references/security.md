# Security in OpenAPI

Two pieces: **Security Scheme Objects** in `components.securitySchemes` declare *what mechanisms exist*, and **Security Requirement Objects** in `security` (root or operation) declare *which apply where*.

## Security Scheme Object

| Field | Applies to | Notes |
|---|---|---|
| `type` | all | **Required.** `apiKey`, `http`, `mutualTLS` **[3.1]**, `oauth2`, `openIdConnect`. |
| `description` | all | CommonMark. |
| `deprecated` | all | **[3.2]** Mark a scheme as being phased out. |
| `name` | `apiKey` | **Required.** The header/query/cookie name. |
| `in` | `apiKey` | **Required.** `query`, `header`, or `cookie`. |
| `scheme` | `http` | **Required.** An RFC 7235 auth scheme, lowercase: `basic`, `bearer`, `digest`, `negotiate`. |
| `bearerFormat` | `http` + `bearer` | Hint only, e.g. `JWT`. No validation meaning. |
| `flows` | `oauth2` | **Required.** OAuth Flows Object. |
| `openIdConnectUrl` | `openIdConnect` | **Required.** The OIDC discovery document URL. |
| `oauth2MetadataUrl` | `oauth2` | **[3.2]** RFC 8414 authorization server metadata URL, so tooling can discover endpoints. |

```yaml
components:
  securitySchemes:
    bearerAuth:
      type: http
      scheme: bearer
      bearerFormat: JWT
    apiKeyAuth:
      type: apiKey
      in: header
      name: X-API-Key
    basicAuth:
      type: http
      scheme: basic
    mtls:
      type: mutualTLS          # [3.1]
    oidc:
      type: openIdConnect
      openIdConnectUrl: https://auth.example.com/.well-known/openid-configuration
```

`type: http, scheme: bearer` is the correct way to describe a JWT-in-`Authorization` API. Describing it as `type: apiKey, in: header, name: Authorization` is a frequent mistake — it works, but tooling then doesn't know it's a bearer token and generated clients won't handle it as one.

## OAuth Flows Object

Fields: `implicit`, `password`, `clientCredentials`, `authorizationCode`, `deviceAuthorization` **[3.2]**.

**OAuth Flow Object** fields by flow:

| Field | implicit | password | clientCredentials | authorizationCode | deviceAuthorization **[3.2]** |
|---|---|---|---|---|---|
| `authorizationUrl` | req | — | — | req | — |
| `tokenUrl` | — | req | req | req | req |
| `deviceAuthorizationUrl` | — | — | — | — | req |
| `refreshUrl` | opt | opt | opt | opt | opt |
| `scopes` | **req** | **req** | **req** | **req** | **req** |

`scopes` is required on every flow — it may be an empty object `{}` but it must be present. Omitting it is one of the most common validation failures in real documents.

```yaml
oauth2:
  type: oauth2
  oauth2MetadataUrl: https://auth.example.com/.well-known/oauth-authorization-server   # [3.2]
  flows:
    authorizationCode:
      authorizationUrl: https://auth.example.com/authorize
      tokenUrl: https://auth.example.com/token
      refreshUrl: https://auth.example.com/token
      scopes:
        read:pets: Read pets
        write:pets: Modify pets
    deviceAuthorization:                                                                # [3.2]
      deviceAuthorizationUrl: https://auth.example.com/device
      tokenUrl: https://auth.example.com/token
      scopes:
        read:pets: Read pets
```

`deviceAuthorization` (RFC 8628) is for clients that can't host a browser redirect: CLIs, smart TVs, kiosks, IoT. Before 3.2 there was no way to describe it and people faked it with `clientCredentials` or an extension.

Prefer `authorizationCode` with PKCE for user-facing clients. `implicit` and `password` are discouraged by current OAuth security BCP; if a user is writing a new spec with them, say so once and move on.

## Security Requirement Object

A map of scheme name → array of scopes. The scopes array must be empty for non-OAuth2/OIDC schemes.

**The semantics are the thing people get wrong:**

```yaml
# OR — either bearerAuth alone, or apiKeyAuth alone
security:
  - bearerAuth: []
  - apiKeyAuth: []

# AND — both required on every request
security:
  - bearerAuth: []
    apiKeyAuth: []

# OAuth2 with required scopes
security:
  - oauth2: [read:pets, write:pets]

# Optional — anonymous access allowed, or bearerAuth
security:
  - {}
  - bearerAuth: []
```

Entries in the array are alternatives (OR). Keys *within* one entry are all required (AND).

**`security: []` and `security: [{}]` are different.** An empty array on an operation removes all security — the endpoint is public. An array containing an empty object makes security *optional*: the endpoint accepts both authenticated and anonymous requests. Confusing them changes who can call your API, and no validator will catch it.

## Inheritance

Root `security` is the default. An operation's `security` **replaces** it entirely — there is no merging.

```yaml
security:
  - bearerAuth: []          # default for everything

paths:
  /health:
    get:
      security: []           # public
  /admin/users:
    get:
      security:
        - oauth2: [admin]    # replaces bearerAuth, does not add to it
```

To open a single endpoint, `security: []` on that operation. To add a requirement rather than replace one, you must restate the inherited scheme.

## Scopes

Scopes in a Security Requirement must be **declared in the referenced scheme's flow `scopes` map**. Referencing an undeclared scope is invalid and is a good linter rule.

Non-OAuth schemes take an empty array. **[3.1]** clarified that scope-like strings may be used with `openIdConnect` schemes; there's a worked `non-oauth-scopes` example on learn.openapis.org.

## Security filtering

An OpenAPI document may legitimately omit endpoints a given consumer isn't allowed to see (`paths: {}` is valid). Don't treat a sparse document as necessarily broken — ask whether it's filtered.

The flip side matters more: **an OpenAPI document is a map of your attack surface.** Undocumented internal endpoints, verbose error schemas revealing internals, and example values containing real tokens are all real leaks. Check examples for credentials whenever you review a spec.

## Review checklist

- Every scheme named in a `security` requirement exists in `components.securitySchemes`.
- Every OAuth scope used is declared in the flow's `scopes`.
- Every OAuth flow has a `scopes` key, even if empty.
- Root `security` exists — or, if not, every operation declares its own.
- Endpoints intended to be public have `security: []`, not a missing `security`.
- No `security: [{}]` where `security: []` was meant, and vice versa.
- JWT APIs use `type: http, scheme: bearer`, not `apiKey` on `Authorization`.
- 401 (and 403 where relevant) responses are documented on secured operations.
- No credentials, real tokens, or internal hostnames in `examples`, `description`, or `servers`.
- `implicit` / `password` flows flagged for review against current OAuth BCP.
