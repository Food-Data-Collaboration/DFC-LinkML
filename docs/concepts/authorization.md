# Authorization

What a platform is allowed to do with DFC data. This page is about the *data*
side: the scope vocabulary, the assignment relation, and why the SDK models
them the way it does. Token acquisition and the OIDC protocol layer are
separate, and are not in this release.

## Four things that are easy to conflate

Authorisation involves four different kinds of thing, and mixing them up is the
usual source of bugs:

| | What it is | Where it lives |
|---|---|---|
| Schema | What a thing *is* — the classes, their properties, their cardinalities | The LinkML schema, generated into the connectors |
| State | What a particular installation decided: which platform holds which scopes, and which grant backs that | Your store; modelled by hand in `dpm/` |
| Token | Who is calling, and what the issuer vouched for | OIDC; not in this release |
| Policy | Whether *this* request is allowed | Your code, typically a policy decision point |

Everything generated from the schema is schema. The DPM scope model is state.
Keeping them apart is why `ScopeAssignment` is a hand-written type rather than a
generated class: the assignment table differs per installation and per consent
decision, so generating it would conflate state with structure — the same error
as treating a missing cardinality restriction as evidence of multiplicity, see
[Cardinality](cardinality.md).

## Scope is a coarse gate

The DFC's own decisions say so. ADR-0009 (policy decision point) and ADR-0014
(scopes) both treat an OAuth scope as an API gate, not a permission:

- a request carrying a valid scope the platform was never granted is denied;
- a request carrying a grant that the scope set does not cover is denied.

So an assignment answers "may this platform reach this API at all", never "may
it read *this* order". `ScopeAssignment` exposes `has()` and `unknown()` for
exactly that gate; deciding individual operations stays in your policy layer.

## The model, in four types

The hand-written DPM types each own one question. None of them decides a
request; together they hold the state a decision needs.

| Type | Owns | Keyed on |
|---|---|---|
| `Scope` | One scope: its `skos:notation` and its concept IRI | The notation |
| `ScopeCatalogue` | The scope set, loaded from the bundled taxonomy | Notation and IRI indexes |
| `ScopeAssignment` | One platform's grant under one owner | `(owner, subject)` |
| `PlatformScopes` | An owner's whole platforms collection, as one document | The collection `@id` |

`owner` is the DFC Agent whose data is shared; `subject` is the holder of the
scopes. They are two different parties, which is why the pair is the key
rather than either one alone. `decidedBy` and `decidedAt` audit the consent
decision that produced the grant; they never grant anything themselves, and
they stay in your store rather than going on the wire.

## Storage fails closed

A store answers `check(owner, subject, scope)` with one of three verdicts, and
the distinction between them is the whole point:

| Verdict | Meaning |
|---|---|
| `allowed` | The subject holds this scope under this owner |
| `no-grant` | No assignment, or an assignment without this scope |
| `unknown-scope` | The catalogue does not recognise the notation — always a denial |

`unknown-scope` is a denial because a scope the catalogue cannot interpret
cannot be shown to permit anything. A store that treated it as permissive
would let a newer or misspelled notation through.

Storage failures are deliberately **not** a fourth verdict. An unreadable
file, a corrupt envelope or a database outage raises `ScopeStoreError`
(`ScopeStoreException` in PHP) rather than returning `no-grant`, because the
two need different responses: `no-grant` is an answer, an outage is not. A
store that collapsed them would turn an outage into a silent permission
decision. Fail closed and propagate the error.

`put` is the other half of failing closed: it rejects any scope the catalogue
does not recognise, so an unknown notation is never persisted in the first
place. An empty scope list is not an error — it is an explicit revocation, and
it has to be storable.

The bundled stores are references, not a production database. The file store
is last-write-wins and rewrites the whole envelope; the PDO store owns one
table. Both exist so the contract is executable, and both are shaped so a real
backend can replace them without changing callers.

## Routing is a table, not a derivation

The taxonomy gives the *set* of scopes. It does not say which endpoint each
one guards, and nothing in the ontology does: `ReadEnterprise` could plausibly
gate several paths. `ScopeRouter` therefore carries the mapping explicitly —
`ReadEnterprise`/`WriteEnterprise` → `enterprises` (GET/PUT),
`ReadProducts`/`WriteProducts` → `products`, `ReadOrders`/`WriteOrders` →
`orders` — keyed on the notation.

