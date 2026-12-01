# Release & Notification Management — Design

This document describes a proposed design for **version/release management** and
**user notifications** in Survey Designer (`dj-be`, Django backend), exposed to
the frontend through a **Django REST Framework** restricted API.

It is grounded in the existing codebase conventions:

- Base mixins in `apps/core/models.py`: `TimestampMixin`, `SoftDeleteMixin`
  (soft delete through `is_active`), `UserTrackingMixin` (`created_by` /
  `updated_by`).
- Role / audience segmentation reuses Django `auth.Group` and the existing
  `PermissionGroups` text choices in `apps/accounts/const.py`, which already
  defines a `NOTIFICATIONS` group.
- **Multilanguage reuses the existing translation-table pattern** already in the
  codebase: `BaseTranslationMixin` in `apps/core/models.py` (fields `language`
  + `label`, plus `UserTrackingMixin` / `TimestampMixin`), surfaced in admin
  through per-language inline rows and `core.forms.TranslationForm` — exactly as
  `ModuleTranslation` / `SubmoduleTranslation` (`apps/modules/models.py`) and
  `RepeatSectionTranslation` (`apps/questions/models.py`) already do. The English
  base content lives on the parent record; other languages live in child
  `*Translation` rows. **No embedded JSON/XML blobs.**
- HTML bodies are authored in Django admin through the TinyMCE editor.
- DRF is already configured (`settings.REST_FRAMEWORK`) with
  `TokenAuthentication` / `SessionAuthentication` / `BasicAuthentication` and a
  default permission class `core.permissions.SDModelPermissions`.
- Supported languages (`settings.LANGUAGES`):
  `en, fr, es, ar, zh-cn, ru, pt` (default `LANGUAGE_CODE = en-gb`).

## Context & assumptions

- The repo is open source on **GitHub**; git **tags** and GitHub **release
  notes** are the canonical, user-visible artifacts for the business-logic
  codebase. The production deployment runs on a **proprietary CI/CD platform**,
  which clones the GitHub codebase for CI/CD.
- A product "version" is **two-dimensional**:
  - **Business logic version** — comes from the **GitHub release/tag** (e.g.
    `2.0.1`). It is **not** validated against the tag at save time; instead the
    `Release` record is captured **at build time** (BUILD pipeline) from the git
    tag and GitHub release notes (written to a `lastrelease` file baked into the
    image), and **ingested only when the RELEASE pipeline deploys the image to
    the container runtime** (once per release).
  - **Configuration version** — defined by the **Django Admin** (e.g. `1.0.1`),
    independent of the codebase.
  - A published release surfaces as a pair, e.g.
    `business: 2.0.1 / configuration: 1.0.1`.
- **No feasibility burden on the business to match versions to tags, and no
  runtime GitHub calls.** The CI/CD **BUILD** pipeline checks out `$GIT_TAG`
  (it takes priority over branch in the build template),
  captures the tag + release notes with `git` / `gh` into a `lastrelease` file,
  copies it into the Docker image, and pushes to the **container registry** —
  **the build pipeline does not deploy to the runtime or apply migrations**.
  Later, the **RELEASE** pipeline deploys the image to the **container
  runtime**, where `make migrate` runs **once** and an idempotent Django
  management command reads the file and does `get_or_create` to produce a
  **draft `Release`**. The Django Admin then **edits the notes**, sets the
  configuration version, and publishes.
- A **Notification** can be linked to a Release or exist **standalone**. It
  supports: TTL / expiry, scheduling, role-based audience, per-user read
  tracking, soft removal. **There is no email fan-out** — notifications are
  delivered only through the in-app DRF feed.
