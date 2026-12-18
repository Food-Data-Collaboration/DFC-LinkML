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
- Internal: trait/entity interfaces other than the implemented API,
  `SemanticObject` registry mechanics.

## Deliberate differences from the original connectors

See `docs/migration-guide.md`. In short: array import, URL-string context,
89-class superset, no TypeScript domain methods, `Enterprise` kept as a
deprecated subclass.
