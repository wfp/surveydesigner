# Design: OAuth2 Authentication for the Exposed Survey Designer API

**Status:** Draft proposed architecture for review. This is a design proposal, not an
implementation or approval. Inspiration: WFP Survey Designer issue
[#186](https://github.com/wfp/surveydesigner/issues/186).

This document describes how to authenticate the **exposed** Survey Designer (SD) API using
OAuth2, replacing the permanent gateway-to-SD API token with **short-lived, least-privilege
OAuth2 service authentication** issued by the configured Keycloak/CIAM identity provider.

## Design principle: gateway-agnostic

The SD API is an **OAuth2 resource server**. It validates a Keycloak-issued, SD-audience access
token on every request and makes **no assumption about who the caller is or how the request
arrived**. The same validation and authorization apply whether the caller:

- reaches SD **directly** with its own OAuth2 `client_credentials` token, **or**
- reaches SD **via the WFP API Gateway**, which obtains a token and forwards it.

```
Consumer A ─ direct ───────────────┐
                                    ├──▶ Survey Designer API  (verifies same Keycloak OAuth2)
Consumer B ─ via WFP API Gateway ──┘
```

The API Gateway is therefore **one possible consumer, not a required intermediary and not part of
the trust decision**. SD trusts the **token** (issuer + SD audience + signature + scope/role +
local service/org grant), never the network path, the caller's IP, or forwarded identity headers.

### Token transport header (avoiding the gateway's `Authorization`)

The WFP API Gateway **already uses the standard `Authorization: Bearer` header** for its own
credential/pass-through. To avoid a collision, SD reads the Keycloak OAuth2 token from a
**dedicated, configurable header** — default **`X-SD-Authorization`** — and **falls back** to the
standard `Authorization: Bearer` header when the dedicated one is absent. This keeps the design
gateway-agnostic:

- **Behind the gateway:** the gateway keeps its own value in `Authorization` and forwards the
  Keycloak token in `X-SD-Authorization: Bearer <token>`. SD reads `X-SD-Authorization`.
- **Direct consumer:** may send the token in `X-SD-Authorization` **or** the standard
  `Authorization: Bearer`. SD accepts either.

```mermaid
flowchart LR
    C[Consumer] -->|Authorization: Bearer caller-token| G[WFP API Gateway]
    G -->|Authorization: gateway credential<br/>plus X-SD-Authorization: Bearer Keycloak-token| SD[SD API]
    D[Direct consumer] -->|X-SD-Authorization or Authorization<br/>Bearer Keycloak-token| SD
    SD --> R[Read OIDC_BEARER_HEADER,<br/>fallback Authorization]
    R --> V[Validate Keycloak JWT]
```

- The header name is set by **`OIDC_BEARER_HEADER`** (Django `request.META` key). Header
  `X-SD-Authorization` maps to `HTTP_X_SD_AUTHORIZATION`; the default `HTTP_AUTHORIZATION` means
  "standard `Authorization` only".
- Both carry the same **`Bearer <token>`** format; only the header name changes.
- Precedent in this repo: the E2E login view already reads a custom header
  (`X-E2E-Auth-Token` in `core/auth/views.py`) to avoid the `Authorization` collision.
- **CORS:** if any **browser-based** direct consumer uses `X-SD-Authorization`, add it to
  `CORS_ALLOW_HEADERS` in `settings.py` (which already lists `survey-designer-organizations`,
  `x-csrftoken`). Server-to-server callers (gateway, scripts) do not need this.

The work is split into two activity tracks:

1. **Infrastructure — Keycloak / CIAM** (issuer, SD-audience client(s), client_credentials, rotation).
2. **Backend — Django / DRF** (token validation, service/org authorization, fail-closed, migration, tests).

> This targets the **exposed API only**. It must **not** change the existing UI session / OIDC
> browser behavior (`core/auth/views.py`, `OIDCAuthenticationBackend`).

---

## Scope and current boundary

- **Boundary to document:** every externally reachable survey route, reachable **directly or via
  the gateway**. The external route is reported as `/v1/surveys`, while the repository Django route
  is `/api/surveys/`. This mapping (and any alternate routes) **must be reconciled with the gateway
  owner** so no legacy route silently bypasses the new policy.
- **Current repository evidence (not approval of this proposal):**
  - DRF is configured with session / basic / token auth only; the Bearer path
    (`oidc_auth.authentication.BearerTokenAuthentication`) is **commented out** in
    `settings.py → REST_FRAMEWORK`.
  - Survey views are protected by DRF permissions (`core.permissions.SDModelPermissions`) and
    authenticated access.
  - The stubbed `OIDC_AUTH` block references `drf-oidc-auth`, which is **not installed**
    (absent from `pyproject.toml` / `poetry.lock`), and
    `OIDC_RESOLVE_USER_FUNCTION → survey_designer.apps.accounts.authentication.get_user_by_id`
    points to a module that **does not exist**.
- **Out of scope:** SD data ingestion, outbound third-party APIs, and any UI auth change.

```mermaid
graph LR
    subgraph Today["Today: permanent gateway token"]
        G1[WFP API Gateway] -->|permanent static token or Basic| DRF1[SD API]
    end

    subgraph Target["Target: gateway-agnostic OAuth2"]
        D[Direct consumer] -->|client_credentials| KC[Keycloak/CIAM]
        G2[WFP API Gateway] -->|client_credentials| KC
        KC -->|short-lived SD-audience token| D
        KC -->|short-lived SD-audience token| G2
        D -->|Authorization: Bearer| DRF2[SD API]
        G2 -->|Authorization: Bearer| DRF2
        DRF2 -->|verify JWT via cached JWKS| KC
    end
```

---

## Proposed OAuth2 flow (end to end, any caller)

```mermaid
flowchart LR
    C[Any OAuth2 consumer<br/>direct or gateway] -->|client_credentials over HTTPS| K[Configured Keycloak or CIAM]
    K -->|short-lived SD-audience access token| C
    C -->|Authorization: Bearer access token| SD[Survey Designer API]
    SD --> V[Validate JWT and trusted issuer]
    V --> P[Check scope/role and local service/org grant]
    P -->|authorized| R[Permitted survey response]
    R -->|success| C
    V -->|invalid or unverifiable| E401[401 authentication failure]
    E401 -->|failure| C
    P -->|not permitted| E403[403 permission failure]
    E403 -->|failure| C
```

Each consumer (a direct client **or** the gateway on behalf of callers) obtains a token from the
configured Keycloak/CIAM with **client credentials** and caches it until a review-defined
near-expiry threshold, then obtains a new one. **No refresh token is assumed**; lifetime and clock
skew remain policy decisions. Each client holds only the agreed service permissions. Prefer
**private-key (JWT) client authentication** where supported; otherwise store and rotate the secret
in an approved secret store. Use HTTPS; log request/identity correlation IDs and outcomes,
**never tokens, secrets, or authorization headers**.

> When the gateway is the consumer, it authenticates and authorizes its end callers independently;
> SD must **not** trust arbitrary forwarded user or organization headers. SD's trust decision is
> identical in both the direct and gateway cases.
>
> Terminology: the bearer presented to SD is an **OAuth2 access token**, not an ID token.
> `surveys:read` used throughout is **illustrative only**.

---

## Track 1 — Infrastructure: Keycloak/CIAM

Owned by the identity (CIAM/Keycloak) owner. Produces the configurable values the backend consumes;
**no deployment values are hard-coded** in this design. The same issuer/audience serve direct
consumers and the gateway alike.

### 1.1 Activity overview

```mermaid
flowchart TD
    A[Start] --> B[Confirm client_credentials capability + config owner]
    B --> C[Register SD-audience service clients]
    C --> C2{Identity model}
    C2 -->|per consumer| C3[One client per direct consumer + gateway]
    C2 -->|shared gateway| C4[One constrained gateway client]
    C3 --> D[Define SD audience + allowed algorithms RS256]
    C4 --> D
    D --> E[Agree scope/role e.g. illustrative surveys:read]
    E --> F[Prefer private-key client auth; else secret in approved store]
    F --> H[Define key/secret rotation ownership]
    H --> I[Publish issuer, token endpoint, JWKS, well-known]
    I --> J[Map every exposed route incl. /v1/surveys to /api/surveys/]
    J --> K[Hand off configurable values to Backend track]
```

### 1.2 Configurable parameters (no hard-coded deployment values)

| Parameter | Meaning | Repository mapping |
|---|---|---|
| Issuer | Trusted token issuer URL (same for all consumers) | derived from `OIDC_CONFIGURATION_ENDPOINT` / realm |
| Token endpoint | Where each consumer requests `client_credentials` tokens | `OIDC_TOKEN_ENDPOINT` |
| JWKS source | Signing keys for verification | `OIDC_JWKS_ENDPOINT` |
| SD audience | Audience the token must target | new setting (e.g. `OIDC_API_AUDIENCE`) |
| Allowed algorithms | Signature allow-list (e.g. `RS256`) | new setting (e.g. `OIDC_ALLOWED_ALGS`) |
| Scopes / roles | e.g. illustrative `surveys:read` | Keycloak client scope / role mapper |
| Client identity | `client_id` (+ secret or private key) per consumer | `OIDC_CLIENT_ID` / `OIDC_CLIENT_SECRET` |

### 1.3 Service client configuration detail

The realm can host **multiple service clients** that all target the same **SD audience**: one per
direct consumer plus one for the gateway, or a single shared client. SD does not care which — it
validates the audience and resolves the service identity from the token's subject.

| Setting | Value / policy |
|---|---|
| Client type | Confidential, **Service Accounts enabled** (client_credentials) |
| Standard flow (Auth Code) | Disabled (these are not browser clients) |
| Client authentication | **Prefer private-key (signed JWT) assertion**; else client secret in approved store |
| Audience | Token `aud` must carry the configured **SD audience** (audience mapper or client scope) |
| Signature algorithm | RS256 (allow-listed); unknown/other algorithms rejected |
| Scope/role | Agreed scope/role (illustrative `surveys:read`) mapped into the access token |
| Rotation | Named owner for key/secret rotation; rotation does not require SD redeploy |

> **Identity model decision (before rollout):** the recommended default is **one dedicated client
> per consumer** (each gets least-privilege scopes and independent revocation/rotation). A single
> constrained gateway identity is allowed only where a shared gateway is the sole caller. **Never
> share the UI client's secret**, and never reuse one consumer's client for another. Each identity
> has explicitly agreed allowed surveys/permissions. SD never returns cross-organization records
> regardless of identity model. See **Consumer onboarding: one Keycloak client per consumer**.

### 1.4 Token issuance sequence (client_credentials, any consumer)

```mermaid
sequenceDiagram
    autonumber
    participant C as Consumer (direct client or gateway)
    participant K as Keycloak/CIAM (configured issuer)

    C->>K: POST token endpoint<br/>grant_type=client_credentials<br/>client auth: private-key JWT or secret
    K->>K: Authenticate client + resolve service account
    K->>K: Issue short-lived access_token RS256<br/>aud = SD audience, scope/role, sub
    K-->>C: 200 access_token, expires_in, token_type Bearer
    Note over C: Cache until near-expiry threshold,<br/>then re-request. No refresh token assumed.
```

### 1.5 Infrastructure task checklist

- [ ] Confirm each consumer (direct clients and gateway) can perform `client_credentials`; name owners.
- [ ] Map **every exposed route**; reconcile reported `/v1/surveys` with Django `/api/surveys/`; flag alternates.
- [ ] Register SD-audience service client(s); prefer private-key client auth, else approved secret store.
- [ ] Configure **SD audience** and **allowed algorithms (RS256)** — identical for all consumers.
- [ ] Agree scope/role (illustrative `surveys:read`) and the identity model (per-consumer vs shared gateway).
- [ ] Publish issuer, token endpoint, JWKS, and `.well-known/openid-configuration`; confirm backend reachability.
- [ ] Record all configurable values for the Backend track; no deployment value hard-coded.

---

## Track 2 — Backend: Django / DRF (OAuth2 resource server)

Owned by the backend team. Consumes Track 1 values and adds config-gated Bearer validation plus a
local **service/organization authorization** model, reusing existing `authlib` JWKS verification.
The logic is path-agnostic: it never inspects whether the request came from the gateway.

### 2.1 Activity overview

```mermaid
flowchart TD
    A[Start] --> B[Add KeycloakBearerAuthentication<br/>core/auth/authentication.py]
    B --> C[Allow-list alg; verify signature via cached JWKS]
    C --> D[Validate issuer, SD audience, exp, nbf-if-present + skew]
    D --> E[Resolve service identity:<br/>issuer + stable subject key]
    E --> F[Local authorization:<br/>service active + org grant + scope/role]
    F --> G[Fail-closed: 401 unverifiable; 403 unauthorized;<br/>filtered-or-404 cross-org]
    G --> H[JWKS cache + rotation overlap; outage policy]
    H --> I[Config toggle ENABLE_API_BEARER_AUTH + settings]
    I --> J[Clean up stale drf-oidc-auth stub]
    J --> K[Audit: request IDs, redaction, token-free logs, alerting]
    K --> L[Migration: inventory, staging, bounded dual-support, revoke legacy]
    L --> M[Tests + verify build/pytest/manual]
```

### 2.2 Request/validation sequence (identical for direct and gateway callers)

```mermaid
sequenceDiagram
    autonumber
    participant C as Consumer (direct or gateway)
    participant S as Survey Designer API
    participant Cache as Django cache Redis
    participant K as Keycloak/CIAM JWKS

    C->>S: Request with Authorization Bearer access_token
    S->>S: Parse bearer and reject malformed header
    S->>Cache: get cached JWKS
    alt JWKS cache miss or rotation
        S->>K: GET JWKS
        K-->>S: key set
        S->>Cache: store JWKS with TTL and rotation overlap
    end
    S->>S: Verify allowed alg and signature
    S->>S: Validate issuer, SD audience, exp, nbf-if-present plus skew
    alt Invalid or unverifiable token
        S-->>C: 401 fail closed, never fall back to legacy credential
    else Valid token
        S->>S: Resolve service identity as issuer plus stable subject
        S->>S: Check service active, scope/role, org grant
        alt Permitted
            S-->>C: 2xx with same-org records only
        else Missing permission
            S-->>C: 403
        else Cross-organization record
            S-->>C: Agreed filtered result or 404, never exposed
        end
    end
```

### 2.3 Token validation and authorization (policy)

- **Path-agnostic trust:** SD authorizes on the **token only**. It does not inspect source IP,
  network path, or forwarded identity headers. A direct consumer and a gateway-forwarded request
  carrying equivalent tokens receive identical treatment.
- **Signature & claims:** SD **allow-lists the signing algorithm**, verifies the signature with
  locally **cached JWKS**, validates the configured **issuer** and **SD audience**, requires `exp`,
  and validates `nbf` when present, using agreed **clock-skew** rules. Unknown keys, malformed or
  unverifiable tokens, and unsafe refresh failures **fail closed**.
- **JWKS rotation:** refresh supports normal rotation **overlap**. A valid JWT is accepted until
  expiry unless an active local mapping disables the service.
- **Issuer outage:** a valid token with trusted **cached** keys may be accepted until expiry, but a
  new token **cannot** be safely issued during the outage.
- **Authorization order:** check scopes/roles first, then **local service and organization
  permissions**. Key the service identity by **issuer + stable subject** (or a documented stable
  client claim). **Never auto-provision** arbitrary service users or grants from a token.
- **Error semantics:** invalid/unverifiable authentication → **401**; authenticated identity
  without endpoint permission → **403**; cross-organization records follow the agreed
  **filter-or-404** isolation policy and are **never exposed**.
- **Access vs ID token:** the bearer is an **access token**, not an ID token.

### 2.4 Proposed logical authorization model

Conceptual model for review — **not** a required migration or a claim about current tables. Reuse
suitable existing models where possible. Keycloak/CIAM registration is external; **no access-token
storage table** is proposed. Each grant has one permission, with a uniqueness rule on
`identity + organization + permission`. The model is the same whether a `SERVICE_IDENTITY` belongs
to a direct consumer or the gateway.

```mermaid
erDiagram
    TRUSTED_ISSUER ||--o{ SERVICE_IDENTITY : issues
    SERVICE_IDENTITY ||--o{ ORG_ACCESS_GRANT : has
    ORGANIZATION ||--o{ ORG_ACCESS_GRANT : receives
    PERMISSION ||--o{ ORG_ACCESS_GRANT : authorizes
    TRUSTED_ISSUER {
        string issuer_url PK
        string audience
        string allowed_algorithms
    }
    SERVICE_IDENTITY {
        string identity_key PK "issuer plus stable subject"
        boolean active
    }
    ORG_ACCESS_GRANT {
        string identity_key FK
        string organization_id FK
        string permission_name FK
        boolean active
    }
    ORGANIZATION { string organization_id PK }
    PERMISSION { string permission_name PK "illustrative surveys:read" }
```

### 2.5 Implementation detail

#### Task B1 — Authentication class

Create `survey_designer/apps/core/auth/authentication.py`. The class validates the token and
resolves a **service identity** (it does **not** auto-provision users); local authorization is
applied separately. It is identical for direct and gateway callers.

```python
import requests
from authlib.jose import JsonWebKey, jwt
from authlib.jose.errors import JoseError
from django.conf import settings
from django.core.cache import cache
from rest_framework import authentication, exceptions

JWKS_CACHE_KEY = "sd_api_jwks"
JWKS_CACHE_TTL = 24 * 60 * 60  # seconds; supports rotation overlap


class KeycloakBearerAuthentication(authentication.BaseAuthentication):
    """Validate a short-lived SD-audience OAuth2 access token (client_credentials).

    Gateway-agnostic: trusts the token only, never the network path or
    forwarded identity headers.
    """

    keyword = "Bearer"

    def _get_jwks(self):
        jwks = cache.get(JWKS_CACHE_KEY)
        if jwks is None:
            resp = requests.get(settings.OIDC_JWKS_ENDPOINT, timeout=5)
            resp.raise_for_status()
            jwks = resp.json()
            cache.set(JWKS_CACHE_KEY, jwks, JWKS_CACHE_TTL)
        return JsonWebKey.import_key_set(jwks)

    def _get_bearer_token(self, request):
        """Read the token from the configurable primary header, falling back to
        the standard Authorization header.

        Behind the WFP API Gateway the gateway already uses Authorization for its
        own credential, so SD reads a dedicated header (default X-SD-Authorization,
        i.e. META key HTTP_X_SD_AUTHORIZATION). Direct consumers may instead send
        the token in the standard Authorization header; the fallback keeps the
        design gateway-agnostic.
        """
        primary = request.META.get(settings.OIDC_BEARER_HEADER, "")
        if not primary and settings.OIDC_BEARER_HEADER != "HTTP_AUTHORIZATION":
            primary = request.META.get("HTTP_AUTHORIZATION", "")

        parts = primary.split()
        if not parts or parts[0].lower() != self.keyword.lower():
            return None  # not a bearer request; other auth classes may apply
        if len(parts) != 2:
            raise exceptions.AuthenticationFailed("Invalid bearer header.")
        return parts[1]

    @property
    def claims_options(self):
        # Fail closed: enforce issuer and SD audience from configuration.
        return {
            "iss": {"essential": True, "values": [settings.OIDC_ISSUER]},
            "aud": {"essential": True, "values": [settings.OIDC_API_AUDIENCE]},
            "exp": {"essential": True},
        }

    def authenticate(self, request):
        token = self._get_bearer_token(request)
        if token is None:
            return None  # no bearer in either header; other auth classes may apply

        try:
            claims = jwt.decode(
                token,
                key=self._get_jwks(),
                claims_options=self.claims_options,
            )
            # Enforce allowed algorithms (allow-list) and time claims (exp/nbf + skew).
            alg = claims.header.get("alg")
            if alg not in settings.OIDC_ALLOWED_ALGS:
                raise exceptions.AuthenticationFailed("Disallowed algorithm.")
            claims.validate(leeway=settings.OIDC_CLOCK_SKEW_SECONDS)
        except (JoseError, requests.RequestException) as exc:
            # Fail closed; never fall back to a legacy/static credential.
            raise exceptions.AuthenticationFailed(f"Invalid token: {exc}")

        service = self._resolve_service_identity(claims)
        # Return the resolved service as the "user"; org/scope checks happen in permissions.
        request.sd_token_claims = claims
        return (service, token)

    def _resolve_service_identity(self, claims):
        identity_key = f"{claims['iss']}|{claims['sub']}"
        service = _lookup_active_service_identity(identity_key)  # no auto-provision
        if service is None:
            raise exceptions.AuthenticationFailed("Unknown or inactive service identity.")
        return service

    def authenticate_header(self, request):
        return self.keyword
```

> `_lookup_active_service_identity` resolves the conceptual `SERVICE_IDENTITY` by
> `issuer + stable subject`. Do **not** create identities or grants from token contents.
> Scope/role and `ORG_ACCESS_GRANT` checks are enforced by the permission layer (reuse/extend
> `core.permissions.SDModelPermissions`), applying the agreed filter-or-404 isolation policy.

New settings referenced above (configurable, no deployment values hard-coded):
`OIDC_ISSUER`, `OIDC_API_AUDIENCE`, `OIDC_ALLOWED_ALGS` (e.g. `["RS256"]`),
`OIDC_CLOCK_SKEW_SECONDS`, `OIDC_BEARER_HEADER`.

#### Task B2 — Settings toggle

```python
ENABLE_API_BEARER_AUTH = environ.get("ENABLE_API_BEARER_AUTH", "False").lower() == "true"

# Which request header carries the Keycloak token (Django request.META key).
# Default "HTTP_AUTHORIZATION" = standard Authorization. Behind the WFP API Gateway,
# set "HTTP_X_SD_AUTHORIZATION" (header X-SD-Authorization) to avoid colliding with
# the gateway's own Authorization header. The auth class falls back to Authorization
# when the configured header is absent, so direct consumers keep working.
OIDC_BEARER_HEADER = environ.get("OIDC_BEARER_HEADER", "HTTP_AUTHORIZATION")

_DRF_AUTH_CLASSES = [
    "rest_framework.authentication.SessionAuthentication",
    "rest_framework.authentication.BasicAuthentication",
    "rest_framework.authentication.TokenAuthentication",
]
if ENABLE_API_BEARER_AUTH:
    # Bearer first so OAuth2 tokens win on the exposed API.
    _DRF_AUTH_CLASSES.insert(0, "core.auth.authentication.KeycloakBearerAuthentication")

REST_FRAMEWORK = {
    "NON_FIELD_ERRORS_KEY": "error",
    "DEFAULT_PERMISSION_CLASSES": ("core.permissions.SDModelPermissions",),
    "DEFAULT_AUTHENTICATION_CLASSES": tuple(_DRF_AUTH_CLASSES),
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}
```

#### Task B3 — Remove the stale stub

- Remove the `OIDC_AUTH` block and the commented
  `oidc_auth.authentication.BearerTokenAuthentication` line (they reference the uninstalled
  `drf-oidc-auth` and a nonexistent resolver module). This prevents confusion with the chosen
  `authlib`-based approach.

#### Task B4 — Fail-closed, outage, and audit

- **Fail closed everywhere:** any authn/token-renewal failure returns 401/403; it must **never**
  fall back to the permanent/static credential.
- **Outage/renewal:** define renewal backoff and alerting without retry storms. During issuer
  outage, accept valid tokens with trusted cached keys until expiry; do not issue new ones.
- **Local disablement (optional):** if selected, toggling `SERVICE_IDENTITY.active = false` blocks
  immediately; otherwise already-issued JWTs are honored until expiry per policy.
- **Audit:** log request/identity correlation IDs, outcomes, and authorization decisions. Redact
  and **never log tokens, secrets, or `Authorization` headers**. HTTPS and secret isolation are
  requirements.

#### Task B5 — Environment & compose wiring

Add to `.env.sample`, `.env.local`, and the `docker-compose.yml` `environment:` list:

```dotenv
ENABLE_API_BEARER_AUTH=true
OIDC_ISSUER=<configured issuer>
OIDC_API_AUDIENCE=<SD audience>
OIDC_ALLOWED_ALGS=RS256
OIDC_CLOCK_SKEW_SECONDS=30
# Behind the WFP API Gateway (avoids the gateway's Authorization header):
OIDC_BEARER_HEADER=HTTP_X_SD_AUTHORIZATION
```

```yaml
# docker-compose.yml (x-refs: &sdconf -> environment:)
- ENABLE_API_BEARER_AUTH
- OIDC_ISSUER
- OIDC_API_AUDIENCE
- OIDC_ALLOWED_ALGS
- OIDC_CLOCK_SKEW_SECONDS
- OIDC_BEARER_HEADER
```

#### Task B6 — drf-spectacular (API docs)

Expose the Bearer security scheme in the generated OpenAPI so Swagger (`/api/docs/`) shows
"Authorize" (http/bearer, JWT) once the auth class is active. This lets **direct consumers** test
against the API interactively, independent of the gateway.

### 2.6 Migration (replace the permanent credential)

```mermaid
flowchart LR
    A[Inventory consumers direct and gateway + every exposed route] --> B[Provision least-privilege clients]
    B --> C[Prove full flow in staging direct and via gateway]
    C --> D{Bounded dual-support?<br/>explicitly configured}
    D -->|yes| E[Named owner, inventory, expiry, rollback]
    D -->|no| F[Direct cutover]
    E --> G[Enable production OAuth2]
    F --> G
    G --> H[Verify UI session/OIDC unchanged + alternate routes handled]
    H --> I[Revoke permanent credential +<br/>disable exposed Basic/static-token auth]
```

- Dual support is allowed **only when explicitly configured**, with named owner, inventory, a
  defined expiry/end date, and a rollback condition.
- Staging must prove **both** access paths (direct OAuth2 and via the gateway) with the same token
  policy.
- After staging proof and consumer verification: **revoke the permanent credential** and
  **disable exposed Basic/static-token auth** at the boundary — **without changing UI
  session/OIDC behavior**.

### 2.7 Backend task checklist

- [ ] B1: `KeycloakBearerAuthentication` — allow-listed alg, cached-JWKS signature verify,
      issuer + SD audience + `exp`/`nbf` + skew; resolve service identity by issuer + subject;
      no auto-provisioning; path-agnostic (ignores forwarded headers/IP); reads configurable
      `OIDC_BEARER_HEADER` (default `X-SD-Authorization` behind the gateway) with `Authorization` fallback.
- [ ] Local authorization: scope/role + `ORG_ACCESS_GRANT`; 401 vs 403; cross-org filter-or-404.
- [ ] B2: `ENABLE_API_BEARER_AUTH` toggle gating `DEFAULT_AUTHENTICATION_CLASSES`.
- [ ] B3: Remove stale `OIDC_AUTH` / `drf-oidc-auth` stub.
- [ ] B4: Fail-closed behavior, JWKS rotation overlap, outage policy, optional local disablement, audit/redaction.
- [ ] B5: Wire configurable settings into `.env.*` and `docker-compose.yml`.
- [ ] B6: Document Bearer security scheme in drf-spectacular (enables direct-consumer testing).
- [ ] B-migration: inventory, staging proof (direct + gateway), bounded dual-support, revoke legacy + disable Basic/static.
- [ ] Verify: build/migrations + `pytest` + manual Bearer call (both direct and gateway-style).

---

## Consumer onboarding: one Keycloak client per consumer

**Yes — create a dedicated Keycloak client for every new consumer.** Never share the Survey
Designer UI client's secret (`survey-designer-app`, used for browser login) with any API consumer,
and never reuse one consumer's client for another. One client per consumer is the required model.

### Why one client per consumer

| Concern | Shared secret (anti-pattern) | One client per consumer |
|---|---|---|
| Revocation | Disabling one caller breaks everyone | Disable/rotate a single client in isolation |
| Least privilege | All callers share one permission set | Per-consumer scopes/roles and org grants |
| Auditability | Every token looks identical | Token `azp`/`sub`/`client_id` identifies the caller |
| Rotation | Coordinated outage across all holders | Rotate one consumer without touching others |
| Secret exposure | Your UI secret leaves your control | Your secret never leaves your control |

The SD API keys its local `SERVICE_IDENTITY` on `issuer + stable subject` (§2.4). Each per-consumer
client has a distinct subject, so distinct clients map cleanly to distinct service identities and
org grants.

### Preferred: private-key (JWT) client authentication — no shared secret at all

For the strongest posture, use Keycloak's **`private_key_jwt`** client authentication. The consumer
generates its own keypair, keeps the **private** key, and gives you only the **public** key (or a
JWKS URL). No shared secret is ever created or transmitted.

```mermaid
sequenceDiagram
    autonumber
    participant Consumer
    participant Admin as Realm admin (you)
    participant KC as Keycloak (realm survey-designer)

    Note over Consumer: Generate keypair locally
    Consumer->>Admin: Send PUBLIC key or JWKS URL only
    Admin->>KC: Create client consumer-x,<br/>set auth = private_key_jwt,<br/>register public key,<br/>assign SD audience + scopes + org grant
    Admin-->>Consumer: Return client_id, token endpoint, SD audience (no secret)
    Consumer->>KC: client_credentials with signed client-assertion JWT
    KC-->>Consumer: short-lived SD-audience access token
    Consumer->>Consumer: Rotate own keypair independently
```

### Acceptable fallback: per-consumer client secret

If a consumer cannot do `private_key_jwt`, create a **confidential client with its own
Keycloak-generated secret**. You still never share your UI secret — you provision theirs. Secret
storage and rotation then become that consumer's responsibility, in an approved secret store.

### Per-consumer onboarding activity

```mermaid
flowchart TD
    A[New consumer request] --> B[Create dedicated Keycloak client consumer-x]
    B --> C{Client auth method}
    C -->|preferred| D[private_key_jwt: register consumer public key / JWKS]
    C -->|fallback| E[Confidential: Keycloak-generated secret]
    D --> F[Enable Service Accounts / client_credentials]
    E --> F
    F --> G[Assign SD audience via client scope]
    G --> H[Assign least-privilege scope/role e.g. illustrative surveys:read]
    H --> I[Create SERVICE_IDENTITY + ORG_ACCESS_GRANT in SD]
    I --> J[Hand off client_id + endpoints + audience<br/>secret only in fallback case]
    J --> K[Record owner, rotation policy, offboarding steps]
```

### Onboarding checklist (per consumer)

- [ ] Create a **new, dedicated** client `consumer-<name>`; do not reuse `survey-designer-app`.
- [ ] Prefer **`private_key_jwt`** (consumer sends public key / JWKS); else Keycloak-generated secret.
- [ ] Enable **Service Accounts** (client_credentials); disable browser/standard flow.
- [ ] Assign the shared **SD audience** (audience mapper or client scope).
- [ ] Grant **only** the scopes/roles and `ORG_ACCESS_GRANT`(s) that consumer needs.
- [ ] Register the matching `SERVICE_IDENTITY` (issuer + subject) and org grant in SD — no auto-provision.
- [ ] Hand off `client_id`, token/JWKS endpoints, and SD audience. **Never share your own secret.**
- [ ] Record the credential owner, rotation cadence, and an offboarding/revocation procedure.

> Offboarding is symmetric: disable or delete that one client and deactivate its `SERVICE_IDENTITY`;
> no other consumer is affected.

---

## Consumer / client integration (reference)

Because the design is gateway-agnostic, **any consumer** integrates the same way: obtain an
SD-audience token with `client_credentials`, cache it until near-expiry, and send it as a Bearer
header. The WFP API Gateway is simply a consumer that does this on behalf of its callers; a direct
consumer does it for itself.

### Minimal flow (identical for direct clients and the gateway)

The examples below use the real Survey Designer realm host
`id.www.surveydesigner.vam.wfp.org` (realm `survey-designer`). Replace `SD_API_BASE`,
`client_id`, and the credential with your consumer's own values.

```bash
# --- Real environment values (consumer fills in its own client_id / credential) ---
export OIDC_TOKEN_ENDPOINT="https://id.www.surveydesigner.vam.wfp.org/realms/survey-designer/protocol/openid-connect/token"
export OIDC_CLIENT_ID="consumer-<name>"            # your dedicated client, NOT survey-designer-app
export OIDC_CLIENT_SECRET="<your-own-secret>"      # or use private_key_jwt (preferred, no secret)
export OIDC_API_AUDIENCE="survey-designer-api"     # the configured SD audience
export SD_API_BASE="https://www.surveydesigner.vam.wfp.org"

# 1) Obtain a short-lived SD-audience token (client_credentials)
curl -X POST "$OIDC_TOKEN_ENDPOINT" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "grant_type=client_credentials" \
  -d "client_id=$OIDC_CLIENT_ID" \
  -d "client_secret=$OIDC_CLIENT_SECRET" \
  -d "audience=$OIDC_API_AUDIENCE"      # or via a client scope that sets aud

# 2) Call the SD API with the bearer token
#    Direct consumer: standard Authorization header is accepted.
curl "$SD_API_BASE/api/surveys/" \
  -H "Authorization: Bearer $ACCESS_TOKEN"

#    Through the WFP API Gateway: the gateway keeps Authorization for its own
#    credential and forwards the Keycloak token in X-SD-Authorization.
curl "$SD_API_BASE/api/surveys/" \
  -H "X-SD-Authorization: Bearer $ACCESS_TOKEN"
```

> The identity host (`id.www.surveydesigner.vam.wfp.org`) issues tokens; the API host
> (`www.surveydesigner.vam.wfp.org`) consumes them. Confirm the external survey route
> (reported `/v1/surveys`) versus the Django route (`/api/surveys/`) with the gateway owner.

### Python consumer client example

A reusable client that caches the token until a near-expiry threshold, refetches on expiry,
retries once on `401`, and never logs the token. It works unchanged whether it is a direct consumer
or the gateway. Secret authentication is shown; prefer private-key JWT client authentication where
the identity provider supports it.

The client reads everything from the environment. For the real Survey Designer deployment:

```dotenv
# Real environment values (consumer supplies its own client_id / credential)
OIDC_TOKEN_ENDPOINT=https://id.www.surveydesigner.vam.wfp.org/realms/survey-designer/protocol/openid-connect/token
OIDC_CLIENT_ID=consumer-<name>
OIDC_CLIENT_SECRET=<your-own-secret>        # or use private_key_jwt (preferred)
OIDC_API_AUDIENCE=survey-designer-api
SD_API_BASE=https://www.surveydesigner.vam.wfp.org
OIDC_SCOPE=surveys:read                     # illustrative
OIDC_RENEWAL_SKEW_SECONDS=30
# Header SD reads for the token. Use X-SD-Authorization through the WFP API Gateway
# (which keeps Authorization for itself); omit/Authorization for a direct consumer.
SD_BEARER_HEADER=X-SD-Authorization
```

```python
"""
Reference OAuth2 client for consuming the Survey Designer API via client_credentials.

Gateway-agnostic: the same client works for a direct consumer or as the logic a
gateway runs on behalf of callers. Configure everything from the environment;
never hard-code issuer/audience/secrets, and never log tokens.
"""
import os
import time
import logging

import requests

logger = logging.getLogger("sd_api_client")

# --- Configuration (no hard-coded deployment values) ---
TOKEN_ENDPOINT = os.environ["OIDC_TOKEN_ENDPOINT"]
CLIENT_ID = os.environ["OIDC_CLIENT_ID"]
CLIENT_SECRET = os.environ["OIDC_CLIENT_SECRET"]   # prefer private-key JWT where supported
SD_AUDIENCE = os.environ["OIDC_API_AUDIENCE"]
SD_API_BASE = os.environ["SD_API_BASE"].rstrip("/")
SCOPE = os.environ.get("OIDC_SCOPE", "")           # illustrative, e.g. "surveys:read"

# Refetch when the token is within this many seconds of expiry (skew buffer).
RENEWAL_SKEW_SECONDS = int(os.environ.get("OIDC_RENEWAL_SKEW_SECONDS", "30"))
# Header the SD API reads for the token. Default standard "Authorization";
# set "X-SD-Authorization" when calling through the WFP API Gateway.
BEARER_HEADER = os.environ.get("SD_BEARER_HEADER", "Authorization")
HTTP_TIMEOUT = 10


class SurveyDesignerClient:
    def __init__(self):
        self._access_token = None
        self._expires_at = 0.0
        self._session = requests.Session()

    # --- Token management (client_credentials; no refresh token assumed) ---
    def _fetch_token(self) -> None:
        data = {
            "grant_type": "client_credentials",
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
            "audience": SD_AUDIENCE,  # or rely on a client scope that sets aud
        }
        if SCOPE:
            data["scope"] = SCOPE

        # HTTPS only; do not log the response body (it contains the token).
        resp = self._session.post(TOKEN_ENDPOINT, data=data, timeout=HTTP_TIMEOUT)
        resp.raise_for_status()
        payload = resp.json()

        self._access_token = payload["access_token"]
        expires_in = int(payload.get("expires_in", 300))
        self._expires_at = time.monotonic() + expires_in
        logger.info("Obtained SD access token (expires_in=%ss).", expires_in)

    def _valid_token(self) -> str:
        if (
            self._access_token is None
            or time.monotonic() >= (self._expires_at - RENEWAL_SKEW_SECONDS)
        ):
            self._fetch_token()
        return self._access_token

    # --- API calls ---
    def request(self, method: str, path: str, **kwargs) -> requests.Response:
        url = f"{SD_API_BASE}/{path.lstrip('/')}"
        token = self._valid_token()
        headers = {**kwargs.pop("headers", {}), BEARER_HEADER: f"Bearer {token}"}

        resp = self._session.request(
            method, url, headers=headers, timeout=HTTP_TIMEOUT, **kwargs
        )

        # One retry on 401: token may have just expired or keys rotated.
        if resp.status_code == 401:
            logger.warning("401 from SD API; refreshing token and retrying once.")
            self._fetch_token()
            headers[BEARER_HEADER] = f"Bearer {self._access_token}"
            resp = self._session.request(
                method, url, headers=headers, timeout=HTTP_TIMEOUT, **kwargs
            )

        if resp.status_code == 403:
            # Authenticated but not permitted (scope/role or org grant). Do not retry.
            logger.warning("403 from SD API: identity lacks permission for %s.", url)

        return resp

    def get_surveys(self, **params) -> list:
        resp = self.request("GET", "/api/surveys/", params=params)
        resp.raise_for_status()
        return resp.json()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    client = SurveyDesignerClient()
    surveys = client.get_surveys()
    print(f"Fetched {len(surveys)} surveys")
```

Consumer requirements (regardless of language or access path):

| Concern | Requirement |
|---|---|
| Token caching | Reuse until the near-expiry threshold; one token per many requests. |
| Renewal | Refetch via `client_credentials`; **no refresh token** assumed. |
| 401 | Refetch token and retry **once**; then surface the failure. |
| 403 | Permission/isolation issue (scope/role or org grant); do not retry. |
| Header | Send `Bearer <token>` in `X-SD-Authorization` via the gateway, or `Authorization` direct. |
| Transport | HTTPS only; never log tokens, secrets, or auth headers. |
| Audience | Token `aud` must equal the configured **SD audience** or SD returns 401. |
| Fail closed | Never fall back to a permanent/static credential on failure. |

---

## Acceptance criteria mapping

| Acceptance criterion (user story) | Where addressed |
|---|---|
| Boundary + every route + `/v1/surveys` ↔ `/api/surveys/` reconciliation | Scope and current boundary; Track 1 §1.1/§1.5 |
| Configurable issuer/token/audience/JWKS/algorithms/scopes/claims, no hard-coding | Track 1 §1.2; Track 2 §2.5 settings |
| `client_credentials`, short-lived SD-audience, access≠ID, no refresh assumption | Proposed flow; Track 1 §1.4; §2.3 |
| Service-identity key, org grants, one-gateway-vs-separate, no trusted caller/org headers | Design principle; Track 1 §1.3; §2.4 model |
| 401 invalid / 403 unauthorized / cross-org filter-or-404 | §2.2; §2.3 |
| Cache renewal, skew, JWKS rotation, outage, disablement, clock skew; no legacy fallback | §2.3; §2.5 B4 |
| Credential protection/rotation, private-key preference, HTTPS, token-free logs | Track 1 §1.3; §2.5 B4 |
| Migration: inventory, staging, bounded dual-support, revoke legacy, disable Basic/static, UI unchanged | §2.6 |
| Test coverage (issuer/aud/alg/signature/time/scope/org/rotation/outage/renewal/migration/legacy) | §2.7 + Testing below |
| Owner review + recorded open decisions (review ≠ approval) | Open decisions below |

---

## Testing (for subsequent implementation)

Automated contract, authn/authz, isolation, rotation, outage, renewal, and legacy-removal cases.
Each authz/authn case runs **both** direct and gateway-forwarded to prove path-agnostic behavior:

- Wrong **issuer** → 401; wrong **audience** → 401.
- **Expired** token → 401; **disallowed algorithm** → 401; **bad signature** → 401.
- Time claims: `nbf` in the future → 401; within skew → accepted.
- Scope/role present vs missing → 200 vs 403.
- **Organization isolation**: same-org 200; cross-org → agreed filtered result or 404 (never exposed).
- **Forwarded-header spoofing**: forged user/org headers must **not** change authorization.
- **Transport header**: token in `X-SD-Authorization` accepted; fallback to `Authorization` when
  the configured header is absent; token in neither → falls through to other auth.
- **JWKS rotation** overlap: old + new keys accepted during overlap window.
- **CIAM/issuer outage**: cached keys accept valid tokens until expiry; no new issuance.
- **Renewal**: near-expiry refetch; **service disablement** blocks immediately when enabled.
- **Migration**: dual-support only when configured; **legacy removal** rejects the old credential.
- No header → falls back to existing session auth on non-exposed routes; UI OIDC unaffected.

---

## Impact / breaking changes

Changes the **exposed** API contract from a permanent gateway token (and any exposed
Basic/static-token path) to short-lived OAuth2 bearer tokens with explicit service and organization
permissions, validated the same way for **direct consumers and the gateway**. Each consumer needs
client registration, token acquisition, and renewal; the gateway additionally updates routing. May
require configuration and a small local authorization-model migration, but prescribes **no** schema
or token persistence. Must **not** alter UI auth. Fixed credentials remain bounded during migration
and are revoked after staging and consumer verification. This document claims **no** deployment,
revocation, or production behavior.

---

## Dependencies and open decisions

- OAuth2 support for each consumer (direct clients and gateway), route/deployment owner, and
  secret/private-key rotation ownership.
- CIAM/Keycloak client(s), issuer, audience, keys, claims, permissions, and owner.
- Identity model (per-consumer vs shared gateway), org grants, allowed surveys, and filter-vs-404 policy.
- Token TTL, clock skew, cache/JWKS refresh thresholds, outage behavior, and local disablement.
- Consumer inventory (direct + gateway), staging proof on both paths, migration/rollback,
  revocation, and timing.
- Parent Feature is **TBD**; implementation, deployment, and approval are outside this draft.
  Completion requires cross-team design review by **Survey Designer, API Gateway, and CIAM** owners.
  **Review is a deliverable, not an approval claim in this draft.**
