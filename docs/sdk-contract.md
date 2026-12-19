# SDK contract

What application developers may depend on, per language. Everything not
listed here is internal and may change without notice. Generated files must
never be hand-edited — change the generator and regenerate (see
`docs/generation.md`).

Source of truth: DFC ontology `2.0.0` + taxonomies `2.0.0`
(`config/dfc-release.yaml`).

## Package lines and version pins

Registry package names carry the DFC `major.minor` line that the connector
implements, so a future breaking DFC release can publish a parallel package
line without overwriting what existing consumers depend on:

| SDK version | DFC line | TypeScript / JSR | RubyGems | Packagist |
|---|---|---|---|---|
| 3.0.0 | 2.0 | `@siol-data/linkml-connector-dfc-v2.0` | `dfc-linkml-connector-dfc-v2.0` | `siol-data/dfc-connector-dfc-v2.0` |
| ≤ 2.1.0 (legacy) | 2.0 | `@siol-data/linkml-connector` | `dfc-linkml-connector` | `siol-data/dfc-connector` |

The `v2.0` segment is derived from `dfc_ontology_version` at generation and
release time, and the release guard refuses to name a package when
`dfc_ontology_version` and `dfc_taxonomy_version` disagree on `major.minor`.
The legacy names remain installable for SDK ≤ 2.1.0 but receive no new
releases.

Every connector exposes the pinned versions at runtime:

| Language | SDK version | Ontology version | Taxonomy version |
|---|---|---|---|
| TypeScript | `SDK_VERSION` | `ONTOLOGY_VERSION` | `TAXONOMY_VERSION` |
| Ruby | `DfcLinkmlConnector::VERSION` | `DfcLinkmlConnector::ONTOLOGY_VERSION` | `DfcLinkmlConnector::TAXONOMY_VERSION` |
| PHP | `Connector::SDK_VERSION` | `Connector::ONTOLOGY_VERSION` | `Connector::TAXONOMY_VERSION` |

TypeScript exports its constants from the package entry point. RubyGems
records the pins in `spec.metadata` (`dfc_sdk_version`,
`dfc_ontology_version`, `dfc_taxonomy_version`) and Composer records them in
`extra.dfc` (`sdk_version`, `ontology_version`, `taxonomy_version`); JSR has
no package-metadata field, so the TypeScript constants are the registry-side
record. All of these are generated from `config/dfc-release.yaml` and the
schema annotations, never edited by hand.

## Common contract (all languages)

- **Construct**: `Organization`-family and product/flow classes take an id
  plus properties; child constructors forward all params to parents.
- **Connect**: relationship properties accept a model instance **or** a plain
  IRI string (unresolved reference).
- **Export**: objects → JSON-LD string; `@context` is always a URL string,
  never inlined.
- **Import**: JSON-LD string or object → **always an array**, even for a
  single `@graph` entry. Legacy `dfc-b:Enterprise` imports as
  `dfc-b:Organization`. Unknown types are skipped.
- **Shape preservation**: a single reference stays a scalar (never wrapped
  in a 1-element array) through import/export.
- **No network required** for construct/export/import with bundled data;
  taxonomy/context fetch methods are opt-in.

## DPM (authorization) surface

The Data Permission Module types are **hand-written**, not generated: the
assignment table is deployment state, so it does not appear in the model
reference. They ship in `dpm/` in each connector and are exported from the
package entry point. [Authorization](concepts/authorization.md) explains why
the model is split this way; the generated
[API reference](reference/api/index.md) lists every public member.

| Concept | TypeScript | Ruby | PHP |
|---|---|---|---|
| One scope, keyed on `skos:notation` | `Scope` | `Dpm::Scope` | `Dpm\Scope` |
| The scope set, from the bundled taxonomy | `ScopeCatalogue` | `Dpm::ScopeCatalogue` | `Dpm\ScopeCatalogue` |
| One platform's grant | `ScopeAssignment` | `Dpm::ScopeAssignment` | `Dpm\ScopeAssignment` |
| An owner's platforms collection | `PlatformScopes` | `Dpm::PlatformScopes` | `Dpm\PlatformScopes` |
| Scope → API path mapping | `ScopeRouter` | `Dpm::ScopeRouter` | `Dpm\ScopeRouter` |
| Storage contract | `ScopeStore` (interface) | `Dpm::ScopeStore` (base class) | `Dpm\ScopeStore` (interface) |
| Backend failure | `ScopeStoreError` | `Dpm::ScopeStoreError` | `Dpm\ScopeStoreException` |

Reference stores: `InMemoryScopeStore` and `FileScopeStore` in all three, plus
`PdoScopeStore` in PHP (any PDO driver; SQLite in the test suite). They are
references, not a production database — the file store is last-write-wins and
rewrites its whole envelope on every write.

### Store contract

`put(owner, subject, scopes, metadata?)`, `get(owner, subject)`,
`list(owner)`, `remove(owner, subject)`,
`check(owner, subject, scope)` — keyed on `(owner, subject)`.

- `put` rejects any scope the catalogue does not recognise and canonicalises
  the stored IRI from the catalogue. An empty list is a valid revocation.
- `check` returns `allowed`, `no-grant` or `unknown-scope`. `unknown-scope` is
  a denial: a scope the catalogue cannot interpret can never be permissive.