Two wrong shortcuts are worth naming, because both look reasonable:

- **Deriving the segment from the scope name.** `ReadEnterprise` →
  `enterprises` is a pluralisation rule that happens to work twice and fails
  on the third scope. It also silently accepts any scope a future taxonomy
  adds, with a made-up path.
- **Deriving it from `reachable_from`.** That relation describes where the
  concept sits in a taxonomy. It says nothing about HTTP.

The table is bound to the catalogue at construction, in both directions: a
shipped scope with no route fails, and a route naming a scope the catalogue
does not ship fails. Startup is the only cheap moment to notice that a
taxonomy bump added a scope, so that is where it fails.

Paths are `/enterprises/{owner}/platforms` and
`/enterprises/{owner}/platforms/{localId}`, with every character outside the
RFC 3986 unreserved set percent-encoded, so an owner or `localId` containing a
slash or a space cannot change the shape of the path.

## Identity: the notation, not the IRI

The six scopes are [`Scope`](../reference/model/Scope.md) concepts in the
[Scope vocabulary](vocabularies.md#the-bundled-copy), such as `ReadEnterprise`.
Each has both a `skos:notation` literal and a concept IRI, and the IRI is
versioned like every DFC term namespace:

```
http://w3id.org/dfc/taxonomies/v2.0.0/scopes.rdf#ReadEnterprise
```

That is exactly what the bundled JSON-LD context's `dfc-s` prefix expands
`dfc-s:ReadEnterprise` to; see
[context and versioning](context-and-versioning.md#every-dfc-namespace-is-versioned)
for why the version is in the namespace.

Two consequences follow, and the SDK handles both:

- Keying on the IRI would make a taxonomy version bump look like a revocation of
  every grant the platform has ever been given. The model keys on the notation
  and stores the IRI beside it, so the two can disagree without losing identity.
  `ScopeCatalogue.byIri` still resolves the legacy unversioned
  `…/taxonomies/scopes.rdf#…` form for payloads written before the pin, but
  only the versioned form is minted and a different version is not aliased.
- `ScopeAssignment` tolerates an element that carries only `dfc-t:scope` (the
  notation) and no `@id`; the catalogue fills the IRI from the notation rather
  than rejecting the element.

## Unknown scopes are surfaced, never dropped

```typescript
const assignment = ScopeAssignment.fromJSON(payload, owner, catalogue);
const unrecognised = assignment.unknown(catalogue);
```

Import keeps a scope it does not recognise and reports it. Dropping it silently
would be an authorisation decision made invisibly, which is the opposite of the
connectors' deliberate behaviour towards
[unknown predicates](validation.md#property-retention), where a lossy round trip
is documented and accepted. Here it is not acceptable, because the thing being
lost is the thing that grants access.

The same rule appears at the two later stages, so an unknown notation cannot
become permissive anywhere:

- `check()` answers `unknown-scope` rather than `no-grant`, so a caller can tell
  a misspelling or a newer taxonomy from a missing grant.
- `put()` refuses to store it at all.

Note the `owner` argument: it is the DFC Agent whose data is shared, and it
cannot be read off the platform node — the node's `@id` is the *subject*.

## The wire terms are a de-facto extension

The assignment relation is not in the DFC ontology. `dfc-t:hasAssignedScopes`,
`dfc-t:Scope` and `dfc-t:scope` are undeclared in the published Technical
Ontology, and the `dfc-t:` prefix in the reference client's context resolves to
a GitHub blob URL rather than the w3id namespace the rest of DFC uses.

They are a de-facto extension defined by
`Food-Data-Collaboration/data-sharing-module`, which is what the SDK has to
interoperate with, so the exact strings are pinned once in `DfcTerms` rather than
derived from the ontology.

## When ADR-0014 lands

ADR-0014 would rename every scope to `dfc:<domain>.<operation>`. It is still
*Proposed*, not Accepted, and the renaming needs a consortium release — the SDK
does not adopt it unilaterally. Because the notation is the key everywhere in
this model, adopting it later is a data change rather than a code change.

## See also

- [Vocabularies](vocabularies.md) — where the six scopes come from
- [Model reference](../reference/model/index.md) — the generated classes
- [Validation](validation.md) — what the connectors do and do not reject
- [SDK contract](../sdk-contract.md#dpm-authorization-surface) — the store and
  router API in all three languages
- [API reference](../reference/api/index.md) — the DPM types, parsed per language