- Both **Release notes** and **Notification** text are **multilanguage**, stored
  using the existing **translation-table pattern** (`BaseTranslationMixin`):
  the **English** base content lives on the parent record, and each additional
  language is a child `*Translation` row keyed by `language` (see
  [Multilanguage strategy](#multilanguage-strategy)). **No JSON/XML is embedded
  in the body field.**

### Roles & responsibilities (revised)

| Role                   | Responsibility                                                                             |
|------------------------|--------------------------------------------------------------------------------------------|
| **Developer**          | Develops features, fixes, etc.; pushes code to GitHub.                                      |
| **Solution Architect** | Creates the **GitHub tag/release** and **runs the build & release pipelines** (proprietary CI/CD).|
| **Django Admin**       | Defines the **configuration version**, edits the ingested release notes (from `lastrelease`), publishes, and creates/manages notifications. |
| **User**               | Receives, reads (tracked), and dismisses notifications / release notes via the DRF API.    |

---

## 1. Flow diagram

> This flow is intentionally tall (one vertical lane per stage). A Markdown file
> has no page size, so "fitting A4" applies when **exporting** the diagram — see
> [Rendering the flow diagram to A4](#rendering-the-flow-diagram-to-a4). Its
> natural aspect ratio (~1608×3669, i.e. ~1:2.3) suits **A4 portrait**: a
> proportional fit fills the page height with small side margins.

```mermaid
flowchart TD
    subgraph GH["GitHub (open source)"]
        DEV([Developer]) -->|develop features, push code| CODE[Code on main]
        SA([Solution Architect]) -->|create git tag + GitHub Release 2.0.1| GHREL[GitHub Release]
    end

    subgraph BUILDP["Proprietary CI/CD - BUILD pipeline (builds image only, no deploy)"]
        SA -->|run BUILD pipeline| BUILD[Checkout $GIT_TAG + build image]
        GHREL -->|clone / checkout tag| BUILD
        BUILD -->|gh release view - tag builds with a published GitHub release only| LRFILE[Write lastrelease.json<br/>tag + release notes]
        LRFILE -->|COPY into Docker image| IMG[Docker image pushed to container registry]
    end

    subgraph RELEASEP["Proprietary CI/CD - RELEASE pipeline"]
        SA -->|run RELEASE pipeline| DEPLOY[Deploy image to container runtime]
        IMG --> DEPLOY
    end

    subgraph RUNTIME["Container runtime release phase - runs ONCE per release (make migrate)"]
        DEPLOY -->|migrate chain -> load_release<br/>only if lastrelease.json is in the image| CREATE[get_or_create DRAFT Release<br/>business_version=tag, body from file]
    end

    subgraph ADMIN["Django Admin"]
        CREATE --> EDIT[Django Admin edits notes<br/>English base + per-language<br/>ReleaseTranslation rows]
        DA([Django Admin]) --> EDIT
        DA -->|set configuration_version 1.0.1| CFG[Configuration version]
        EDIT --> PUBREL{Publish release?}
        CFG --> PUBREL
        PUBREL -->|yes| SAVEREL[Release status = published]
        SAVEREL -->|post_save signal| AUTONOTIF[Auto-create linked Notification<br/>copy English base + translation rows]
        DA -->|create standalone Notification| NOTIF
    end

    AUTONOTIF --> NOTIF[Notification<br/>English base + NotificationTranslation rows]

    NOTIF --> SCHED{Scheduled?}
    SCHED -->|future publish_at| QUEUE[Wait for scheduled publish job]
    SCHED -->|now| PUBLISH[Publish]
    QUEUE --> PUBLISH
    PUBLISH --> AUD[Resolve audience by role/Group]
    AUD --> API

    subgraph DRF["DRF restricted API"]
        API[GET /api/notifications/?lang=xx<br/>authenticated + audience filtered]
        RELAPI[GET /api/releases/latest/?lang=xx<br/>authenticated, published only]
    end

    SAVEREL -.->|published releases exposed| RELAPI
    RELAPI --> RELVIEW([User sees latest release notes in chosen language])

    API --> TTLCHK{past expires_at / TTL?}
    TTLCHK -->|yes| HIDE[Excluded / expired]
    TTLCHK -->|no| USERVIEW([User sees notification in chosen language])
    USERVIEW -->|frontend marks as read| READAPI[POST /api/notifications/id/acknowledge/<br/>action=read]
    USERVIEW -->|frontend dismisses| DISMISSAPI[POST /api/notifications/id/acknowledge/<br/>action=dismiss]
    READAPI --> READ[Upsert NotificationRead per user<br/>read_at = now]
    DISMISSAPI --> DISMISS[Upsert NotificationRead per user<br/>dismissed = true, read_at = now]
    DA -->|soft delete is_active=False| REMOVE[Removed from API feeds]
```

---

## 2. Sequence diagram

```mermaid
sequenceDiagram
    actor Dev as Developer
    actor SA as Solution Architect
    actor DA as Django Admin
    actor U as User
    participant GH as GitHub
    participant BLD as CI/CD BUILD pipeline
    participant REL as CI/CD RELEASE pipeline
    participant RT as Container runtime (release phase)
    participant DB as Database
    participant SIG as post_save signal
    participant SCH as Scheduler (django_rq)
    participant API as DRF API

    Note over Dev,BLD: Release creation
    Dev->>GH: Develop features + push code
    SA->>GH: Create git tag + GitHub Release 2.0.1
    SA->>BLD: Run BUILD pipeline (git_tag=2.0.1)

    Note over GH,BLD: Build-time capture - image only, build CANNOT deploy
    BLD->>GH: Clone + checkout $GIT_TAG
    BLD->>GH: gh release view $GIT_TAG -> tag + notes (skipped for branch builds / no GitHub release)
    BLD->>BLD: Write lastrelease.json, COPY into image, push to registry

    Note over REL,DB: Migrations run ONCE, only in the RELEASE pipeline on the runtime
    SA->>REL: Run RELEASE pipeline (deploy image)
    REL->>RT: Deploy image / start release task
    RT->>RT: make migrate -> load_release (only if lastrelease.json is in the image)
    RT->>DB: get_or_create DRAFT Release (business_version=tag, body from file)

    Note over DA,DB: Admin curation
    DA->>DB: Edit English base title/abstract/body, set configuration_version = 1.0.1
    DA->>DB: Add per-language ReleaseTranslation rows (non-English)
    DA->>DB: Publish Release (status = published)
    DB-->>SIG: post_save(Release, published)
    SIG->>DB: Auto-create linked Notification (English base + NotificationTranslation rows copied)

    Note over DA,DB: Standalone notification
    DA->>DB: Create Notification (no release) with publish_at, expires_at, audience groups
    DA->>DB: Add per-language NotificationTranslation rows (non-English)

    Note over SCH,U: Publishing & delivery (in-app only)
    alt scheduled
        SCH->>DB: Poll due (publish_at <= now, is_active, not expired)
    else immediate
        DA->>DB: status = published
    end
    SCH->>DB: Resolve audience (users in target Groups)

    Note over U,API: Restricted, language-filtered read
    U->>API: GET /api/notifications/?lang=fr  (Token/Session auth)
    API->>API: Check auth + audience (user Groups)
    API->>DB: Query active, published, non-expired, in-audience
    DB-->>API: Rows + prefetched translations
    API->>API: Pick requested language row (fallback English base)
    API-->>U: Localized notifications JSON
    U->>API: GET /api/releases/latest/?lang=fr
    API->>DB: Query latest published release (+ translations)
    DB-->>API: Release row + prefetched translations
    API-->>U: Localized latest release JSON
    U->>API: POST /api/notifications/{id}/acknowledge/ {action: "read"}
    API->>DB: Upsert NotificationRead(user, notification, read_at)
    U->>API: POST /api/notifications/{id}/acknowledge/ {action: "dismiss"}
    API->>DB: Upsert NotificationRead(dismissed = true, read_at)
    DA->>DB: Soft-remove (is_active = false) -> excluded from API
```

---

## 3. Entity Relationship Diagram (ERD)

Multilanguage uses the existing **translation-table pattern**
(`BaseTranslationMixin`): the **English** base content lives on the parent
(`Release` / `Notification`), and each additional language is a row in a
`RELEASE_TRANSLATION` / `NOTIFICATION_TRANSLATION` table keyed by `language`.
There are **no embedded `*_i18n` JSON/XML fields**. Audience targeting reuses
Django's `auth.Group`.

`BaseTranslationMixin` is a Django **abstract** model (it creates no table of its
own); the ERD shows it as a separate entity linked to each translation table
with a dashed inheritance edge, and the translation tables mark which columns are
**inherited** from the mixin versus **added** by the child model.

```mermaid
erDiagram
    USER ||--o{ NOTIFICATION_READ : "reads/dismisses"
    USER }o--o{ GROUP : "member of (role)"
    USER ||--o{ RELEASE : "created_by/updated_by"
    USER ||--o{ NOTIFICATION : "created_by/updated_by"

    GROUP ||--o{ NOTIFICATION_AUDIENCE : "targeted as audience"
    NOTIFICATION ||--o{ NOTIFICATION_AUDIENCE : "has audience entries"

    RELEASE ||--o| NOTIFICATION : "auto-generates (optional 1:1)"
    RELEASE ||--o{ RELEASE_TRANSLATION : "has non-English translations"
    NOTIFICATION ||--o{ NOTIFICATION_TRANSLATION : "has non-English translations"
    NOTIFICATION ||--o{ NOTIFICATION_READ : "tracked per user"

    BASE_TRANSLATION_MIXIN ||..|{ RELEASE_TRANSLATION : "abstract base (inherited fields)"
    BASE_TRANSLATION_MIXIN ||..|{ NOTIFICATION_TRANSLATION : "abstract base (inherited fields)"

    BASE_TRANSLATION_MIXIN {
        string language "choices=settings.LANGUAGES — INHERITED"
        text   label "localized HTML body — INHERITED"
        bigint created_by FK "UserTrackingMixin — INHERITED"
        bigint updated_by FK "UserTrackingMixin — INHERITED"
        datetime date_created "TimestampMixin — INHERITED"
        datetime date_updated "TimestampMixin — INHERITED"
    }

    USER {
        bigint id PK
        string email UK
        bigint organization_id FK
        bool is_active
    }

    GROUP {
        int id PK
        string name UK "roles: Admins, Notifications, Read Only, ..."
    }

    RELEASE {
        bigint id PK
        string business_version "e.g. 2.0.1 — ingested from GitHub"
        string github_tag "GitHub tag ref (informational)"
        string github_release_id "GitHub release id (idempotent ingest)"
        string github_url "link to GitHub release notes"
        string configuration_version "e.g. 1.0.1 — set by Django Admin"
        string status "draft | published"
        text   title "English base title"
        text   body "English base HTML (TinyMCE)"
        datetime released_at "from GitHub"
        datetime published_at "when admin published"
        bool   is_active "soft delete"
        bigint created_by FK
        bigint updated_by FK
        datetime date_created
        datetime date_updated
    }

    RELEASE_TRANSLATION {
        bigint id PK
        bigint release_id FK "-> RELEASE (related_name=translations) — added"
        string language "non-English code — from BaseTranslationMixin"
        text   label "localized HTML body — from BaseTranslationMixin"
        text   title "localized title — added"
        bigint created_by FK "from BaseTranslationMixin (UserTrackingMixin)"
        bigint updated_by FK "from BaseTranslationMixin (UserTrackingMixin)"
        datetime date_created "from BaseTranslationMixin (TimestampMixin)"
        datetime date_updated "from BaseTranslationMixin (TimestampMixin)"
    }

    NOTIFICATION {
        bigint id PK
        bigint release_id FK "nullable — standalone if null"
        text   title "English base title"
        text   abstract "English base abstract"
        text   body "English base HTML (TinyMCE)"
        string status "draft | scheduled | published | expired"
        datetime publish_at "scheduling"
        datetime expires_at "TTL / time-to-live"
        bool   is_active "soft delete / removable"
        bigint created_by FK
        bigint updated_by FK
        datetime date_created
        datetime date_updated
    }

    NOTIFICATION_TRANSLATION {
        bigint id PK
        bigint notification_id FK "-> NOTIFICATION (related_name=translations) — added"
        string language "non-English code — from BaseTranslationMixin"
        text   label "localized HTML body — from BaseTranslationMixin"
        text   title "localized title — added"
        text   abstract "localized abstract — added"
        bigint created_by FK "from BaseTranslationMixin (UserTrackingMixin)"
        bigint updated_by FK "from BaseTranslationMixin (UserTrackingMixin)"
        datetime date_created "from BaseTranslationMixin (TimestampMixin)"
        datetime date_updated "from BaseTranslationMixin (TimestampMixin)"
    }

    NOTIFICATION_AUDIENCE {
        bigint id PK
        bigint notification_id FK
        int    group_id FK "role/Group visibility"
    }

    NOTIFICATION_READ {
        bigint id PK
        bigint notification_id FK
        bigint user_id FK
        datetime read_at "null until read"
        bool   dismissed
        datetime date_created
    }
```

### Key relationships & rules

- **GitHub → Release (build-time capture, release-phase ingest, idempotent)**:
  the CI/CD build writes a `lastrelease` file (git tag + notes) into the
  image; on the container-runtime release phase an idempotent `load_release`
  command creates a
  **draft** `Release` with the **English** base title/body populated from the
  file. `github_release_id` (or the tag) makes ingestion idempotent (upsert,
  never duplicate). No tag-vs-version matching is enforced and no GitHub call
  happens at runtime.
- **Release → Notification** is optional **1:1**: publishing a Release
  auto-creates one linked Notification via `post_save` (mirrors
  `apps/modules/signals.py`), copying the English base fields and the
  per-language translation rows. `release_id = NULL` ⇒ standalone.
- **Translations**: `RELEASE_TRANSLATION` / `NOTIFICATION_TRANSLATION` extend
  `BaseTranslationMixin` (`apps/core/models.py`), each with a FK back to the
  parent (`related_name="translations"`, `on_delete=CASCADE`) and
  `unique_together(parent, language)` — the exact convention used by
  `ModuleTranslation` and `RepeatSectionTranslation`. English is never stored as
  a translation row (it is the parent's base content).
- **Audience by role**: `NOTIFICATION_AUDIENCE` joins a Notification to one or
  more `auth.Group` rows (the `PermissionGroups` roles). Empty audience ⇒ all
  users.
- **Read tracking**: `NOTIFICATION_READ` has `unique_together(notification, user)`;
  `read_at` null = unread; `dismissed` hides it from the user's active feed.
- **Visibility predicate** (enforced in the DRF queryset):
  `is_active AND status = published AND publish_at <= now AND (expires_at IS NULL OR expires_at > now) AND user ∈ audience`.
- **Soft removal**: `is_active = False` removes it from all API feeds without
  deleting history.

### Model definitions (translation tables + Release → Notification FK)

Content is multilanguage through the existing **translation-table pattern**: the
parent (`Release` / `Notification`) stores the **English** base text directly,
and non-English languages are child rows that extend `BaseTranslationMixin`
(from `apps/core/models.py`). This mirrors `ModuleTranslation` /
`SubmoduleTranslation` (`apps/modules/models.py`) and `RepeatSectionTranslation`
(`apps/questions/models.py`) exactly: a FK back to the parent with
`related_name="translations"`, `on_delete=CASCADE`, and
`unique_together(parent, language)`.

`BaseTranslationMixin` already provides `language` (choices=`settings.LANGUAGES`)
and a `label` TextField (used here for the localized HTML **body**), plus
`UserTrackingMixin` / `TimestampMixin`. The translation child adds the extra
localized fields this feature needs (`title`, and `abstract` for notifications).

The link between a release and a notification is a **nullable foreign key** on
`Notification`: when `release` is set the notification belongs to that release;
when it is `NULL` the notification is **standalone**. The parent models reuse
the existing base mixins (`UserTrackingMixin`, `TimestampMixin`,
`SoftDeleteMixin` from `apps/core/models.py`).

```python
# apps/notifications/models.py
from core.models import (
    BaseTranslationMixin,
    SoftDeleteMixin,
    TimestampMixin,
    UserTrackingMixin,
)
from django.db import models


class Release(UserTrackingMixin, TimestampMixin, SoftDeleteMixin):
    business_version = models.CharField(max_length=64, unique=True)   # e.g. "2.0.1"
    github_tag = models.CharField(max_length=128, blank=True)
    github_release_id = models.CharField(max_length=64, blank=True)   # idempotent ingest
    github_url = models.URLField(blank=True)
    configuration_version = models.CharField(max_length=64, blank=True)  # e.g. "1.0.1"
    status = models.CharField(
        max_length=16,
        choices=[("draft", "Draft"), ("published", "Published")],
        default="draft",
    )
    # --- English base content (other languages live in ReleaseTranslation) ---
    title = models.TextField("Title (en)", blank=True)
    body = models.TextField("Body (en)", blank=True)     # TinyMCE HTML
    released_at = models.DateTimeField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.business_version


class ReleaseTranslation(BaseTranslationMixin):
    # BaseTranslationMixin provides: language, label (localized HTML body),
    # created_by/updated_by, date_created/date_updated.
    release = models.ForeignKey(
        Release, related_name="translations", on_delete=models.CASCADE
    )
    title = models.TextField(blank=True)   # localized title

    class Meta:
        unique_together = ("release", "language")


class Notification(UserTrackingMixin, TimestampMixin, SoftDeleteMixin):
    # --- Nullable FK: NULL => standalone notification (no release) ---
    release = models.ForeignKey(
        "notifications.Release",
        related_name="notifications",
        on_delete=models.SET_NULL,   # deleting a Release keeps its notifications
        null=True,                   # DB column allows NULL (standalone)
        blank=True,                  # admin/forms allow leaving it empty
    )
    # --- English base content (other languages live in NotificationTranslation) ---
    title = models.TextField("Title (en)", blank=True)
    abstract = models.TextField("Abstract (en)", blank=True)
    body = models.TextField("Body (en)", blank=True)     # TinyMCE HTML
    status = models.CharField(
        max_length=16,
        choices=[
            ("draft", "Draft"), ("scheduled", "Scheduled"),
            ("published", "Published"), ("expired", "Expired"),
        ],
        default="draft",
    )
    publish_at = models.DateTimeField(null=True, blank=True)   # scheduling
    expires_at = models.DateTimeField(null=True, blank=True)   # TTL
    audience = models.ManyToManyField(
        "auth.Group", through="NotificationAudience", blank=True
    )

    @property
    def is_standalone(self) -> bool:
        return self.release_id is None


class NotificationTranslation(BaseTranslationMixin):
    # BaseTranslationMixin.label holds the localized HTML body.
    notification = models.ForeignKey(
        Notification, related_name="translations", on_delete=models.CASCADE
    )
    title = models.TextField(blank=True)      # localized title
    abstract = models.TextField(blank=True)   # localized abstract

    class Meta:
        unique_together = ("notification", "language")
```

Notes on the translation choices:

- The child models **extend `BaseTranslationMixin`** rather than redefining
  `language`/`label`, so they inherit the project-wide language choices and the
  same `created_by`/`updated_by`/timestamp behaviour as every other translation
  table. `label` carries the localized **HTML body**; `title`
  (and `abstract` for notifications) are added on top.
- `related_name="translations"` gives the reverse accessor
  `release.translations.all()` / `notification.translations.all()`, matching
  `ModuleTranslation`.
- `unique_together(parent, language)` guarantees one row per language, exactly
  as in `RepeatSectionTranslation`.
- English is **never** a translation row: it is stored on the parent's base
  fields, and `core.forms.TranslationForm` already rejects `en` in the inline
  (it raises "English is managed by the main Label (en) ... fields").

Notes on the Release FK choices:

- `null=True` makes the **database column nullable** — this is what allows a
  standalone notification. `blank=True` is the **form/admin** counterpart so the
  field can be left empty in Django admin.
- `on_delete=models.SET_NULL` means deleting a `Release` does **not** delete its
  notifications; their `release` pointer is simply cleared (they become
  standalone). Use `models.CASCADE` instead only if you want release deletion to
  remove the linked notifications. Given the soft-delete convention here
  (`is_active`), hard deletes should be rare anyway.
- The reverse accessor is `release.notifications.all()`.
- The **optional 1:1** behaviour ("a release auto-generates at most one
  notification") is enforced in the `post_save` signal, not by the FK. If you
  want the database to guarantee at most one notification per release, make it a
  `OneToOneField("notifications.Release", null=True, blank=True,
  on_delete=models.SET_NULL)` instead of `ForeignKey`.

---

## Multilanguage strategy

The requirement is to **reuse the translation-table pattern that already exists
in the codebase** (`BaseTranslationMixin`) instead of embedding languages as a
JSON or XML blob in the body field. This is the same mechanism `Module`,
`Submodule` and `RepeatSection` already use, so admins, forms, serializers and
migrations all follow a convention the team already knows.

### The existing building block

`apps/core/models.py` defines:

```python
class BaseTranslationMixin(UserTrackingMixin, TimestampMixin):
    language = models.CharField(max_length=255, choices=settings.LANGUAGES)
    label = models.TextField()

    class Meta:
        abstract = True
```

Every translatable model pairs a **parent** (holding the English base content)
with a **child** translation table that extends this mixin and points back at
the parent. For example (`apps/modules/models.py`):

```python
class ModuleTranslation(BaseTranslationMixin):
    module = models.ForeignKey(
        Module, related_name="translations", on_delete=models.CASCADE
    )

    class Meta:
        unique_together = ("module", "language")
```

### Applying it to Release & Notification

- **English base content** lives directly on `Release` / `Notification`
  (`title`, `body`, and `abstract` for notifications). The field labels follow
  the existing `"... (en)"` convention (cf. `BaseWFPModelMixin.label =
  "Label (en)"`).
- **Other languages** are rows in `ReleaseTranslation` /
  `NotificationTranslation` (see
  [Model definitions](#model-definitions-translation-tables--release--notification-fk)):
  each extends `BaseTranslationMixin` (reusing `language` and `label`-as-body),
  has a FK to its parent with `related_name="translations"` and
  `on_delete=CASCADE`, and a `unique_together(parent, language)`.
- `BaseTranslationMixin.label` carries the localized **HTML body**; the child
  adds `title` (and `abstract`) for the remaining localized fields.

### Admin authoring (TinyMCE + TranslationForm)

Reuse the established admin wiring — no custom per-language widget serialization
is needed:

```python
# apps/notifications/admin.py
from core.forms import TranslationForm
from django.contrib import admin

from .models import (
    Notification, NotificationTranslation, Release, ReleaseTranslation,
)


class ReleaseTranslationInline(admin.TabularInline):
    model = ReleaseTranslation
    extra = 0
    exclude = ("created_by", "updated_by")
    form = TranslationForm        # forbids "en"; en is the parent base content


class NotificationTranslationInline(admin.TabularInline):
    model = NotificationTranslation
    extra = 0
    exclude = ("created_by", "updated_by")
    form = TranslationForm


@admin.register(Release)
class ReleaseAdmin(admin.ModelAdmin):
    inlines = (ReleaseTranslationInline,)
    # `title` / `body` are the English base; TinyMCE applies to the HTML body.


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    inlines = (NotificationTranslationInline,)
    filter_horizontal = ("audience",)
```

`core.forms.TranslationForm` already:

- hides `en` from the inline's language dropdown (English is edited through the
  parent's base fields), and
- raises a validation error if someone tries to add an `en` translation row
  ("English is managed by the main Label (en) ... fields").

**Why this fits better than embedded JSON/XML:**

- Reuses a proven, team-familiar pattern (`ModuleTranslation`,
  `RepeatSectionTranslation`) — no new storage format, no custom widget, no XXE
  hardening, no hand-written JSON.
- Per-language rows are first-class, queryable, and individually
  user-tracked/timestamped via the mixin.
- Admin inlines + `TranslationForm` give per-language editing out of the box.

---

## DRF restricted, language-filtered API

The frontend reads notifications through an **authenticated** DRF endpoint that
returns content in a requested language. It reuses the project's configured
auth (`TokenAuthentication` / `SessionAuthentication`) and a restricting
permission class.

### Endpoints

| Method | Path                                    | Purpose                                                  |
|--------|-----------------------------------------|----------------------------------------------------------|
| GET    | `/api/notifications/?lang=fr`           | List notifications visible to the user, in `lang`.       |
| GET    | `/api/notifications/{id}/?lang=fr`      | Retrieve one notification, localized.                    |
| POST   | `/api/notifications/{id}/acknowledge/`  | Per-user tracking; body `{"action": "read" \| "dismiss"}`. |
| GET    | `/api/releases/latest/?lang=fr`         | Retrieve the **latest published** release, localized.    |
| GET    | `/api/releases/{id}/?lang=fr`           | Retrieve a specific published release, localized.        |

A single `acknowledge` action replaces separate `read` / `dismiss` endpoints:
both write the **same** `NotificationRead` row, so one route with an `action`
parameter is less surface area and one permission/serializer path. `"read"`
sets `read_at`; `"dismiss"` sets `dismissed = True` (and also stamps `read_at`,
since dismissing implies having seen it). The parameter is validated against a
fixed set, so an unknown value returns `400`.

### Behavior

- **Restricted**: `permission_classes = [IsAuthenticated]` (or a thin
  notifications-specific permission). Anonymous requests are rejected (401).
- **Audience filter**: the queryset is scoped to notifications whose audience
  Groups intersect the request user's Groups (or empty audience = all).
- **Visibility filter**: applies the visibility predicate above (active,
  published, scheduled window, not expired).
- **Language**: `?lang=` is validated against `settings.LANGUAGES`; defaults to
  the user's preference / `Accept-Language` / `en`. The serializer resolves the
  single requested language from the matching `*Translation` row (falling back
  to the parent's English base content), so clients never receive all languages.
- **Releases**: `/api/releases/` is read-only and scoped to **published**
  releases only (`status = "published"`, `is_active = True`); drafts are never
  exposed. `latest/` returns the most recently published release (ordered by
  `published_at` descending), localized the same way as notifications. There is
  no audience filter — a published release is visible to every authenticated
  user.

### Sketch

```python
# apps/notifications/serializers.py
class LocalizedNotificationSerializer(serializers.ModelSerializer):
    title = serializers.SerializerMethodField()
    abstract = serializers.SerializerMethodField()
    body = serializers.SerializerMethodField()

    class Meta:
        model = Notification
        fields = ["id", "title", "abstract", "body", "publish_at", "expires_at"]

    def _lang(self):
        lang = self.context["request"].query_params.get("lang", "en")
        valid = {code for code, _ in settings.LANGUAGES}
        return lang if lang in valid else "en"

    def _translation(self, obj):
        """Return the NotificationTranslation row for the requested language,
        or None. English is never a translation row (it is the base content),
        so a request for 'en' always falls through to the parent fields."""
        lang = self._lang()
        if lang == "en":
            return None
        # `translations` is prefetched in the viewset (see get_queryset).
        for tr in obj.translations.all():
            if tr.language == lang:
                return tr
        return None

    def get_title(self, obj):
        tr = self._translation(obj)
        return (tr.title if tr else "") or obj.title

    def get_abstract(self, obj):
        tr = self._translation(obj)
        return (tr.abstract if tr else "") or obj.abstract

    def get_body(self, obj):
        # BaseTranslationMixin.label holds the localized HTML body.
        tr = self._translation(obj)
        return (tr.label if tr else "") or obj.body


# apps/notifications/views.py
class NotificationViewSet(ReadOnlyModelViewSet):
    serializer_class = LocalizedNotificationSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        now = timezone.now()
        user = self.request.user
        qs = (
            Notification.objects.filter(is_active=True, status="published")
            .filter(publish_at__lte=now)
            .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
            .prefetch_related("translations")   # avoid N+1 on language pick
        )
        groups = user.groups.all()
        qs = qs.filter(
            Q(audience__isnull=True) | Q(audience__group__in=groups)
        ).distinct()
        return qs

    @action(detail=True, methods=["post"])
    def acknowledge(self, request, pk=None):
        """Single endpoint for per-user read/dismiss tracking.

        Body: {"action": "read"} or {"action": "dismiss"}.
        Both upsert the same NotificationRead row.
        """
        action_value = request.data.get("action")
        if action_value not in ("read", "dismiss"):
            return Response(
                {"action": 'Must be "read" or "dismiss".'}, status=400
            )

        defaults = {"read_at": timezone.now()}
        if action_value == "dismiss":
            # Dismissing implies the user has seen it, so stamp read_at too.
            defaults["dismissed"] = True

        NotificationRead.objects.update_or_create(
            notification_id=pk, user=request.user, defaults=defaults,
        )
        return Response(status=204)


# apps/notifications/views.py
class ReleaseViewSet(ReadOnlyModelViewSet):
    """Read-only, published-only releases, localized like notifications."""
    serializer_class = LocalizedReleaseSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return (
            Release.objects.filter(is_active=True, status="published")
            .prefetch_related("translations")
            .order_by("-published_at")
        )

    @action(detail=False, methods=["get"])
    def latest(self, request):
        """GET /api/releases/latest/?lang=xx — most recently published release."""
        release = self.get_queryset().first()
        if release is None:
            return Response(status=404)
        serializer = self.get_serializer(release)
        return Response(serializer.data)
```

---

## Suggested implementation notes (non-binding)

- New Django app `apps/notifications` holding `Release`, `ReleaseTranslation`,
  `Notification`, `NotificationTranslation`, `NotificationAudience`,
  `NotificationRead`.
- Reuse `UserTrackingMixin`, `TimestampMixin`, `SoftDeleteMixin` on the parents
  and `BaseTranslationMixin` on the `*Translation` children.
- **GitHub ingestion (build-time file + release-phase command)**: see the
  dedicated section
  [CI/CD integration: `lastrelease` file → container-runtime release phase](#cicd-integration-lastrelease-file--container-runtime-release-phase)
  below. No webhook and no runtime GitHub API.
- Admin: `TabularInline` for the `*Translation` rows using
  `core.forms.TranslationForm` (per-language editing; English stays on the
  parent base fields); TinyMCE on the HTML body fields; `filter_horizontal` for
  audience groups; publish action.
- Scheduling: a `django_rq` job (the stack's queue — see `apps/core/tasks.py`)
  that flips due notifications (`publish_at <= now`) to `published`. **No email
  delivery** — notifications surface only through the DRF feed.
- Register the DRF viewset in the project router and document it via
  drf-spectacular (already configured in `settings.py`).

---

## CI/CD integration: `lastrelease` file → container-runtime release phase

**Is this feasible for Django? Yes.** Two separate pipelines on the proprietary
CI/CD platform are involved and their responsibilities must not be conflated:

- The **BUILD pipeline** only checks out `$GIT_TAG` (in the build template),
  builds the Docker image, and pushes it to the **container registry**. **It
  never deploys to the runtime and never applies migrations.** Its only job for
  this feature is to bake the `lastrelease` file into the image at build time.
- The **RELEASE pipeline** deploys that image to the **container runtime**.
  Database migrations (`make migrate`, which chains idempotent management
  commands) run **only here, once per release**, as part of the runtime release
  phase — not during build and not before the release pipeline runs.

We add one command (`load_release`) to the existing `migrate` chain. It reads
the file already baked into the image, so it needs **no GitHub access at release
time**. The git tag was captured earlier, at build time, where `$GIT_TAG` and
the cloned repo are available.

### Step 1 — Capture tag + notes into `lastrelease` at build time

In the build pipeline template, after the existing clone/checkout step (which
already does the `git checkout "$GIT_TAG"`), add a step that writes the file
into the Django context (`$(HOME)` = `.../dj-be`) so the `COPY . ./` in the
Dockerfile picks it up:

```yaml
  - bash: |
      set -euo pipefail
      cd surveydesigner
      # Resolve the tag: prefer the explicit pipeline param, else describe.
      TAG="${GIT_TAG}"
      if [ -z "$TAG" ] || [ "$TAG" = "none" ]; then
        TAG="$(git describe --tags --abbrev=0 2>/dev/null || echo '')"
      fi

      OUT="dj-be/lastrelease.json"
      if command -v gh >/dev/null 2>&1 && [ -n "$TAG" ]; then
        # gh emits well-formed JSON (it escapes the body for us). Preferred path.
        GH_TOKEN="$GIT_PAT" gh release view "$TAG" \
          --repo wfp/surveydesigner \
          --json tagName,name,body,publishedAt,htmlUrl > "$OUT" || true
      fi

      # Fallback: build JSON from git WITHOUT passing notes through the shell.
      # The raw notes are written to a file; Python reads the file and the tag
      # from the environment, then json.dumps() escapes everything safely.
      # Nothing from the notes is ever interpolated into a command line.
      if [ ! -s "$OUT" ]; then
        git tag -l "$TAG" -n99 --format='%(contents)' > /tmp/notes.txt 2>/dev/null || : > /tmp/notes.txt
        TAG="$TAG" python3 - "$OUT" <<'PY'
      import json, os, sys
      out = sys.argv[1]
      tag = os.environ.get("TAG", "")
      with open("/tmp/notes.txt", "r", encoding="utf-8", errors="replace") as fh:
          notes = fh.read()
      # Strip NUL bytes up front: PostgreSQL rejects \x00 in text/jsonb columns.
      notes = notes.replace("\x00", "")
      tag = tag.replace("\x00", "")
      payload = {
          "tagName": tag, "name": tag, "body": notes, "publishedAt": None,
          "htmlUrl": f"https://github.com/wfp/surveydesigner/releases/tag/{tag}",
      }
      # ensure_ascii=True makes the file ASCII-safe regardless of Unicode/emoji.
      with open(out, "w", encoding="utf-8") as fh:
          json.dump(payload, fh, ensure_ascii=True)
      PY
      fi

      # Validate the file is parseable JSON before it ships in the image.
      python3 -c "import json,sys; json.load(open('$OUT'))" \
        || { echo 'lastrelease.json is not valid JSON'; exit 1; }
      echo "lastrelease.json written and validated."
    env:
      GIT_PAT: $(GIT_PAT)
      GIT_TAG: ${{ parameters.git_tag }}
    displayName: "Capture last release (tag + notes) -> lastrelease.json"
```

> **Why this is injection-safe.** Release notes are free-form Markdown and may
> contain quotes, backticks, `$()`, backslashes, newlines, NUL bytes, or
> strings that look like SQL. The hardened step **never interpolates the notes
> into a shell command or into hand-written JSON**: `gh --json` escapes the body
> for us, and the fallback writes raw notes to a file that Python reads and
> serializes with `json.dumps()`. NUL bytes are stripped, and the file is
> JSON-validated before it ships. See
> [Handling unsafe characters in release notes](#handling-unsafe-characters-in-release-notes).

The Dockerfile already does `COPY . ./` from `$(HOME)` (`dj-be`), so
`lastrelease.json` ships inside the image at `/app/lastrelease.json`. (Add
`lastrelease.json` to `.dockerignore`'s exceptions if needed.)

### Step 2 — Ingest during the RELEASE pipeline on the container runtime

The container's `make start` runs `collectstatic migrate run`. The `migrate`
target executes **only when the RELEASE pipeline deploys the image to the
container runtime** (once per release) — never during the BUILD pipeline. Add
the new command to that existing `migrate` chain in `dj-be/Makefile` (it
already runs `init_frontend_content`, `update_group_permissions`, …):

```make
migrate:
	$(PYTHON) manage.py migrate --noinput
	$(PYTHON) manage.py init_users
	...
	$(PYTHON) manage.py load_release        # <-- new, idempotent
```

```python
# apps/notifications/management/commands/load_release.py
import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from notifications.models import Release


def _clean(value: str) -> str:
    """Make a string safe to store in Postgres text/jsonb.
    - Strip NUL bytes (\\x00): PostgreSQL rejects them outright.
    - Normalise to str defensively.
    The ORM already parameterises the value, so there is no SQL-injection risk;
    this only removes bytes the column type cannot physically store."""
    if not isinstance(value, str):
        value = "" if value is None else str(value)
    return value.replace("\x00", "")


class Command(BaseCommand):
    """Idempotently create/refresh a DRAFT Release from the lastrelease file
    baked into the image at build time. Safe to run on every deploy."""

    def add_arguments(self, parser):
        parser.add_argument(
            "--path", default=str(Path(settings.BASE_DIR).parent / "lastrelease.json")
        )

    @transaction.atomic
    def handle(self, *args, **opts):
        path = Path(opts["path"])
        if not path.exists():
            self.stdout.write(self.style.WARNING(f"No lastrelease file at {path}."))
            return

        # Never crash the whole release phase on a malformed file.
        try:
            raw = path.read_text(encoding="utf-8", errors="replace") or "{}"
            data = json.loads(raw)
        except (json.JSONDecodeError, OSError) as exc:
            self.stdout.write(self.style.ERROR(f"Invalid lastrelease file: {exc}"))
            return

        tag = _clean(data.get("tagName") or "")
        if not tag:
            self.stdout.write(self.style.WARNING("lastrelease has no tag; skipping."))
            return

        title = _clean(data.get("name") or tag)
        body = _clean(data.get("body") or "")

        # Idempotent on the business version (tag). Only create as DRAFT; never
        # overwrite admin-curated notes or flip an already-published record.
        # Values are passed as ORM parameters -> no SQL can be "broken" by the
        # note content, regardless of quotes, backslashes, $, ;, -- etc.
        release, created = Release.objects.get_or_create(
            business_version=tag,
            defaults={
                "github_tag": tag,
                "github_url": _clean(data.get("htmlUrl") or ""),
                "status": "draft",
                # English base content; admin adds other-language
                # ReleaseTranslation rows later.
                "title": title,
                "body": body,
            },
        )
        msg = "Created draft Release" if created else "Release already exists"
        self.stdout.write(self.style.SUCCESS(f"{msg}: {tag}"))
```

### Why this is clean and safe

- **Captured at build time**: `$GIT_TAG` and the cloned repo are present in the
  BUILD job — the `lastrelease` file is written there, with no new secrets
  beyond the existing `$GIT_PAT`. The build does not touch the runtime or the
  database.
- **No runtime coupling to GitHub**: during the RELEASE phase the runtime task
  only reads the local file baked into the image; it never calls the GitHub API.
  Works even if GitHub is unreachable.
- **Runs only in the RELEASE pipeline, once per release**: `load_release` is part
  of the `make migrate` chain, which executes only when the RELEASE pipeline
  deploys to the container runtime — not during build and not before the release
  runs.
- **Idempotent**: `get_or_create` on the tag means re-running the release (or
  restarting the task) with the same image does not duplicate or clobber admin
  edits. Only a brand-new tag creates a new draft.
- **Admin stays in control**: the command only ever writes a **draft**; the
  Django Admin sets the configuration version, curates multilanguage notes, and
  publishes (which then triggers the linked Notification).

### Note on when migrations run (and runtime task replicas)

Migrations and `load_release` run via `make migrate` **only in the RELEASE
pipeline on the container runtime**, once per release — the BUILD pipeline
cannot deploy. If the release step starts multiple containers concurrently
(e.g. several runtime replicas), run `make migrate` / `load_release` in a
**single dedicated release task / init container** rather than in every app
replica, to avoid concurrent runs. `get_or_create` is still race-safe for
duplicates (add a DB `unique` constraint on `business_version`), but a single
release-phase task is the cleaner pattern and is the standard way to run Django
migrations on a container runtime.

---

## Handling unsafe characters in release notes

GitHub release notes are **free-form Markdown** and can contain quotes
(`'`, `"`), backticks, `$`/`$()`, backslashes, semicolons, `--`, newlines, NUL
bytes, emoji/Unicode, and strings that *look* like SQL (e.g.
`'); DROP TABLE ...`). Each layer of the pipeline must treat the notes as
**untrusted data**. The risks are layer-specific — the mitigation differs by
layer, and only some of the "obvious" ones are real.

### 1. SQL create/update — NOT at risk (if you use the ORM)

Django's ORM (`get_or_create`, `update_or_create`, `save()`, querysets) uses
**parameterised queries**: field values are sent to the database as bound
parameters, never concatenated into the SQL string. A body containing
`'); DROP TABLE releases;--` is stored as that literal text; it cannot "break"
or inject SQL.

- **Do**: always write through the ORM / a DRF serializer.
- **Avoid**: `cursor.execute("... %s ..." % value)` or f-strings in raw SQL,
  `RawSQL`, or `.extra()` with interpolated note content. If raw SQL is ever
  unavoidable, pass values as parameters: `cursor.execute(sql, [value])`.

### 2. PostgreSQL NUL bytes (`\x00`) — real failure, strip them

Postgres **rejects** NUL bytes in `text`/`varchar`/`jsonb` columns even through
the ORM (`ValueError: A string literal cannot contain NUL (0x00) characters`).
Release notes occasionally contain them. Mitigation (done in both layers above):

- Build step strips `\x00` before serialising.
- `load_release` strips `\x00` again defensively via `_clean()` before `save`.

### 3. JSON validity — don't hand-build JSON from the notes

If the `lastrelease` file is assembled by string concatenation, special
characters can produce **invalid JSON** that fails to parse at release time.
Mitigations:

- Prefer `gh ... --json`, which emits correctly escaped JSON.
- The fallback writes raw notes to a file and lets Python's `json.dumps()`
  escape them — **the notes are never interpolated into shell or JSON by hand**.
- The build step **validates** the file with `json.load` before it ships; the
  `load_release` command wraps parsing in `try/except` so a bad file logs an
  error instead of crashing the release phase.

### 4. Shell interpolation in the pipeline — the biggest practical hazard

This is where free-form notes most easily break things (or inject commands). A
value like `` `rm -rf /` `` or `$(...)` is dangerous **only if** it reaches a
shell as code. Mitigations:

- Never do `NOTES="$(... )"` and then pass `$NOTES` as a command argument or
  embed it in a heredoc that isn't quoted.
- Write notes to a **file**; pass only the **tag** via a quoted env var
  (`TAG="$TAG"`); read the file inside Python. The hardened Step 1 above does
  exactly this (`/tmp/notes.txt` + `errors="replace"` + quoted `TAG` env).
- Use `set -euo pipefail` and always quote `"$VARS"`.

### 5. XSS at render time — sanitise on output, not on storage

The notes are HTML/Markdown that will be shown in Django admin and returned by
the DRF API to browsers. Stored content is inert; the risk is **rendering**
attacker-influenced HTML (`<script>`, `onerror=`, `javascript:` URLs).

- Store the raw/escaped content as-is (keeps it faithful and editable).
- **Sanitise when serving / rendering**: run the HTML through an allow-list
  sanitiser (`nh3`/`bleach`, or `markdown` with safe settings) in the DRF
  serializer's `get_body`, and rely on Django template auto-escaping where the
  value is not intentionally `mark_safe`d. The existing codebase stores Markdown
  in `TextField`s (`description_markdown`, FAQ content) without a bundled
  sanitiser, so adding `nh3`/`bleach` is a new, deliberate dependency for this
  less-trusted source.
- The admin TinyMCE field for curated translations should likewise be
  sanitised/validated on save.

### 6. Length / resource limits — defensive, optional

Release notes can be very large. Consider capping stored length (e.g. truncate
`body` to a sane maximum) to avoid oversized rows and slow API payloads, and to
blunt pathological inputs.

### Summary table

| Vector                         | Real risk? | Where mitigated                                   |
|--------------------------------|-----------|---------------------------------------------------|
| SQL injection / broken UPDATE  | No, via ORM | Use ORM parameterised queries (never raw interpolation) |
| Postgres NUL byte `\x00`       | Yes       | Strip in build step **and** `load_release._clean` |
| Invalid JSON file              | Yes       | `gh --json` / `json.dumps`; validate + `try/except` |
| Shell command injection        | Yes       | Notes to file, quote vars, no argv interpolation  |
| Stored XSS in rendered HTML    | Yes       | Sanitise on output (`nh3`/`bleach`) + auto-escape |
| Oversized content              | Minor     | Optional length cap on `body`                     |

---

## Rendering the flow diagram to A4

Mermaid has **no native "fit to A4" option** — it is embedded in Markdown and
the generated SVG sizes itself to the diagram content, not to a paper format.
To get an A4-filling result you **export** the diagram at A4 page dimensions.
This repo already has `mmdc` (the Mermaid CLI) available.

### Option A — A4 PDF (recommended, vector, no distortion)

`--pdfFit` scales the chart **proportionally** to fit the A4 page (fills the
height, small side margins, no stretching):

```bash
# Extract the first mermaid block (the flow diagram) into flow.mmd, then:
mmdc -i flow.mmd -o flow_a4.pdf -w 794 -H 1123 --pdfFit
# 794 x 1123 px ≈ A4 portrait at 96 dpi (210 x 297 mm).
```

### Option B — High-resolution A4 PNG

```bash
mmdc -i flow.mmd -o flow_a4.png -w 1240 -H 1754 -s 2
# 1240 x 1754 px ≈ A4 portrait at 150 dpi; -s 2 doubles the raster scale.
```

### One-liner: extract the flow diagram from this doc and export

```bash
awk '/^```mermaid/{n++;c=1;next} /^```/{c=0;next} c&&n==1{print}' \
  docs/doc/RELEASE_NOTIFICATION_DESIGN.md > /tmp/flow.mmd
mmdc -i /tmp/flow.mmd -o docs/doc/flow_a4.pdf -w 794 -H 1123 --pdfFit
```

### Notes

- The flow diagram's natural ratio (~1:2.3) is **taller** than A4 portrait
  (~1:1.41), so a proportional fit fills the page **height** and leaves side
  margins. That is expected; stretching to the full width would distort the
  boxes and text.
- To use **more of the page width** instead, reduce vertical depth rather than
  stretch the image — e.g. collapse adjacent stages, place the GitHub and CI/CD
  lanes side by side, or split into two sub-diagrams. Changing
  `flowchart TD` to `flowchart LR` makes it wide-and-short (better for **A4
  landscape**: `-w 1123 -H 794`).
- For printing from a Markdown viewer, exporting to PDF/PNG as above is more
  reliable than relying on the viewer's print-to-A4, which rarely scales
  embedded SVG to the page.

---

## Activities by area

### Backend activities

The backend work lives in a new `apps/notifications` Django app and reuses the
project's existing conventions end to end. It defines the `Release` and
`Notification` parent models (carrying the **English** base `title` / `body` /
`abstract` fields) together with their `ReleaseTranslation` /
`NotificationTranslation` children extending `BaseTranslationMixin`, plus the
`NotificationAudience` through-table and the per-user `NotificationRead` row —
all built on `UserTrackingMixin`, `TimestampMixin` and `SoftDeleteMixin`. On top
of the models it provides the Django Admin wiring (`TabularInline` +
`core.forms.TranslationForm` for per-language editing, TinyMCE on the HTML
bodies, `filter_horizontal` for audience groups, and a publish action), a
`post_save` signal that auto-creates the linked Notification when a Release is
published, the restricted DRF `NotificationViewSet` (audience- and
visibility-filtered queryset, language resolution via the prefetched
`translations` relation, and the single `acknowledge` action for read/dismiss),
a read-only `ReleaseViewSet` (published-only, with a `latest` action and the
same language resolution via a `LocalizedReleaseSerializer`),
the `load_release` management command on the `make migrate` chain, and a
`django_rq` job that flips scheduled notifications to `published` when
`publish_at` is reached. Database migrations, the `unique_together`
(parent, language) constraints and the `business_version` uniqueness constraint
round out the backend scope. There is **no email delivery** on the backend.

**Endpoints to expose** (all under the DRF router, authenticated):

| Method | Path                                    | Purpose                                                       |
|--------|-----------------------------------------|---------------------------------------------------------------|
| GET    | `/api/notifications/?lang=xx`           | List notifications visible to the user, localized to `lang`.  |
| GET    | `/api/notifications/{id}/?lang=xx`      | Retrieve a single notification, localized.                    |
| POST   | `/api/notifications/{id}/acknowledge/`  | Per-user tracking; body `{"action": "read" \| "dismiss"}`.    |
| GET    | `/api/releases/latest/?lang=xx`         | Retrieve the latest **published** release, localized.         |
| GET    | `/api/releases/{id}/?lang=xx`           | Retrieve a specific published release, localized.             |

**New models to create** (in `apps/notifications/models.py`):

| Model                     | Base / mixins                                             | Purpose                                                                                  |
|---------------------------|----------------------------------------------------------|------------------------------------------------------------------------------------------|
| `Release`                 | `UserTrackingMixin`, `TimestampMixin`, `SoftDeleteMixin`  | Release record; English base `title` / `body`, version + GitHub metadata, draft/published status. |
| `ReleaseTranslation`      | `BaseTranslationMixin`                                    | Non-English translations of a `Release`; FK `release` (`related_name="translations"`), `unique_together(release, language)`. |
| `Notification`            | `UserTrackingMixin`, `TimestampMixin`, `SoftDeleteMixin`  | Notification; nullable FK to `Release` (null ⇒ standalone), English base `title` / `abstract` / `body`, scheduling (`publish_at`), TTL (`expires_at`), status. |
| `NotificationTranslation` | `BaseTranslationMixin`                                    | Non-English translations of a `Notification`; FK `notification` (`related_name="translations"`), `unique_together(notification, language)`. |
| `NotificationAudience`    | `models.Model` (M2M through)                             | Joins `Notification` to `auth.Group` for role-based audience targeting.                  |
| `NotificationRead`        | `models.Model` (+ `date_created`)                        | Per-user read/dismiss state; FKs to `Notification` and `User`, `read_at`, `dismissed`, `unique_together(notification, user)`. |

### Frontend activities

The frontend consumes the restricted DRF API to surface notifications and
release notes to the authenticated user in their chosen language. It calls
`GET /api/notifications/?lang=xx` to fetch the audience-filtered, non-expired
feed, and `GET /api/notifications/{id}/?lang=xx` to retrieve a **specific
notification localized to a given language** (e.g. when opening one item or
re-fetching after a language switch); in both cases it passes the user's
language so the server returns a single localized payload rather than all
languages. It can also fetch the **latest public release** via
`GET /api/releases/latest/?lang=xx` (and a specific one via
`GET /api/releases/{id}/?lang=xx`) to show release notes / "what's new" content
— these endpoints return only **published** releases, localized the same way.
For each notification or release the UI renders the localized `title` /
`abstract` / `body` (sanitised HTML), and it is responsible for **persisting
user interactions**: when the user opens/reads a notification it must call
`POST /api/notifications/{id}/acknowledge/` with `{"action": "read"}`, and when
the user dismisses one it calls the same endpoint with `{"action": "dismiss"}`.
These calls create/update the per-user `NotificationRead` record so that read
and dismissed state is remembered across sessions and devices, and dismissed
items drop out of the active feed. No email or push channel is involved — the
in-app feed is the only delivery surface.

### CI/CD activities

The CI/CD work spans two pipelines on the proprietary CI/CD platform and must
keep their responsibilities separate. The **BUILD pipeline** checks out the
`$GIT_TAG`, and after the existing clone/checkout step runs an injection-safe
step that captures the git tag and GitHub release notes into a `lastrelease`
JSON file (preferring `gh ... --json`, with a Python `json.dumps()` fallback
that never interpolates notes through the shell and strips NUL bytes); the file
is baked into the Docker image via the existing `COPY . ./`, and the image is
pushed to the container registry — the build **never deploys to the runtime and
never applies migrations**. The **RELEASE pipeline** deploys that image to the
container runtime, where the `make migrate` chain runs **once per release** and
invokes the idempotent `load_release` command, which reads the baked-in file and
`get_or_create`s a **draft** `Release` (English base content only) with no
runtime GitHub calls. To stay safe under concurrent replicas, migrations and
`load_release` should run in a single dedicated release task / init container,
backed by the `business_version` uniqueness constraint. All platform-specific
details (registry, runtime, task orchestration) are intentionally generic so the
design is portable across CI/CD providers.

**Feature-branch triggers (no git tag / no GitHub release).** The pipeline can
also be triggered from a **feature branch** rather than from a tag — e.g. a
developer runs the BUILD (and optionally RELEASE) pipeline against a work branch
for a preview/QA environment. In that case there is **no `$GIT_TAG` and no
GitHub release**, so the canonical release artifacts the `lastrelease` capture
relies on simply do not exist. The design handles this gracefully and must not
fail the build:

- **Capture step (build time).** `$GIT_TAG` is empty/`none`, so the step falls
  back to `git describe --tags --abbrev=0`. On a feature branch with no
  reachable tag this returns nothing, the `gh release view` call is skipped (it
  is guarded by a non-empty tag), and **no `lastrelease.json` is written** (or an
  empty-tag file is written). This is expected, not an error — the build still
  succeeds and the image is produced normally.
- **Ingest step (release phase).** `load_release` is defensive: if the file is
  missing it logs `"No lastrelease file …"` and returns; if the file exists but
  has an empty `tagName` it logs `"lastrelease has no tag; skipping"` and
  returns. Either way **no `Release` row is created** from a feature-branch
  build, so preview/QA deployments never pollute the release catalogue with
  branch builds.
- **Consequence for the catalogue.** Only **tag/release-driven** builds create a
  draft `Release`; feature-branch builds are intentionally release-less. If a
  branch build *must* surface a placeholder (e.g. an internal "nightly"), set an
  explicit pipeline parameter (a synthetic version such as
  `0.0.0-<branch>-<shortsha>`) and pass it as the tag — but keep such synthetic
  entries out of the public `latest` endpoint by only ever creating them as
  **drafts** (the API already filters to `status = "published"`).
- **Idempotency still holds.** Because ingestion keys on `business_version`,
  re-running a feature-branch build (which produces no tag) remains a no-op, and
  a later real tagged release is unaffected.