- A backend failure raises `ScopeStoreError` / `ScopeStoreException`. It is
  **not** a verdict, so an outage cannot be mistaken for "no grant". Fail
  closed and propagate it.

Metadata is `localId`, `decidedBy` and `decidedAt` — the last validated as an
ISO-8601 UTC timestamp in all three. None of it is serialized onto the wire;
it belongs to the store envelope, beside the assignment.

### Router

`ScopeRouter` binds the explicit scope → `(segment, verb)` table to the
catalogue and fails to construct if the two disagree in either direction: a
shipped scope with no route, or a route naming a scope the catalogue does not
ship. It builds `/enterprises/{owner}/platforms` and
`/enterprises/{owner}/platforms/{localId}`, percent-encoding every character
outside the RFC 3986 unreserved set.

### Added in 3.0.0

The whole DPM surface is new in 3.0.0, so there is nothing to migrate from.
`ScopeAssignment` takes `(owner, subject, scopes, metadata?)`; import takes
`fromJSON(node, owner, catalogue?)` / `from_json(node, owner, catalogue)` /
`fromArray($node, $owner, $catalogue)`. The **owner is required** and comes
from the request context; the subject is read from the platform node's `@id`.

## TypeScript — `@siol-data/linkml-connector-dfc-v2.0`

```ts
import { Connector, Organization, SuppliedProduct } from "@siol-data/linkml-connector-dfc-v2.0";
```

- `new Connector({ ontologyVersion?, taxonomyVersion? })`
- Factories accept both forms: `createX(semanticId, params?)` and the
  original-style `createX({ semanticId, ...params })`.
- Models expose **public fields** (`org.vatNumber = …`), plus `*Params` types.
- `await connector.export(...objects): Promise<string>`,
  `connector.import(data): SemanticObject[]`.
- `SemanticObject`, `JsonLdSerializer`, `VocabularyLoader` are public but
  advanced use; prefer `Connector`.
- DPM: `Scope`, `ScopeCatalogue`, `ScopeAssignment`, `PlatformScopes`,
  `ScopeRouter`, `InMemoryScopeStore`, `FileScopeStore` and the `ScopeVerdict`
  values are exported from the entry point, with `ScopeStore` and
  `ScopeAssignmentOptions` as types. `ScopeAssignment` takes
  `(owner, subject, scopes, { localId, decidedBy, decidedAt }?)`; `check()`
  returns a `ScopeVerdict` or throws `ScopeStoreError`.
- Internal: anything under `dist/` not re-exported from the package index.

## Ruby — `dfc-linkml-connector-dfc-v2.0`

```ruby
require "dfc_linkml_connector"
```

- `DfcLinkmlConnector::Core::Connector.new(ontology_version:, taxonomy_version:)`
  (all kwargs optional, default `2.0.0`); `Connector.instance` default-instance
  shim exists for original-style call sites.
- Models at `DfcLinkmlConnector::Models::*`, constructed as
  `X.new(semanticId, **kwargs)` (camelCase kwargs, all optional).
- `attr_accessor` snake_case accessors **plus** original-v2 `alias_method`
  names (`number=`→`order_number=`, …) generated from
  `config/dfc-original-api.yaml`.
- `connector.export(*objects): String`, `connector.import(json): Array`
  (always an array).
- DPM at `DfcLinkmlConnector::Dpm::*`: `ScopeAssignment.new(owner, subject,
  scopes, local_id: nil, decided_by: nil, decided_at: nil)`; `ScopeStore` is
  the base class, `check` returns a `ScopeVerdict` string and backend failure
  raises `ScopeStoreError`.
- Internal: `Core::SemanticObject` registry, serializer/loader internals.

## PHP — `siol-data/dfc-connector-dfc-v2.0`

```php
use DataFoodConsortium\Connector\Connector;
```

- `new Connector(ontologyVersion: '2.0.0', taxonomyVersion: '2.0.0')`
  (bundled taxonomies load in the constructor).
- Factories `createX(string $semanticId, array $params = [])`.
- Models expose uniform `getX()` / `setX()` (singular) and
  `getX()` / `setX()` / `addX()` / `removeX()` (collections); singulars also
  accept arrays, collections also accept scalars (shape preservation).
- `export(SemanticObject ...$objects): string`,
  `import(array|string $data): array` (always an array).
- Taxonomy getters (`getFacet()`, …) and `load*()` overrides; bundled
  `vocabularies/*.jsonld` + `contexts/*.json` ship offline data.
- DPM at `DataFoodConsortium\Connector\Dpm\*`: `ScopeAssignment` takes
  `($owner, $subject, $scopes, $localId = null, $decidedBy = null,
  $decidedAt = null)`; `ScopeStore` is the interface implemented by
  `AbstractScopeStore` subclasses, `check()` returns a `ScopeVerdict` constant
  and throws `ScopeStoreException`; `PdoScopeStore` needs the `pdo` extension
  and a driver.
- Internal: trait/entity interfaces other than the implemented API,
  `SemanticObject` registry mechanics.

## Deliberate differences from the original connectors

See `docs/migration-guide.md`. In short: array import, URL-string context,
89-class superset, no TypeScript domain methods, `Enterprise` kept as a
deprecated subclass.
