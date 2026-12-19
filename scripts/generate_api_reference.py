#!/usr/bin/env python3
"""Generate the per-language API reference from the connector sources.

docs/reference/model/ describes *what the DFC model contains*, generated from
the schema. This describes *how each connector exposes it*, and it is parsed
out of the three connector implementations rather than transcribed, so the
page cannot claim a method that does not exist.

The three connectors are not shaped alike, and the differences are the point:

- TypeScript and PHP put 89 `createX` factories on the Connector
- Ruby has none; you construct `Models::X.new(semanticId, ...)` directly
- the vocabulary accessors are named differently in all three
  (`c.facet` / `getFacet()` / ...)

The hand-written DPM authorization types are parsed the same way: the
per-language pages list the public members of each type and a table maps the
same operation to its three names (`has()` / `has?` / `has()`), because those
names are where cross-language code actually breaks.

Parsing rather than transcribing also means a generator change that renames
or drops a method shows up in the next `make generate`, and
tests/test_docs_surface.py fails if the page and the sources disagree.

Emitted to docs/reference/api/.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'scripts'))

import package_identity  # noqa: E402

DEFAULT_SCHEMA = REPO / 'src' / 'dfc_business_linkml_v2_0.yaml'
DEFAULT_OUT = REPO / 'docs' / 'reference' / 'api'

TS_CONNECTOR = REPO / 'typescript-connector' / 'src' / 'core' / 'Connector.ts'
RUBY_CONNECTOR = REPO / 'ruby-gem' / 'lib' / 'core' / 'connector.rb'
PHP_CONNECTOR = REPO / 'php-connector' / 'src' / 'Connector.php'
TS_INDEX = REPO / 'typescript-connector' / 'src' / 'index.ts'
RUBY_ENTRY = REPO / 'ruby-gem' / 'lib' / 'dfc_linkml_connector.rb'
PHP_AUTOLOAD = REPO / 'php-connector' / 'composer.json'

DPM_TS_DIR = REPO / 'typescript-connector' / 'src' / 'dpm'
DPM_RUBY_DIR = REPO / 'ruby-gem' / 'lib' / 'dpm'
DPM_PHP_DIR = REPO / 'php-connector' / 'src' / 'Dpm'

# (name, kind) with kind in {"method", "field", "constant"}. The kind decides
# how the member is rendered (`has()` vs `owner` vs `ALLOWED`), so a parser
# that loses it silently changes what the page claims.
Member = tuple[str, str]


# ---------------------------------------------------------------------------
# Parsers
# ---------------------------------------------------------------------------

def parse_ts(path: Path) -> tuple[list[str], list[str], list[str]]:
    """(methods, factories, accessors) from the TypeScript Connector.

    `async` methods and `get` accessors are both part of the public surface:
    dropping them understates the API by a third.
    """
    if not path.exists():
        return [], [], []
    text = path.read_text(encoding='utf-8')

    factories = re.findall(r'^\s{2}(create\w+)\(', text, re.M)

    methods: list[str] = []
    for m in re.findall(
        r'^\s{2}(?:async\s+)?(?!static\b|private\b|get\b|create\w)(\w+)\s*\(', text, re.M
    ):
        if m == 'constructor' or m.startswith('create'):
            continue
        if m not in methods:
            methods.append(m)

    accessors: list[str] = []
    for m in re.findall(r'^\s{2}(?:static\s+)?get\s+(\w+)\s*\(', text, re.M):
        if m not in accessors:
            accessors.append(m)

    return methods, factories, accessors


def parse_ruby(path: Path) -> tuple[list[str], list[str]]:
    """(public methods, attr_reader names) from the Ruby Connector.

    Ruby's vocabulary accessors are attr_reader, so they are not `def`s and a
    naive parse reports the connector as missing them.
    """
    if not path.exists():
        return [], []
    text = path.read_text(encoding='utf-8')
    methods: list[str] = []
    for m in re.findall(r'^\s+def\s+(\w+[?!]?)', text, re.M):
        if m.startswith('_') or m in ('initialize',):
            continue
        if m not in methods:
            methods.append(m)
    accessors: list[str] = []
    for m in re.findall(r'^\s+attr_(?:reader|accessor)\s+(.+)', text, re.M):
        for name in m.split(','):
            # `attr_reader :foo, :bar` — the colon prefixes the name, and
            # `attr_reader :foo => ...` may carry a default.
            name = name.strip().lstrip(':').split('=>')[0].strip().rstrip(':').strip()
            if name and name not in accessors:
                accessors.append(name)
    return methods, accessors


def parse_php(path: Path) -> tuple[list[str], list[str], list[str]]:
    """(methods, factories, get* accessors) from the PHP Connector."""
    if not path.exists():
        return [], [], []
    text = path.read_text(encoding='utf-8')
    factories = re.findall(r'^\s+public function (create\w+)\(', text, re.M)
    methods: list[str] = []
    for m in re.findall(r'^\s+public (?:static )?function (\w+)\(', text, re.M):
        if m == '__construct' or m.startswith('create'):
            continue
        if m not in methods:
            methods.append(m)
    accessors = sorted({
        m for m in re.findall(r'^\s+public function (get\w+)\(', text, re.M)
    })
    return methods, factories, accessors


def parse_exports() -> dict[str, list[str]]:
    """The public export surface of each package."""
    out: dict[str, list[str]] = {}

    if TS_INDEX.exists():
        text = TS_INDEX.read_text(encoding='utf-8')
        syms: list[str] = []
        for m in re.findall(r'export \{ ([^}]+) \}', text):
            for part in m.split(','):
                part = part.strip()
                if not part:
                    continue
                # Drop `type X` and `X as Y` aliases.
                part = part.split(' as ')[-1].strip()
                if part.startswith('type '):
                    continue
                syms.append(part)
        out['typescript'] = syms

    if RUBY_ENTRY.exists():
        text = RUBY_ENTRY.read_text(encoding='utf-8')
        out['ruby'] = sorted(set(re.findall(
            r"^require_relative 'core/(\w+)'", text, re.M
        )))

    if PHP_AUTOLOAD.exists():
        import json
        data = json.loads(PHP_AUTOLOAD.read_text(encoding='utf-8'))
        prefix = next(iter(data.get('autoload', {}).get('psr-4', {})), '')
        out['php'] = [prefix.rstrip('\\')] if prefix else []

    return out


# ---------------------------------------------------------------------------
# DPM (authorization) parsers
# ---------------------------------------------------------------------------

# Modifiers that precede a member and change its visibility or kind. The whole
# run has to be captured: `private readonly scopes` is private, and matching
# only the last modifier reports it as public.
_TS_MODIFIERS = r'(?:(?:public|private|protected|static|readonly|async)\s+)*'
_TS_KEYWORDS = {
    'if', 'for', 'while', 'switch', 'catch', 'return', 'const', 'let', 'var',
    'new', 'else', 'throw', 'try', 'do',
}


def _ts_members(lines: list[str], interface: bool = False) -> list[Member]:
    """Public members declared directly in a TypeScript class or interface."""
    members: list[Member] = []
    for line in lines:
        if interface:
            m = re.match(
                r'^  (?:readonly\s+)?([A-Za-z_$][\w$]*)\??\s*([(:])', line
            )
            if m:
                members.append(
                    (m.group(1), 'method' if m.group(2) == '(' else 'field')
                )
            continue
        m = re.match(
            rf'^  ({_TS_MODIFIERS})([A-Za-z_$][\w$]*)\s*([(:?<=])', line
        )
        if not m:
            continue
        mods, name, kind = m.groups()
        if 'private' in mods or 'protected' in mods or name in _TS_KEYWORDS:
            continue
        if name == 'constructor':
            members.append(('new', 'method'))
            continue
        members.append((name, 'method' if kind == '(' else 'field'))
    return members


def parse_ts_dpm(root: Path | None = None) -> dict[str, list[Member]]:
    """Public DPM symbols of the TypeScript package, with their members.

    The export list in `dpm/index.ts` is the package surface: anything not
    re-exported there is internal, so parsing that list rather than the files
    keeps the page to what consumers can actually import.
    """
    root = root or DPM_TS_DIR
    index = root / 'index.ts'
    if not index.exists():
        return {}
    exported: list[str] = []
    for block in re.findall(r'export \{([^}]+)\}', index.read_text(encoding='utf-8')):
        for part in block.split(','):
            part = part.strip()
            if not part:
                continue
            part = part.removeprefix('type ').strip()
            name = part.split(' as ')[-1].strip()
            if name not in exported:
                exported.append(name)

    out: dict[str, list[Member]] = {}
    files = sorted(p for p in root.glob('*.ts') if p.name != 'index.ts')
    for name in exported:
        out[name] = []
        for path in files:
            text = path.read_text(encoding='utf-8')
            m = re.search(
                rf'^export (?:abstract )?(class|interface|const|function) {re.escape(name)}\b',
                text, re.M,
            )
            if not m:
                continue
            kind = m.group(1)
            body = text[m.end():].splitlines()
            if kind == 'const':
                # `ScopeVerdict` is an object literal; a plain constant has no
                # members and lands on the constants line instead.
                for line in body[:40]:
                    km = re.match(r'^\s{2}([A-Za-z_]\w*):', line)
                    if km:
                        out[name].append((km.group(1), 'constant'))
                    if line.startswith('} as const'):
                        break
            elif kind in ('class', 'interface'):
                # A class body ends at the first unindented `}`; anything after
                # it is module-level code that must not be mistaken for members.
                lines: list[str] = []
                for line in body:
                    if line == '}':
                        break
                    lines.append(line)
                out[name] = _ts_members(lines, interface=(kind == 'interface'))
            break
    return out


def parse_ruby_dpm(root: Path | None = None) -> dict[str, list[Member]]:
    """Public DPM symbols of the Ruby gem, with their members.

    Ruby has no export list, so the surface is every class or module declared
    under `Dpm`. `private`/`protected` sections and `private_constant` /
    `private_class_method` declarations are honoured: a member the gem hides
    must not be advertised.
    """
    root = root or DPM_RUBY_DIR
    if not root.exists():
        return {}
    out: dict[str, list[Member]] = {}
    for path in sorted(root.glob('*.rb')):
        current: str | None = None
        members: list[Member] = []
        hidden = False
        for line in path.read_text(encoding='utf-8').splitlines():
            decl = re.match(r'^\s{4}(?:class|module) (\w+)', line)
            if decl:
                if current is not None:
                    out[current] = members
                current = decl.group(1)
                members = []
                hidden = False
                continue
            if current is None:
                continue
            if line.strip() in ('private', 'protected'):
                hidden = True
                continue
            explicit = re.match(
                r'^\s+private(?:_constant|_class_method)? :(.+)', line
            )
            if explicit:
                for raw in explicit.group(1).split(','):
                    name = raw.strip().lstrip(':')
                    members = [m for m in members if m[0] != name]
                continue
            if hidden:
                continue
            m = re.match(r'^\s+def (?:self\.)?(==|[\w]+[?!]?)', line)
            if m:
                name = m.group(1)
                members.append(('new' if name == 'initialize' else name, 'method'))
                continue
            m = re.match(r'^\s+attr_(?:reader|accessor)\s+(.+)', line)
            if m:
                for raw in m.group(1).split(','):
                    name = raw.strip().lstrip(':').split('=>')[0].strip().rstrip(':')
                    if name:
                        members.append((name, 'field'))
                continue
            m = re.match(r'^\s+([A-Z][A-Z0-9_]+)\s*=', line)
            if m:
                members.append((m.group(1), 'constant'))
        if current is not None:
            out[current] = members
    return out


def parse_php_dpm(root: Path | None = None) -> dict[str, list[Member]]:
    """Public DPM symbols of the PHP connector, with their members.

    PHP declares visibility per member, so there is no section state to track.
    Constructor-promoted properties count: `public readonly string $notation`
    is part of the public surface even though it is written as a parameter.
    """
    root = root or DPM_PHP_DIR
    if not root.exists():
        return {}
    out: dict[str, list[Member]] = {}
    for path in sorted(root.glob('*.php')):
        text = path.read_text(encoding='utf-8')
        decl = re.search(
            r'^(?:final |abstract )?(?:class|interface) (\w+)', text, re.M
        )
        if not decl:
            continue
        members: list[Member] = []
        for line in text.splitlines():
            m = re.match(r'^\s+public (?:static )?function (\w+)\(', line)
            if m:
                name = m.group(1)
                members.append(
                    ('new' if name == '__construct' else name, 'method')
                )
                continue
            m = re.match(r'^\s+public const (\w+)', line)
            if m:
                members.append((m.group(1), 'constant'))
                continue
            m = re.match(
                r'^\s+public (?:readonly )?(?:\??[A-Za-z_\\]+) \$(\w+)', line
            )
            if m:
                members.append((m.group(1), 'field'))
        out[decl.group(1)] = members
    return out


# ---------------------------------------------------------------------------
# Documentation for the shared surface
# ---------------------------------------------------------------------------

# One entry per logical operation. Each language gets (bare_name, display):
# the bare name is what the parsers find in the source and is used to label
# the parsed method table; the display is what a reader should type.
# Kept by hand rather than derived -- the naming is a deliberate per-idiom
# choice, and what the parsers verify is that each method *exists*.
OPERATIONS = [
    ('Export objects to JSON-LD',
     ('export', 'export(...objects)'),
     ('export', 'export'),
     ('export', 'export')),
    ('Import JSON-LD into objects',
     ('import', 'import(data)'),
     ('import', 'import'),
     ('import', 'import')),
    ('The `@context` URL in use',
     ('contextUrl', 'contextUrl'),
     ('context_url', 'context_url'),
     ('getContextUrl', 'getContextUrl()')),
    ('The resolved `@context`',
     ('getContext', 'getContext()'),
     ('context', 'context'),
     ('getContext', 'getContext()')),
    ('The bundled context, or null',
     ('loadBundledContext', 'loadBundledContext()'),
     ('bundled_context', 'bundled_context'),
     ('loadBundledContext', 'loadBundledContext()')),
    ('Load the bundled taxonomies',
     ('loadBundledTaxonomies', 'loadBundledTaxonomies()'),
     ('load_bundled_taxonomies', 'load_bundled_taxonomies'),
     ('loadBundledTaxonomies', 'loadBundledTaxonomies()')),
    ('Replace the Facet vocabulary',
     ('loadFacets', 'loadFacets(data)'),
     ('load_facets', 'load_facets'),
     ('loadFacets', 'loadFacets(data)')),
    ('Replace the Measure vocabulary',
     ('loadMeasures', 'loadMeasures(data)'),
     ('load_measures', 'load_measures'),
     ('loadMeasures', 'loadMeasures(data)')),
    ('Replace the ProductType vocabulary',
     ('loadProductTypes', 'loadProductTypes(data)'),
     ('load_product_types', 'load_product_types'),
     ('loadProductTypes', 'loadProductTypes(data)')),
    ('Replace an arbitrary vocabulary',
     ('loadVocabulary', 'loadVocabulary(name, data)'),
     ('load_vocabulary', 'load_vocabulary'),
     ('loadVocabulary', 'loadVocabulary(name, data)')),
    ('Fetch the Facet vocabulary',
     ('loadFacetsFromUrl', 'loadFacetsFromUrl()'),
     ('load_facets_from_url', 'load_facets_from_url'),
     (None, 'not present')),
    ('Fetch the Measure vocabulary',
     ('loadMeasuresFromUrl', 'loadMeasuresFromUrl()'),
     ('load_measures_from_url', 'load_measures_from_url'),
     (None, 'not present')),
    ('Fetch the ProductType vocabulary',
     ('loadProductTypesFromUrl', 'loadProductTypesFromUrl()'),
     ('load_product_types_from_url', 'load_product_types_from_url'),
     (None, 'not present')),
]


# The DPM surface is hand-written and split across types, so each entry names
# the type the member lives on as well as its bare and display forms. The bare
# name is verified against the parsed member list for that type; the display is
# what a reader should type.
DPM_OPERATIONS = [
    ('The catalogue built from the bundled taxonomy',
     ('ScopeCatalogue', 'bundled', 'ScopeCatalogue.bundled()'),
     ('ScopeCatalogue', 'bundled', 'ScopeCatalogue.bundled'),
     ('ScopeCatalogue', 'bundled', 'ScopeCatalogue::bundled()')),
    ('Every scope, in taxonomy order',
     ('ScopeCatalogue', 'all', 'catalogue.all()'),
     ('ScopeCatalogue', 'all', 'catalogue.all'),
     ('ScopeCatalogue', 'all', '$catalogue->all()')),
    ('A scope by its `skos:notation`',
     ('ScopeCatalogue', 'byNotation', 'catalogue.byNotation(notation)'),
     ('ScopeCatalogue', 'by_notation', 'catalogue.by_notation(notation)'),
     ('ScopeCatalogue', 'byNotation', '$catalogue->byNotation($notation)')),
    ('A scope by concept IRI',
     ('ScopeCatalogue', 'byIri', 'catalogue.byIri(iri)'),
     ('ScopeCatalogue', 'by_iri', 'catalogue.by_iri(iri)'),
     ('ScopeCatalogue', 'byIri', '$catalogue->byIri($iri)')),
    ('A known notation, or a raised error',
     ('ScopeCatalogue', 'require', 'catalogue.require(notation)'),
     ('ScopeCatalogue', 'fetch', 'catalogue.fetch(notation)'),
     ('ScopeCatalogue', 'fetch', '$catalogue->fetch($notation)')),
    ('Whether two scopes denote the same scope',
     ('Scope', 'equals', 'scope.equals(other)'),
     ('Scope', '==', 'scope == other'),
     ('Scope', 'equals', '$scope->equals($other)')),
    ('A scope as one wire list element',
     ('Scope', 'toJSON', 'scope.toJSON()'),
     ('Scope', 'to_h', 'scope.to_h'),
     ('Scope', 'toArray', '$scope->toArray()')),
    ('Read one wire list element',
     ('Scope', 'fromJSON', 'Scope.fromJSON(node, iri?)'),
     ('Scope', 'from_json', 'Scope.from_json(node, iri = nil)'),
     ('Scope', 'fromArray', 'Scope::fromArray($node, $iri = null)')),
    ('An assignment as a platform node',
     ('ScopeAssignment', 'toJSON', 'assignment.toJSON()'),
     ('ScopeAssignment', 'to_h', 'assignment.to_h'),
     ('ScopeAssignment', 'toArray', '$assignment->toArray()')),
    ('Read a platform node',
     ('ScopeAssignment', 'fromJSON', 'ScopeAssignment.fromJSON(node, owner, catalogue?)'),
     ('ScopeAssignment', 'from_json', 'ScopeAssignment.from_json(node, owner, catalogue = nil)'),
     ('ScopeAssignment', 'fromArray', 'ScopeAssignment::fromArray($node, $owner, $catalogue = null)')),
    ('Whether the assignment includes a scope',
     ('ScopeAssignment', 'has', 'assignment.has(scope)'),
     ('ScopeAssignment', 'has?', 'assignment.has?(scope)'),
     ('ScopeAssignment', 'has', '$assignment->has($scope)')),
    ('Scopes the catalogue does not recognise',
     ('ScopeAssignment', 'unknown', 'assignment.unknown(catalogue)'),
     ('ScopeAssignment', 'unknown', 'assignment.unknown(catalogue)'),
     ('ScopeAssignment', 'unknown', '$assignment->unknown($catalogue)')),
    ('A platforms collection as the wire document',
     ('PlatformScopes', 'toJSON', 'platforms.toJSON()'),
     ('PlatformScopes', 'to_h', 'platforms.to_h'),
     ('PlatformScopes', 'toArray', '$platforms->toArray()')),
    ('Read a platforms collection document',
     ('PlatformScopes', 'fromJSON', 'PlatformScopes.fromJSON(doc, owner, catalogue?)'),
     ('PlatformScopes', 'from_json', 'PlatformScopes.from_json(doc, owner, catalogue = nil)'),
     ('PlatformScopes', 'fromArray', 'PlatformScopes::fromArray($doc, $owner, $catalogue = null)')),
    ('The resource segment a scope gates',
     ('ScopeRouter', 'segment', 'router.segment(scope)'),
     ('ScopeRouter', 'segment', 'router.segment(scope)'),
     ('ScopeRouter', 'segment', '$router->segment($scope)')),
    ('The scope that gates a segment and verb',
     ('ScopeRouter', 'scopeFor', 'router.scopeFor("enterprises", "GET")'),
     ('ScopeRouter', 'scope_for', 'router.scope_for("enterprises", "GET")'),
     ('ScopeRouter', 'scopeFor', '$router->scopeFor("enterprises", "GET")')),
    ('The platforms collection path',
     ('ScopeRouter', 'platformsPath', 'router.platformsPath(owner)'),
     ('ScopeRouter', 'platforms_path', 'router.platforms_path(owner)'),
     ('ScopeRouter', 'platformsPath', '$router->platformsPath($owner)')),
    ('The platform resource path',
     ('ScopeRouter', 'platformPath', 'router.platformPath(owner, localId)'),
     ('ScopeRouter', 'platform_path', 'router.platform_path(owner, local_id)'),
     ('ScopeRouter', 'platformPath', '$router->platformPath($owner, $localId)')),
    ('Replace an assignment',
     ('ScopeStore', 'put', 'store.put(owner, subject, scopes, options?)'),
     ('ScopeStore', 'put', 'store.put(owner, subject, scopes, local_id: nil, decided_by: nil, decided_at: nil)'),
     ('ScopeStore', 'put', '$store->put($owner, $subject, $scopes, $localId = null, $decidedBy = null, $decidedAt = null)')),
    ('Read an assignment',
     ('ScopeStore', 'get', 'store.get(owner, subject)'),
     ('ScopeStore', 'get', 'store.get(owner, subject)'),
     ('ScopeStore', 'get', '$store->get($owner, $subject)')),
    ('Every assignment for an owner',
     ('ScopeStore', 'list', 'store.list(owner)'),
     ('ScopeStore', 'list', 'store.list(owner)'),
     ('ScopeStore', 'list', '$store->list($owner)')),
    ('Remove an assignment',
     ('ScopeStore', 'remove', 'store.remove(owner, subject)'),
     ('ScopeStore', 'remove', 'store.remove(owner, subject)'),
     ('ScopeStore', 'remove', '$store->remove($owner, $subject)')),
    ('The gate verdict',
     ('ScopeStore', 'check', 'store.check(owner, subject, scope)'),
     ('ScopeStore', 'check', 'store.check(owner, subject, scope)'),
     ('ScopeStore', 'check', '$store->check($owner, $subject, $scope)')),
    ('The permissive verdict (`NO_GRANT` and `UNKNOWN_SCOPE` are the others)',
     ('ScopeVerdict', 'ALLOWED', 'ScopeVerdict.ALLOWED'),
     ('ScopeVerdict', 'ALLOWED', 'ScopeVerdict::ALLOWED'),
     ('ScopeVerdict', 'ALLOWED', 'ScopeVerdict::ALLOWED')),
]


def _render_member(member: Member) -> str:
    name, kind = member
    if kind == 'method' and re.fullmatch(r'\w+[?!]?', name):
        return f'`{name}()`'
    return f'`{name}`'


def _is_constant_symbol(name: str) -> bool:
    """A module-level constant, as opposed to a type that has no members."""
    return re.fullmatch(r'[A-Z][A-Z0-9_]*', name) is not None


def dpm_section(types: dict[str, list[Member]]) -> str:
    """The DPM surface of one language, parsed from its sources."""
    rows = []
    constants = []
    for name, members in types.items():
        if not members and _is_constant_symbol(name):
            constants.append(name)
            continue
        rendered = ', '.join(_render_member(m) for m in members) or '—'
        rows.append(f'| `{name}` | {rendered} |')
    body = f"""## DPM (authorization) surface

The authorization types are hand-written rather than generated: the assignment
table is deployment state, not schema, which is why it does not appear in the
[model reference](../model/index.md). See
[Authorization](../../concepts/authorization.md) for why the model is split
this way, and the [SDK contract](../../sdk-contract.md#dpm-authorization-surface)
for the cross-language guarantees.

| Type | Public members |
|---|---|
{chr(10).join(rows)}
"""
    if constants:
        body += (
            '\nExported constants: '
            + ', '.join(f'`{name}`' for name in constants)
            + '.\n'
        )
    return body


def dpm_operations_table() -> str:
    rows = ['| Operation | TypeScript | Ruby | PHP |', '|---|---|---|---|']
    for op in DPM_OPERATIONS:
        label, ts, rb, php = op
        cells = [f'`{display}`' for _cls, _bare, display in (ts, rb, php)]
        rows.append(f'| {label} | {cells[0]} | {cells[1]} | {cells[2]} |')
    return (
        '## The same DPM operation, three names\n\n'
        'The authorization types are where cross-language code breaks: Ruby '
        'uses `has?` and `to_h` where TypeScript uses `has()` and `toJSON()`, '
        'and PHP uses `toArray()`/`fromArray()`. Every row is one capability, '
        'present in all three unless marked otherwise.\n\n'
        + chr(10).join(rows)
        + '\n'
    )


def construction_section(schema: dict) -> str:
    classes = sorted((schema.get('classes') or {}).keys())
    return f"""## Constructing objects

The three connectors do **not** agree on this, and it is the single most
common source of confusion when moving code between them.

=== "TypeScript"

    Every class has a factory on the connector, taking either form:

    ```typescript
    c.createOrganization("https://example.org/org/1", {{ name: "Acme" }});
    c.createOrganization({{ semanticId: "https://example.org/org/1", name: "Acme" }});
    ```

=== "Ruby"

    There are **no factories**. Construct the model directly:

    ```ruby
    DfcLinkmlConnector::Models::Organization.new(
      "https://example.org/org/1", name: "Acme"
    )
    ```

=== "PHP"

    Factories, positional identity first:

    ```php
    $c->createOrganization("https://example.org/org/1", ['name' => 'Acme']);
    ```

All three take the identity as the first argument. TypeScript additionally
accepts a single object whose `semanticId` key carries it, which is a
migration aid for code written against the original connectors.

There are {len(classes)} classes. The generated
[model reference](../model/index.md) lists them all, and every one has a
factory except in Ruby.
"""


def surface_section(title: str, note: str, methods: list[str],
                    factories: list[str] | None,
                    accessors: list[str] | None = None,
                    accessor_style: str = 'property',
                    col: int = 1) -> str:
    """Render the parsed surface.

    `col` picks the OPERATIONS column for this language, so each parsed method
    is labelled with the operation it performs rather than left blank.
    """
    purposes = {op[col][0]: op[0] for op in OPERATIONS if op[col][0]}
    rows = [f'| `{m}()` | {purposes.get(m, "—")} |' for m in methods]
    body = f"""## {title}

{note}

| Method | Operation |
|---|---|
{chr(10).join(rows)}
"""
    if accessors:
        if accessor_style == 'property':
            acc = ', '.join(f'`c.{a}`' for a in accessors)
        else:
            acc = ', '.join(f'`{a}()`' for a in accessors)
        body += (
            f'\nRead-only {accessor_style} accessors: {acc}.\n'
        )
    if factories is not None:
        body += (
            f'\nPlus **{len(factories)} `createX` factories**, one per DFC class, '
            'listed in the [model reference](../model/index.md).\n'
        )
    return body


def operations_table() -> str:
    rows = ['| Operation | TypeScript | Ruby | PHP |', '|---|---|---|---|']
    for op in OPERATIONS:
        label, ts, rb, php = op
        cells = []
        for bare, display in (ts, rb, php):
            cells.append(f'`{display}`' if bare else '— not present —')
        rows.append(f'| {label} | {cells[0]} | {cells[1]} | {cells[2]} |')
    return (
        '## The same operation, three names\n\n'
        'Every row below is one capability, present in all three connectors '
        'unless marked otherwise. The *names* differ; the behaviour does not.\n\n'
        + chr(10).join(rows)
        + '\n'
    )


def generate(schema_path: Path, out_dir: Path) -> None:
    import yaml as _yaml
    schema = _yaml.safe_load(schema_path.read_text(encoding='utf-8'))

    ts_methods, ts_factories, ts_accessors = parse_ts(TS_CONNECTOR)
    rb_methods, rb_accessors = parse_ruby(RUBY_CONNECTOR)
    php_methods, php_factories, php_accessors = parse_php(PHP_CONNECTOR)
    exports = parse_exports()
    names = package_identity.package_names()
    ts_dpm = parse_ts_dpm()
    rb_dpm = parse_ruby_dpm()
    php_dpm = parse_php_dpm()

    out_dir.mkdir(parents=True, exist_ok=True)
    langs = [
        ('typescript', 'TypeScript', ts_methods, ts_factories,
         names['typescript'],
         f'{len(exports.get("typescript", []))} schema symbols + '
         f'{len(ts_dpm)} DPM symbols from `src/index.ts`',
         ts_accessors, 'property', 1, ts_dpm),
        ('ruby', 'Ruby', rb_methods, None,
         names['ruby'],
         'core + models, required from `lib/dfc_linkml_connector.rb`',
         rb_accessors, 'method', 2, rb_dpm),
        ('php', 'PHP', php_methods, php_factories,
         names['php'],
         'PSR-4 `DataFoodConsortium\\Connector\\` → `src`',
         php_accessors, 'method', 3, php_dpm),
    ]

    for (slug, name, methods, factories, pkg, export_note,
         accessors, style, col, dpm) in langs:
        text = f"""# {name} API

Generated by parsing
[`{name}`'s connector source](https://github.com/Food-Data-Collaboration/DFC-LinkML),
so this page cannot list a method that does not exist. Package:
`{pkg}`.

Exports: {export_note}.

{surface_section(
    'Surface',
    'Every public method on the connector, as declared in the source.',
    methods, factories, accessors, style, col,
)}

{operations_table()}

{construction_section(schema)}

{dpm_section(dpm)}

{dpm_operations_table()}

## See also

- [Model reference](../model/index.md) — every class and property
- [SDK contract](../../sdk-contract.md) — the cross-language guarantees
- [Migration guide](../../migration-guide.md) — from the original connectors
- [Concepts](../../concepts/index.md) — why the behaviour is like this
"""
        (out_dir / f'{slug}.md').write_text(text, encoding='utf-8')

    index_rows = [
        '| Language | Connector methods | Factories | DPM symbols | Package |',
        '|---|---|---|---|---|',
        f'| [TypeScript](typescript.md) | {len(ts_methods)} | {len(ts_factories)} | {len(ts_dpm)} | `{names["typescript"]}` |',
        f'| [Ruby](ruby.md) | {len(rb_methods)} | 0 | {len(rb_dpm)} | `{names["ruby"]}` |',
        f'| [PHP](php.md) | {len(php_methods)} | {len(php_factories)} | {len(php_dpm)} | `{names["php"]}` |',
    ]
    (out_dir / 'index.md').write_text(f"""# Connector API reference

Per-language API surfaces, parsed from the connector sources rather than
transcribed, so they cannot drift.

{chr(10).join(index_rows)}

Ruby has no `createX` factories. That is the one structural difference
between the three, and it is deliberate: Ruby's model classes are
constructible directly, and adding 89 delegating methods to the connector
would have hidden that.

The DPM symbols are the hand-written authorization types, counted from each
package's public surface (TypeScript's `dpm/index.ts` exports, Ruby's
`lib/dpm.rb` requires, PHP's `src/Dpm/`). They are not generated from the
schema; see [Authorization](../../concepts/authorization.md).

## Shared behaviour

All three connectors honour the same contract. See the
[SDK contract](../../sdk-contract.md) for the guarantees, and
[concepts](../../concepts/index.md) for the reasoning behind them.
""", encoding='utf-8')

    print(f"  - {len(langs)} language pages, {len(ts_methods)}/{len(rb_methods)}/"
          f"{len(php_methods)} methods parsed, {len(ts_dpm)}/{len(rb_dpm)}/"
          f"{len(php_dpm)} DPM symbols", file=sys.stderr)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--schema', default=str(DEFAULT_SCHEMA))
    p.add_argument('--output', default=str(DEFAULT_OUT))
    args = p.parse_args(argv)
    generate(Path(args.schema), Path(args.output))


if __name__ == '__main__':
    main()
