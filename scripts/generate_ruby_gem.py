#!/usr/bin/env python3
"""
Ruby gem generator from LinkML schema.

Generates a complete Ruby gem with namespaced semantic objects.
Architecture:
- DfcLinkmlConnector::Core::SemanticObject - base class with type registry
- DfcLinkmlConnector::Core::Connector - instantiable connector (no singleton)
- DfcLinkmlConnector::Core::JsonLdSerializer
- DfcLinkmlConnector::Core::VocabularyLoader
- DfcLinkmlConnector::Models::* - all 85 model classes

Features:
- Versioned context URLs fetched at runtime via w3id redirects
- Type registry for JSON-LD import
- Import feature (shresolve @id references within document)

Usage:
    python3 generate_ruby_gem.py [--output DIR]
"""

import json
import re
import sys
import yaml
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cardinality  # noqa: E402
import package_identity  # noqa: E402
import preserve  # noqa: E402
import schema_meta  # noqa: E402

# Hand-written runtime trees inside the gem that regeneration must not touch.
# The gemspec ships lib/**/*.rb, so these are packaged automatically. The entry
# point lib/dpm.rb is a single file rather than a directory: it is preserved so
# the generated lib/dfc_linkml_connector.rb can require it (issues #42, #44).
PRESERVED_LIB_SUBTREES = ('lib/auth', 'lib/dpm', 'lib/dpm.rb')

# Hand-written lib entry points the generated main file requires. `lib/dpm` is
# the DPM scope model, `lib/auth` the OIDC layer; each ships as lib/<name>.rb.
HAND_WRITTEN_ENTRIES = ('auth', 'dpm')


def _present_hand_written_entries(output_dir) -> list:
    """Which of HAND_WRITTEN_ENTRIES actually ship, so the main file only requires them."""
    return [
        name for name in HAND_WRITTEN_ENTRIES
        if (output_dir / 'lib' / f'{name}.rb').exists()
    ]


def parse_schema(schema_path: str) -> dict:
    """Parse LinkML schema."""
    with open(schema_path, 'r') as f:
        schema = yaml.safe_load(f)
    return {
        'classes': schema.get('classes', {}),
        'slots': schema.get('slots', {}),
        'enums': schema.get('enums', {}),
        'prefixes': schema.get('prefixes', {}),
        'id': schema.get('id', ''),
        'name': schema.get('name', ''),
        'version': schema.get('version', '0.1.0'),
        'ontology_version': schema_meta.ontology_version(schema),
        'taxonomy_version': schema_meta.taxonomy_version(schema),
        'description': schema.get('description', ''),
    }


def to_snake_case(name: str) -> str:
    """Convert CamelCase to snake_case."""
    name = re.sub(r'(?<!^)(?=[A-Z])', '_', name)
    return name.lower()


def to_ruby_class_name(name: str) -> str:
    """Convert a LinkML class name to a valid Ruby class name."""
    name = re.sub(r'^DFC_BusinessOntology_', '', name)
    name = re.sub(r'^DFC_', '', name)
    parts = name.split('_')
    result = []
    for part in parts:
        if part[0].isupper() and len(part) > 1:
            result.append(part)
        else:
            result.append(part.capitalize())
    return ''.join(result)


def to_file_name(name: str) -> str:
    """Convert a Ruby class name to a file name (snake_case)."""
    name = re.sub(r'(?<!^)(?=[A-Z])', '_', name)
    return name.lower()


# has_-prefixed slots whose stripped form collides with a bare slot
# (e.g. has_quantity vs quantity). Those keep their prefix so both get
# distinct accessors. Computed from the schema in main().
_HAS_PREFIX_KEEP: set[str] = set()


def _init_has_prefix_keep(schema_data: dict) -> None:
    """Find has_-prefixed slots colliding with a bare slot of the same base."""
    global _HAS_PREFIX_KEEP
    by_base: dict[str, list[str]] = {}
    for slot in schema_data.get('slots', {}):
        by_base.setdefault(ruby_property_name(slot), []).append(slot)
    _HAS_PREFIX_KEEP = {
        s
        for owners in by_base.values()
        for s in owners
        if s.startswith('has') and any(not o.startswith('has') for o in owners)
    }


# Generated parent-class overrides (schema class name -> schema class name).
# Currently used for owl:equivalentClass handling: when Enterprise carries no
# slots of its own but Organization does (DFC v2.0), Enterprise is generated
# as a subclass of Organization so the deprecated class keeps the full API.
# Computed from the schema in main().
_PARENT_OVERRIDES: dict[str, str] = {}


def _own_slots(class_name: str, schema_data: dict) -> set[str]:
    """Slots owned by a class: explicit list plus domain matches (no inheritance)."""
    classes = schema_data['classes']
    slots = schema_data['slots']
    own = set(classes.get(class_name, {}).get('slots', []))
    for slot_name, slot_data in slots.items():
        domain = slot_data.get('domain', '')
        if isinstance(domain, list):
            matches = class_name in domain
        elif isinstance(domain, str):
            matches = domain == class_name
        else:
            matches = False
        if matches:
            own.add(slot_name)
    return own


def _init_parent_overrides(schema_data: dict) -> None:
    """Compute generated parent-class overrides from the schema."""
    global _PARENT_OVERRIDES
    _PARENT_OVERRIDES = {}
    classes = schema_data.get('classes', {})
    if ('Enterprise' in classes and 'Organization' in classes
            and not _own_slots('Enterprise', schema_data)
            and _own_slots('Organization', schema_data)):
        _PARENT_OVERRIDES['Enterprise'] = 'Organization'


def _enterprise_alias(schema_data: dict) -> dict[str, str]:
    """Legacy type aliases, derived from the schema.

    DFC v2.0 renamed Enterprise to Organization (the old class is a
    deprecated equivalentClass stub), so imports canonicalize it. Schemas
    where Enterprise owns slots its target lacks (v1.16) get no alias.
    """
    classes = schema_data.get('classes', {})
    if 'Enterprise' not in classes or 'Organization' not in classes:
        return {}
    if _own_slots('Enterprise', schema_data) - _own_slots('Organization', schema_data):
        return {}
    return {'dfc-b:Enterprise': 'dfc-b:Organization'}


def load_original_api() -> list[dict]:
    """Load canonical→original-v2 mapping for code-plane aliases.

    Returns [] when the file is absent so the generator stays usable
    standalone (no aliases emitted).
    """
    for p in ('config/dfc-original-api.yaml', '../config/dfc-original-api.yaml',
              '../../config/dfc-original-api.yaml'):
        if Path(p).exists():
            import yaml
            return yaml.safe_load(Path(p).read_text()).get('slots', [])
    print("Original API map not found; skipping code-plane aliases",
          file=sys.stderr)
    return []


def load_sdk_version(fallback: str) -> str:
    """The SDK version for the generated gem and version constants.

    config/dfc-release.yaml is the single source of truth, shared with
    scripts/tag_release.py. The schema's own `version` is the DFC ontology
    version, which is not the same thing — conflating them left the gem
    pinned at 2.0.0 while the TypeScript package moved on.
    """
    try:
        return package_identity.sdk_version()
    except package_identity.PackageIdentityError as exc:
        print(f"Release manifest has no usable sdk_version ({exc}); "
              f"using schema version {fallback}", file=sys.stderr)
        return fallback


def original_aliases_for_class(class_name: str, schema_data: dict,
                               api_slots: list[dict]) -> list[tuple[str, str]]:
    """Original-v2 reader/writer names to alias onto LinkML accessors.

    Returns (original, LinkML) pairs, skipping identical names and collisions
    where the original name already means something else on this class.
    Includes inherited slots (aliases work through inheritance too).
    """
    pred_to_prop: dict[str, str] = {}
    for slot_name, slot_data, _owner in get_all_slots_for_class(
            class_name, schema_data):
        pred_to_prop[predicate_for_slot(slot_name, slot_data)] = \
            ruby_property_name(slot_name)
    prop_names = set(pred_to_prop.values())
    aliases: list[tuple[str, str]] = []
    seen: set[str] = set()
    for entry in api_slots:
        ours = pred_to_prop.get(entry.get('predicate', ''))
        if not ours:
            continue
        for role in ('get', 'set'):
            official = (entry.get('ruby') or {}).get(role)
            if not official:
                continue
            target = ours + ('=' if role == 'set' else '')
            if official == target or official in seen:
                continue
            if official.rstrip('=') in prop_names:
                print(f"WARNING: not aliasing {official} on {class_name}: "
                      f"already an accessor", file=sys.stderr)
                continue
            seen.add(official)
            aliases.append((official, target))
    return aliases


def ruby_property_name(slot_name: str) -> str:
    """Convert a slot name to a Ruby accessor name (snake_case)."""
    name = slot_name
    if name.startswith('has') and slot_name not in _HAS_PREFIX_KEEP:
        name = name[3:]
    name = re.sub(r'(?<!^)(?=[A-Z])', '_', name)
    name = name.lower()
    if name.startswith('_'):
        name = name[1:]
    special = {
        'u_r_l': 'url',
        'v_a_tnumber': 'vat_number',
        'v_a_trate': 'vat_rate',
        'v_a_tstatus': 'vat_status',
        'enterprise_i_d': 'enterprise_id',
        'operator_i_d': 'operator_id',
    }
    return special.get(name, name)


def ruby_param_name(slot_name: str) -> str:
    """Convert a slot name to a Ruby keyword parameter name (camelCase)."""
    name = slot_name
    if name.startswith('has') and slot_name not in _HAS_PREFIX_KEEP:
        name = name[3:]
    name = re.sub(r'(?<!^)(?=[A-Z])', '_', name)
    name = name.lower()
    if name.startswith('_'):
        name = name[1:]
    special = {
        'u_r_l': 'url',
        'v_a_tnumber': 'vat_number',
        'v_a_trate': 'vat_rate',
        'v_a_tstatus': 'vat_status',
        'enterprise_i_d': 'enterprise_id',
        'operator_i_d': 'operator_id',
    }
    name = special.get(name, name)
    parts = name.split('_')
    return parts[0] + ''.join(p.capitalize() for p in parts[1:])


def get_class_hierarchy(class_name: str, classes: dict) -> list:
    """Get the inheritance chain for a class, from root to class."""
    chain = []
    current = class_name
    first = True
    while current:
        chain.append(current)
        if first and current in _PARENT_OVERRIDES:
            current = _PARENT_OVERRIDES[current]
        else:
            current = classes.get(current, {}).get('is_a', '')
        first = False
    chain.reverse()
    return chain


def get_all_slots_for_class(class_name: str, schema_data: dict):
    """Get all slots that apply to a class, including inherited ones."""
    classes = schema_data['classes']
    slots = schema_data['slots']
    hierarchy = get_class_hierarchy(class_name, classes)
    existing_class_names = set(classes.keys())

    seen = set()
    for cls in hierarchy:
        cls_slots = classes.get(cls, {}).get('slots', [])
        for slot_name, slot_data in slots.items():
            in_class_list = slot_name in cls_slots
            if in_class_list and slot_name not in seen:
                seen.add(slot_name)
                yield slot_name, slot_data, cls
            else:
                domain = slot_data.get('domain', '')
                if isinstance(domain, list):
                    matches = cls in domain
                elif isinstance(domain, str):
                    matches = domain == cls
                else:
                    matches = False
                if matches and slot_name not in seen:
                    seen.add(slot_name)
                    yield slot_name, slot_data, cls

        # For root classes, also include orphaned-domain slots
        # whose domain references only non-existent classes.
        is_root = not classes.get(cls, {}).get('is_a')
        if is_root:
            for slot_name, slot_data in slots.items():
                if slot_name in seen:
                    continue
                domain = slot_data.get('domain', '')
                if isinstance(domain, str):
                    orphaned = bool(domain) and domain not in existing_class_names
                elif isinstance(domain, list):
                    orphaned = len(domain) > 0 and all(d not in existing_class_names for d in domain)
                else:
                    orphaned = False
                if orphaned:
                    seen.add(slot_name)
                    yield slot_name, slot_data, cls


def get_data_properties(class_name: str, schema_data: dict) -> list:
    """Get data properties for a class (non-class-range slots)."""
    classes = schema_data['classes']
    props = []
    for slot_name, slot_data, owner in get_all_slots_for_class(class_name, schema_data):
        range_type = slot_data.get('range', '')
        if range_type and range_type not in classes:
            props.append((slot_name, slot_data, owner))
    return props


def get_object_properties(class_name: str, schema_data: dict) -> list:
    """Get object properties for a class (class-range slots)."""
    classes = schema_data['classes']
    props = []
    for slot_name, slot_data, owner in get_all_slots_for_class(class_name, schema_data):
        range_type = slot_data.get('range', '')
        if range_type in classes:
            props.append((slot_name, slot_data, owner))
    return props


def get_parent_ruby_class(class_data: dict) -> str:
    """Get the Ruby parent class name for a class."""
    parent = class_data.get('is_a', '')
    if not parent:
        return 'SemanticObject'
    return to_ruby_class_name(parent)


def rdf_prefix_for_class(class_name: str) -> str:
    """Get the RDF prefix for a class."""
    return f'dfc-b:{class_name}'


def predicate_for_slot(slot_name: str, slot_data: dict) -> str:
    """Compute the original JSON-LD predicate CURIE/URI for a slot.

    DFC business/technical ontology properties use the dfc-b/dfc-t prefixes;
    skos uses the skos prefix; other namespaces fall back to the full URI.
    """
    aliases = slot_data.get('aliases') or [slot_name]
    alias = aliases[0]
    namespace = schema_meta.annotation(slot_data, 'namespace') or ''
    if 'DFC_BusinessOntology' in namespace:
        return f'dfc-b:{alias}'
    if 'DFC_TechnicalOntology' in namespace:
        return f'dfc-t:{alias}'
    if 'skos/core' in namespace:
        return f'skos:{alias}'
    if namespace:
        return f'{namespace}{alias}'
    return f'dfc-b:{alias}'


def ruby_type_for_slot(slot_data: dict, schema_data: dict) -> str:
    """Determine the Ruby type annotation for a slot."""
    range_type = slot_data.get('range', 'string')
    classes = schema_data['classes']

    if range_type in classes:
        # Relationship slot: at runtime the value may be a URI string, an
        # embedded Hash, or a resolved model instance.
        return f'{to_ruby_class_name(range_type)}, String'
    elif range_type in ('float', 'decimal', 'double'):
        return 'Float'
    elif range_type in ('integer', 'int', 'NonNegativeInteger', 'PositiveInteger'):
        return 'Integer'
    elif range_type in ('boolean', 'bool'):
        return 'Boolean'
    else:
        return 'String'


def is_collection_property(slot_name: str, slot_data: dict, class_usage: dict = None) -> bool:
    """Determine if a property should be an array (collection).

    Delegates to `scripts/cardinality.py` so the three generators cannot
    drift apart; see that module for the resolution order.
    """
    return cardinality.is_collection_property(slot_name, slot_data, class_usage)


# ---------------------------------------------------------------------------
# File generators
# ---------------------------------------------------------------------------


def generate_semantic_object_base() -> str:
    """Generate the SemanticObject base class with type registry."""
    return '''# frozen_string_literal: true

require 'json'
require 'net/http'
require 'uri'

module DfcLinkmlConnector
  module Core
    # Base class for all DFC semantic objects.
    # Maintains a type registry for JSON-LD import.
    class SemanticObject
      @type_registry = {}

      class << self
        attr_reader :type_registry
      end

      attr_accessor :semanticId
      attr_accessor :semanticType

      def initialize(semanticId)
        @semanticId = semanticId
        @semanticType = nil
        @semanticProperties = {}
      end

      def registerSemanticProperty(predicate, &getter)
        prop = SemanticProperty.new(predicate, &getter)
        @semanticProperties[predicate] = prop
        prop
      end

      def registered_predicates
        @semanticProperties.keys
      end

      def registered_value(predicate)
        prop = @semanticProperties[predicate]
        prop&.getter&.call
      end

      def semantic_property_value(predicate)
        prop = @semanticProperties[predicate]
        prop&.getter&.call
      end

      def to_jsonld(context = nil)
        result = {
          "@context" => context || default_context,
          "@id" => @semanticId,
          "@type" => @semanticType,
        }

        @semanticProperties.each do |predicate, prop|
          value = prop.getter.call
          next if value.nil?

          if value.is_a?(Array)
            next if value.empty?
            if value.first.is_a?(SemanticObject)
              result[predicate] = value.map { |v| v.semanticId }
            else
              result[predicate] = value
            end
          elsif value.is_a?(SemanticObject)
            result[predicate] = value.semanticId
          elsif value.is_a?(Numeric) || value == true || value == false
            result[predicate] = value
          elsif value.is_a?(Hash)
            # Embedded blank node (e.g. original Price value object without
            # @id): keep as-is so it serializes to JSON-LD, not Ruby inspect.
            result[predicate] = value
          else
            result[predicate] = value.to_s
          end
        end

        result
      end

      def to_json(context = nil)
        JSON.generate(to_jsonld(context))
      end

      private

      def default_context
        Connector.default_context_url
      end

      class SemanticProperty
        attr_accessor :predicate
        attr_accessor :getter
        attr_accessor :valueSetter

        def initialize(predicate, &getter)
          @predicate = predicate
          @getter = getter
        end
      end
    end
  end
end
'''


def generate_vocabulary_loader(schema_data: dict) -> str:
    """Generate the VocabularyLoader class with versioned taxonomy URLs."""
    ontology_version = schema_data.get('ontology_version', '2.0.0')
    taxonomy_version = schema_data.get('taxonomy_version', '2.0.0')
    enum_names = list(schema_data.get('enums', {}).keys())

    enum_methods = ''
    for enum_name in enum_names:
        snake = to_snake_case(enum_name)
        enum_methods += f'''      def {snake}(key = nil)
        vocab = vocabulary("{enum_name}")
        key ? vocab[key] : vocab
      end

'''

    code = '''# frozen_string_literal: true

require 'json'
require 'net/http'
require 'uri'

module DfcLinkmlConnector
  module Core
    # Loads DFC SKOS vocabularies from JSON-LD files.
    # Supports fetching from versioned w3id URLs or loading local data.
    class VocabularyLoader
      TAXONOMY_BASE_URL = "https://w3id.org/dfc/taxonomies".freeze
      BUNDLED_DIR = File.expand_path("../../vocabularies", __dir__).freeze
      BUNDLED_FILES = {
        "Facet" => "facet.jsonld",
        "Measure" => "measure.jsonld",
        "ProductType" => "product_type.jsonld",
        "Scope" => "scope.jsonld",
        "VocabularyTerm" => "vocabulary_term.jsonld",
      }.freeze
      # Maps the taxonomy URL file name to the internal vocabulary key.
      # Keys are plural/lowercased URL segments (e.g. "facets") to match TS
      # VocabularyLoader.URL_TO_KEY and the w3id taxonomy URLs.
      URL_TO_KEY = {
        "facets" => "Facet",
        "measures" => "Measure",
        "producttypes" => "ProductType",
        "scopes" => "Scope",
        "vocabularyterms" => "VocabularyTerm",
      }.freeze

      def initialize(taxonomy_version: "__TAXONOMY_VERSION__", ontology_version: "__ONTOLOGY_VERSION__")
        @taxonomy_version = taxonomy_version
        @ontology_version = ontology_version
        @vocabularies = {}
      end

      def load_bundled(name)
        file = BUNDLED_FILES[name]
        return self unless file
        path = File.join(BUNDLED_DIR, file)
        return self unless File.exist?(path)
        load(name, JSON.parse(File.read(path)))
      end

      def load(name, json_data)
        concepts = {}
        json_data.fetch("@graph", []).each do |entry|
          types = entry["@type"]
          types = [types] unless types.is_a?(Array)
          is_concept = types&.any? { |t| t == "skos:Concept" || t == "http://www.w3.org/2004/02/skos/core#Concept" }
          next unless is_concept
          notation = extract_concept_key(entry)
          next unless notation
          concepts[notation] = entry
        end
        @vocabularies[name] = concepts
        self
      end

      private

      def extract_concept_key(entry)
        candidates = ["skos:notation", "http://www.w3.org/2004/02/skos/core#notation", "skos:prefLabel", "http://www.w3.org/2004/02/skos/core#prefLabel"]
        candidates.each do |field|
          value = entry[field]
          next if value.nil?
          return value if value.is_a?(String)
          if value.is_a?(Array)
            value.each do |item|
              return item if item.is_a?(String)
              if item.is_a?(Hash) && item["@value"].is_a?(String)
                return item["@value"]
              end
            end
          end
        end
        nil
      end

      public

      def load_from_url(name)
        url = "#{TAXONOMY_BASE_URL}/v#{@taxonomy_version}/#{name}.json"
        uri = URI(url)
        request = Net::HTTP::Get.new(uri)
        request["dfc-version"] = @ontology_version
        response = Net::HTTP.start(uri.hostname, uri.port, use_ssl: uri.scheme == "https") { |http| http.request(request) }
        raise "Failed to fetch taxonomy from #{url}: #{response.code}" unless response.is_a?(Net::HTTPSuccess)
        json_data = JSON.parse(response.body)
        key = URL_TO_KEY.fetch(name.downcase, name)
        load(key, json_data)
      end

      def vocabulary(name)
        @vocabularies[name] || {}
      end

ENUM_METHODS
    end
  end
end
'''

    code = code.replace('__TAXONOMY_VERSION__', taxonomy_version)
    code = code.replace('__ONTOLOGY_VERSION__', ontology_version)
    code = code.replace('ENUM_METHODS', enum_methods.rstrip())
    return code


def generate_connector_class(schema_data: dict) -> str:
    """Generate the Connector class (no singleton) with versioned context and import."""
    ontology_version = schema_data.get('ontology_version', '2.0.0')
    taxonomy_version = schema_data.get('taxonomy_version', '2.0.0')
    enum_names = list(schema_data.get('enums', {}).keys())

    context_url = f'https://w3id.org/dfc/ontology/v{ontology_version}/context/context_{ontology_version}.json'

    enum_methods = ''
    for enum_name in enum_names:
        snake = to_snake_case(enum_name)
        enum_methods += f'''      def {snake}
        @other_vocabularies["{enum_name}"] || @vocab_loader.vocabulary("{enum_name}")
      end

'''

    predicate_map_lines = []
    for slot_name, slot_data in schema_data.get('slots', {}).items():
        predicate_map_lines.append(f'      "{predicate_for_slot(slot_name, slot_data)}" => "{ruby_property_name(slot_name)}",')
    predicate_map_str = '\n'.join(predicate_map_lines)

    alias_lines = '\n'.join(
        f'      "{pred}" => "{target}",'
        for pred, target in sorted(_enterprise_alias(schema_data).items())
    )

    # Predicate local names (e.g. "hasBrand") whose has_ prefix is preserved
    # because the stripped form collides with a bare slot (see
    # _HAS_PREFIX_KEEP). Used by the _predicate_to_prop_name fallback so
    # URI-form predicates map to the same accessor as the CURIE form.
    # Both CamelCase locals and snake_case forms are listed so the fallback
    # matches regardless of which form the expanded predicate carries.
    keep_names: set[str] = set()
    for slot_name in _HAS_PREFIX_KEEP:
        slot_data = schema_data.get('slots', {}).get(slot_name, {})
        local = predicate_for_slot(slot_name, slot_data)
        for sep in ('#', ':', '/'):
            if sep in local:
                local = local.split(sep)[-1]
        keep_names.add(local)
        keep_names.add(ruby_property_name(slot_name))
    keep_lines = '\n'.join(
        f'        "{name}",'
        for name in sorted(keep_names)
    )

    code = '''# frozen_string_literal: true

require 'json'
require 'net/http'
require 'uri'
require_relative 'vocabulary_loader'
require_relative 'json_ld_serializer'
require_relative 'semantic_object'

module DfcLinkmlConnector
  module Core
    # Main connector for DFC data interchange.
    # Instantiate with specific ontology/taxonomy versions.
    #
    #   connector = Connector.new(ontology_version: "2.0.0", taxonomy_version: "2.0.0")
    #   connector.import(json_ld_string)
    #   connector.export(some_object)
    class Connector
      ONTOLOGY_BASE_URL = "https://w3id.org/dfc/ontology".freeze
      TAXONOMY_BASE_URL = "https://w3id.org/dfc/taxonomies".freeze
      BUNDLED_CONTEXT_DIR = File.expand_path("../../contexts", __dir__).freeze

      PREDICATE_MAP = {
__PREDICATE_MAP__
      }.freeze

      # Slots the ontology requires, per semantic type, with the predicate each
      # one serialises to. Every entry comes from an `rdfs:subClassOf` restriction
      # with `minimum_cardinality 1` -- all 42 DFC restrictions are singletons.
      # Consulted by #validate, which is opt-in: constructors stay permissive
      # because these would reject ordinary partial documents.
      REQUIRED_SLOTS = {
__REQUIRED_SLOTS__
      }.freeze

      TYPE_ALIASES = {
__TYPE_ALIASES__
      }.freeze

      # Predicate local names whose has_ prefix is preserved (e.g. "hasBrand"
      # vs "brand"). Mirrors ruby_property_name's _HAS_PREFIX_KEEP handling
      # so the _predicate_to_prop_name fallback agrees with PREDICATE_MAP.
      HAS_PREFIX_KEEP = [
__HAS_PREFIX_KEEP__
      ].freeze

      class << self
        def default_context_url
          @default_context_url ||= "__CONTEXT_URL__"
        end

        def default_context_url=(url)
          @default_context_url = url
        end

        # Original-connector migration aid: the original gem exposes a
        # singleton; ours is instantiable, this default instance covers
        # `Connector.instance` call sites.
        def instance
          @instance ||= new
        end
      end

      attr_reader :ontology_version, :taxonomy_version, :vocab_loader

      # Bundled v2.0.0 vocabularies are loaded unconditionally by design — the gem
      # ships only that version offline. Callers requesting a different
      # taxonomy_version must override via load_* or load_from_url.
      def initialize(ontology_version: "__ONTOLOGY_VERSION__", taxonomy_version: "__TAXONOMY_VERSION__")
        @ontology_version = ontology_version
        @taxonomy_version = taxonomy_version
        @vocab_loader = VocabularyLoader.new(taxonomy_version: taxonomy_version, ontology_version: ontology_version)
        @context = nil
        @facets = {}
        @measures = {}
        @product_types = {}
        @other_vocabularies = {}
        load_bundled_taxonomies
      end

      # Loads the taxonomies shipped with the gem (ruby-gem/vocabularies),
      # falling back to network fetches only when the bundled files are absent.
      def load_bundled_taxonomies
        facets = _bundled_json("Facet")
        measures = _bundled_json("Measure")
        product_types = _bundled_json("ProductType")
        scopes = _bundled_json("Scope")
        vocabulary_terms = _bundled_json("VocabularyTerm")
        load_facets(facets) if facets
        load_measures(measures) if measures
        load_product_types(product_types) if product_types
        load_vocabulary("Scope", scopes) if scopes
        load_vocabulary("VocabularyTerm", vocabulary_terms) if vocabulary_terms
        self
      end

      def context_url
        "#{ONTOLOGY_BASE_URL}/v#{@ontology_version}/context/context_#{@ontology_version}.json"
      end

      def context
        @context ||= _bundled_context || _fetch_context
      end

      # Loads the JSON-LD context shipped with the gem (ruby-gem/contexts).
      # Returns nil if no bundled context matches the requested version, so the
      # caller falls back to fetching it from the network.
      def bundled_context
        _bundled_context
      end

      def load_facets(json_data)
        @vocab_loader.load("Facet", json_data)
        @facets = _build_nested_hash(@vocab_loader.vocabulary("Facet"))
        @other_vocabularies["Facet"] = @facets
        self
      end

      def load_measures(json_data)
        @vocab_loader.load("Measure", json_data)
        @measures = _build_nested_hash(@vocab_loader.vocabulary("Measure"))
        @other_vocabularies["Measure"] = @measures
        self
      end

      def load_product_types(json_data)
        @vocab_loader.load("ProductType", json_data)
        @product_types = _build_nested_hash(@vocab_loader.vocabulary("ProductType"))
        @other_vocabularies["ProductType"] = @product_types
        self
      end

      def load_vocabulary(name, json_data)
        @vocab_loader.load(name, json_data)
        @other_vocabularies[name] = _build_nested_hash(@vocab_loader.vocabulary(name))
        self
      end

      def load_facets_from_url
        load_facets(_fetch_taxonomy_json("facets"))
      end

      def load_measures_from_url
        load_measures(_fetch_taxonomy_json("measures"))
      end

      def load_product_types_from_url
        load_product_types(_fetch_taxonomy_json("productTypes"))
      end

      def export(*objects)
        serializer = JsonLdSerializer.new(_safe_context, context_url)
        serializer.to_json(*objects)
      end
      #
      # Opt-in by design. A data-plane connector has to accept partially built
      # objects, and these restrictions are heavy enough that enforcing them in
      # the constructor would reject ordinary documents -- every Organization
      # would need a hasMainContact. See docs/concepts/cardinality.md for where
      # the constraint data comes from.
      #
      # @param objects [Array<SemanticObject>] objects to check
      # @return [Array<Hash>] one entry per missing required property
      # Reports properties the ontology requires and the object does not carry.
      #
      # Opt-in by design. A data-plane connector has to accept partially built
      # objects, and these restrictions are heavy enough that enforcing them in
      # the constructor would reject ordinary documents -- every Organization
      # would need a hasMainContact. See docs/concepts/cardinality.md for where
      # the constraint data comes from.
      #
      # @param objects [Array<SemanticObject>] objects to check
      # @return [Array<Hash>] one entry per missing required property
      def validate(*objects)
        issues = []
        objects.flatten.each do |object|
          next unless object.respond_to?(:semanticType)

          REQUIRED_SLOTS.fetch(object.semanticType, []).each do |slot, property, predicate|
            value = object.respond_to?(property) ? object.public_send(property) : nil
            next unless value.nil?

            issues << {
              semanticId: object.semanticId,
              semanticType: object.semanticType,
              slot: slot,
              predicate: predicate,
            }
          end
        end
        issues
      end

      # Import JSON-LD data and return SemanticObject instances.
      # Resolves @id references within the same document (shallow).
      def import(json_ld_data)
        data = json_ld_data.is_a?(String) ? JSON.parse(json_ld_data) : json_ld_data

        entries = data.is_a?(Array) ? data : (data["@graph"] || [data])

        objects_by_id = {}
        instances = []

        entries.each do |entry|
          semantic_id = entry["@id"]
          raw_type = entry["@type"]
          semantic_type = if raw_type.is_a?(Array)
            raw_type.find { |t| t.is_a?(String) && !t.start_with?("@") }
          else
            raw_type
          end
          next unless semantic_id && semantic_type

          semantic_type = TYPE_ALIASES[semantic_type] || semantic_type
          klass = SemanticObject.type_registry[semantic_type]
          next unless klass

          obj = klass.new(semantic_id)
          objects_by_id[semantic_id] = obj
          instances << obj
        end

        entries.each do |entry|
          semantic_id = entry["@id"]
          obj = objects_by_id[semantic_id]
          next unless obj

          entry.each do |key, value|
            next if key.start_with?("@")
            prop_name = _predicate_to_prop_name(key)
            next unless obj.respond_to?(:"#{prop_name}=")

            if value.is_a?(Array)
              resolved = value.map do |v|
                if v.is_a?(String) && (v.start_with?("http", "/") || v.start_with?("_:"))
                  objects_by_id[v] || v
                elsif v.is_a?(Hash) && v["@id"]
                  objects_by_id[v["@id"]] || v
                else
                  v
                end
              end
              obj.send(:"#{prop_name}=", resolved)
            elsif value.is_a?(String) && (value.start_with?("http") || value.start_with?("/") || value.start_with?("_:"))
              obj.send(:"#{prop_name}=", objects_by_id[value] || value)
            elsif value.is_a?(Hash) && value["@id"]
              obj.send(:"#{prop_name}=", objects_by_id[value["@id"]] || value)
            else
              obj.send(:"#{prop_name}=", value)
            end
          end
        end

        instances
      end

ENUM_METHODS
      private

      def _bundled_context
        file = "context_#{@ontology_version}.json"
        path = File.join(BUNDLED_CONTEXT_DIR, file)
        return nil unless File.exist?(path)
        JSON.parse(File.read(path))
      end

      def _bundled_json(name)
        file = VocabularyLoader::BUNDLED_FILES[name]
        return nil unless file
        path = File.join(VocabularyLoader::BUNDLED_DIR, file)
        File.exist?(path) ? JSON.parse(File.read(path)) : nil
      end

      def _safe_context
        context
      rescue => e
        warn "Warning: could not load JSON-LD context (#{e.message}); exporting without compaction."
        nil
      end

      def _fetch_context
        uri = URI(context_url)
        response = _http_get_follow_redirects(uri)
        raise "Failed to fetch context from #{context_url}: #{response.code}" unless response.is_a?(Net::HTTPSuccess)
        JSON.parse(response.body)
      rescue => e
        raise "Failed to load JSON-LD context: #{e.message}"
      end

      def _http_get_follow_redirects(uri, limit = 5)
        raise "Too many redirects fetching #{uri}" if limit.zero?
        request = Net::HTTP::Get.new(uri)
        request["dfc-version"] = @ontology_version
        response = Net::HTTP.start(uri.hostname, uri.port, use_ssl: uri.scheme == "https") { |http| http.request(request) }
        if response.is_a?(Net::HTTPRedirection) && response["location"]
          redirect_uri = URI.join(uri.to_s, response["location"])
          return _http_get_follow_redirects(redirect_uri, limit - 1)
        end
        response
      end

      def _fetch_taxonomy_json(name)
        url = "#{TAXONOMY_BASE_URL}/v#{@taxonomy_version}/#{name}.json"
        uri = URI(url)
        request = Net::HTTP::Get.new(uri)
        request["dfc-version"] = @ontology_version
        response = Net::HTTP.start(uri.hostname, uri.port, use_ssl: uri.scheme == "https") { |http| http.request(request) }
        raise "Failed to fetch taxonomy from #{url}: #{response.code}" unless response.is_a?(Net::HTTPSuccess)
        JSON.parse(response.body)
      end

      def _build_nested_hash(concepts)
        result = {}
        concepts.each do |key, concept|
          parts = key.split(/[_\\s]+/)
          current = result
          parts.each_with_index do |part, i|
            normalized = part.downcase.gsub(/[^a-z0-9]/, "_")
            if i == parts.length - 1
              current[normalized] = concept
            else
              current[normalized] ||= {}
              current = current[normalized]
            end
          end
        end
        result
      end

      def _predicate_to_prop_name(predicate)
        return PREDICATE_MAP[predicate] if PREDICATE_MAP.key?(predicate)

        name = predicate.dup
        if name.include?("#")
          name = name[(name.rindex("#") + 1)..-1]
        else
          colon_index = name.rindex(":")
          name = name[(colon_index + 1)..-1] if colon_index
        end
        # Keep the has_ prefix for colliding slots (e.g. hasBrand vs brand);
        # otherwise strip it to match ruby_property_name.
        unless HAS_PREFIX_KEEP.include?(name)
          if name.start_with?("has")
            name = name[3..-1]
          end
        end
        name = name.gsub(/([A-Z])/, "_\\\\1").downcase
        name.sub!(/^_/, "")
        name
      end
    end
  end
end
'''

    code = code.replace('__CONTEXT_URL__', context_url)
    code = code.replace('__ONTOLOGY_VERSION__', ontology_version)
    code = code.replace('__TAXONOMY_VERSION__', taxonomy_version)
    code = code.replace('ENUM_METHODS', enum_methods.rstrip())
    code = code.replace('__PREDICATE_MAP__', predicate_map_str.rstrip())

    # Required slots: {semanticType => [[slot, property, predicate], ...]}.
    # `cardinality.required_slots` walks the is_a chain so a subclass inherits
    # its ancestor's restriction with the nearest declaration winning.
    required_lines = []
    classes = schema_data.get('classes', {})
    all_slots = schema_data.get('slots', {})
    for class_name in sorted(classes):
        required = cardinality.required_slots(class_name, classes, all_slots)
        if not required:
            continue
        entries = ', '.join(
            f'["{slot}", "{ruby_property_name(slot)}", '
            f'"{predicate_for_slot(slot, all_slots[slot])}"]'
            for slot in sorted(required)
        )
        required_lines.append(f'        "dfc-b:{class_name}" => [{entries}],')
    code = code.replace('__REQUIRED_SLOTS__', '\n'.join(required_lines))
    code = code.replace('__TYPE_ALIASES__', alias_lines)
    code = code.replace('__HAS_PREFIX_KEEP__', keep_lines)
    return code


def generate_json_ld_serializer() -> str:
    """Generate the JSON-LD serializer class."""
    return '''# frozen_string_literal: true

require 'json'
require 'json/ld'

module DfcLinkmlConnector
  module Core
    # Serializes DFC semantic objects to JSON-LD.
    class JsonLdSerializer
      def initialize(context = nil, context_url = nil)
        @context = context
        @context_url = context_url
      end

      # Returns the JSON-LD document as a Hash with CURIE predicates
      # (uncompacted). Single objects are returned as-is; multiple objects
      # are wrapped in an @graph.
      def serialize(*objects)
        if objects.length == 1
          return _serialize_object(objects.first)
        end

        {
          "@context" => _context_iri,
          "@graph" => objects.map { |obj| _serialize_object(obj) },
        }
      end

      # Returns a compacted JSON-LD JSON string using the original context.
      # Falls back to the plain serialization when no context is available,
      # keeping the context URL so CURIE predicates stay expandable.
      def to_json(*objects)
        doc = serialize(*objects)
        inner = _inner_context
        if inner.nil?
          doc["@context"] ||= _context_iri
        else
          expanded = JSON::LD::API.expand(doc.merge("@context" => inner))
          doc = JSON::LD::API.compact(expanded, inner)
          doc["@context"] = _context_iri
        end
        JSON.pretty_generate(doc)
      end

      private

      def _context_iri
        @context_url || Connector.default_context_url
      end

      def _inner_context
        return nil if @context.nil?
        @context.is_a?(Hash) && @context.key?("@context") ? @context["@context"] : @context
      end

      def _serialize_object(obj)
        result = {
          "@id" => obj.semanticId,
          "@type" => obj.semanticType,
        }

        obj.instance_variable_get(:@semanticProperties).each do |predicate, prop|
          value = prop.getter.call
          next if value.nil?

          if value.is_a?(Array)
            next if value.empty?
            if value.first.is_a?(SemanticObject)
              result[predicate] = value.map { |v| v.semanticId }
            else
              result[predicate] = value
            end
          elsif value.is_a?(SemanticObject)
            result[predicate] = value.semanticId
          elsif value.is_a?(Hash)
            # Embedded blank node (e.g. original Price value object without
            # @id): keep as-is so it serializes to JSON-LD, not Ruby inspect.
            result[predicate] = value
          elsif value.is_a?(Numeric) || value == true || value == false
            result[predicate] = value
          elsif value.is_a?(String)
            result[predicate] = value
          else
            result[predicate] = value.to_s
          end
        end

        result
      end
    end
  end
end
'''


def generate_vocabulary_file(enum_name: str, enum_data: dict, schema_data: dict) -> str:
    """Generate a SKOS-style JSON-LD vocabulary file from an enum."""
    pv_data = enum_data.get('permissible_values', {})
    taxonomy_version = schema_data.get('taxonomy_version', '2.0.0')

    concepts = []
    for pv_name, pv_info in pv_data.items():
        meaning = pv_info.get('meaning', '')
        description = pv_info.get('description', pv_name)

        concept = {
            "@id": meaning if meaning else f"dfc-v:{pv_name}",
            "@type": ["skos:Concept"],
            "skos:prefLabel": description,
            "skos:notation": pv_name,
        }
        concepts.append(concept)

    vocab = {
        "@context": {
            "skos": "http://www.w3.org/2004/02/skos/core#",
            "dfc-v": f"http://w3id.org/dfc/taxonomies/v{taxonomy_version}/vocabulary.rdf#",
        },
        "@graph": [
            {
                "@id": f"dfc-v:{enum_name}",
                "@type": ["skos:ConceptScheme"],
                "skos:prefLabel": enum_name,
                "skos:hasTopConcept": [c["@id"] for c in concepts],
            }
        ] + concepts,
    }

    return json.dumps(vocab, indent=2, ensure_ascii=False)


def generate_semantic_model(class_name: str, class_data: dict, schema_data: dict,
                            api_slots: list[dict] | None = None) -> str:
    """Generate a semantic object model file wrapped in module namespace."""
    ruby_name = to_ruby_class_name(class_name)
    # Parent comes from the (possibly overridden) hierarchy so slot
    # inheritance and the extends clause always agree.
    hierarchy = get_class_hierarchy(class_name, schema_data['classes'])
    if len(hierarchy) > 1:
        parent_raw = to_ruby_class_name(hierarchy[-2])
    else:
        parent_raw = 'SemanticObject'
    description = class_data.get('description', '').replace("'", "'\\''")
    semantic_type = rdf_prefix_for_class(class_name)

    data_props = get_data_properties(class_name, schema_data)
    obj_props = get_object_properties(class_name, schema_data)

    parent = f"Core::{parent_raw}" if parent_raw == "SemanticObject" else parent_raw

    code = f'''# frozen_string_literal: true

# {description}
require_relative '../core/semantic_object'
'''

    if parent_raw != 'SemanticObject':
        parent_file = to_file_name(parent_raw)
        code += f"require_relative '{parent_file}'\n"

    code += f'''

module DfcLinkmlConnector
  module Models
    class {ruby_name} < {parent}
      SEMANTIC_TYPE = "{semantic_type}".freeze

'''

    all_props = []
    own_props_for_init = []
    seen_ruby_props = set()

    for slot_name, slot_data, owner in data_props:
        prop_name = ruby_property_name(slot_name)
        if prop_name in seen_ruby_props:
            continue
        seen_ruby_props.add(prop_name)
        rtype = ruby_type_for_slot(slot_data, schema_data)
        is_collection = False
        if owner == class_name:
            code += f'      # @return [{rtype}]\n'
            code += f'      attr_accessor :{prop_name}\n\n'
            own_props_for_init.append((slot_name, prop_name, slot_data, is_collection))
        all_props.append((slot_name, prop_name, slot_data, owner, is_collection))

    for slot_name, slot_data, owner in obj_props:
        prop_name = ruby_property_name(slot_name)
        if prop_name in seen_ruby_props:
            continue
        seen_ruby_props.add(prop_name)
        rtype = ruby_type_for_slot(slot_data, schema_data)
        is_collection = is_collection_property(slot_name, slot_data, cardinality.usage_for(schema_data, owner))
        if owner == class_name:
            if is_collection:
                code += f'      # @return [Array<{rtype}>]\n'
            else:
                code += f'      # @return [{rtype}]\n'
            code += f'      attr_accessor :{prop_name}\n\n'
            own_props_for_init.append((slot_name, prop_name, slot_data, is_collection))
        all_props.append((slot_name, prop_name, slot_data, owner, is_collection))

    inherited_props_for_init = [
        (slot_name, prop_name, slot_data, is_collection)
        for slot_name, prop_name, slot_data, owner, is_collection in all_props
        if owner != class_name
    ]

    all_params = []
    assignments = []
    registrations = []
    super_kwargs = []

    for slot_name, prop_name, slot_data, is_collection in inherited_props_for_init:
        param_name = ruby_param_name(slot_name)
        if is_collection:
            all_params.append(f'{param_name}: []')
        else:
            all_params.append(f'{param_name}: nil')
        super_kwargs.append(f'{param_name}: {param_name}')

    for slot_name, prop_name, slot_data, is_collection in own_props_for_init:
        param_name = ruby_param_name(slot_name)
        if is_collection:
            all_params.append(f'{param_name}: []')
            assignments.append(f'        @{prop_name} = {param_name}')
        else:
            all_params.append(f'{param_name}: nil')
            assignments.append(f'        @{prop_name} = {param_name}')
        registrations.append(f'        registerSemanticProperty("{predicate_for_slot(slot_name, slot_data)}", &method("{prop_name}")).valueSetter = method("{prop_name}=")')

    params_str = ', '.join(all_params)
    assignments_str = '\n'.join(assignments)
    registrations_str = '\n'.join(registrations)
    super_str = f'super(semanticId, {", ".join(super_kwargs)})' if super_kwargs else 'super(semanticId)'

    # Original-v2 reader/writer aliases (migration aid). attr_accessor
    # defines reader+writer before initialize, so alias_method is safe here.
    alias_lines = []
    for official, target in original_aliases_for_class(
            class_name, schema_data, api_slots or []):
        alias_lines.append(f'      alias_method :{official}, :{target}')
    alias_block = ""
    if alias_lines:
        alias_block = ("      # Original DFC v2 API aliases "
                       "(see config/dfc-original-api.yaml).\n"
                       + "\n".join(alias_lines) + "\n\n")
    code += f'''      # @param semanticId [String]
      # @param {params_str}
      def initialize(semanticId, {params_str})
        {super_str}
{assignments_str}
        self.semanticType = "{semantic_type}"
{registrations_str}
      end

{alias_block}'''

    code += '''      Core::SemanticObject.type_registry[SEMANTIC_TYPE] = self
    end
  end
end
'''

    return code


def generate_main_entry_point(schema_data: dict, hand_written=None) -> str:
    """Generate the main dfc_linkml_connector.rb entry point.

    `hand_written` names the lib/<name>.rb entry points actually present, so
    generating a gem that has none of them does not require a missing file.
    """
    class_names = sorted(schema_data.get('classes', {}).keys())
    requires = []
    for class_name in class_names:
        file_name = to_file_name(to_ruby_class_name(class_name))
        requires.append(f"require_relative 'models/{file_name}'")
    for entry in (hand_written or []):
        requires.append(f"require_relative '{entry}'")

    requires_str = '\n'.join(requires)
    schema_version = schema_data.get('version', '0.1.0')
    version = load_sdk_version(schema_version)
    ontology_version = schema_data.get('ontology_version', schema_version)
    taxonomy_version = schema_data.get('taxonomy_version', schema_version)

    return f'''# frozen_string_literal: true

require_relative 'core/semantic_object'
require_relative 'core/vocabulary_loader'
require_relative 'core/json_ld_serializer'
require_relative 'core/connector'

{requires_str}

module DfcLinkmlConnector
  VERSION = \'{version}\'
  ONTOLOGY_VERSION = \'{ontology_version}\'
  TAXONOMY_VERSION = \'{taxonomy_version}\'
end
'''


def generate_gemspec(schema_data: dict, gem_name: str) -> str:
    # The gem version is the SDK version from config/dfc-release.yaml, not the
    # schema's `version` (that is the DFC ontology version).
    version = load_sdk_version(schema_data.get('version', '0.1.0'))
    ontology_version = schema_data.get('ontology_version', version)
    taxonomy_version = schema_data.get('taxonomy_version', version)
    description = schema_data.get('description', 'DFC LinkML Connector')
    return f'''Gem::Specification.new do |spec|
  spec.name          = \'{gem_name}\'
  spec.version       = \'{version}\'
  spec.authors       = ["Data Food Consortium"]
  spec.email         = ["hello@fooddatacollaboration.org.uk"]
  spec.summary       = \'{description}\'
  spec.description   = \'Ruby semantic object connector for the Data Food Consortium (DFC) standard.\'
  spec.homepage      = "https://github.com/Food-Data-Collaboration/DFC-LinkML"
  spec.license       = "MIT"

  # LICENSE and README.md must ship: the MIT notice has to travel with the
  # gem for the licence to be enforceable.
  spec.files = Dir["lib/**/*.rb"] + Dir["vocabularies/**/*.jsonld"] \\
    + Dir["contexts/**/*.json"] + ["LICENSE", "README.md"]
  spec.require_paths = ["lib"]

  spec.add_dependency "json-ld", "~> 3.3"
  spec.add_dependency "rdf", "~> 3.3"

  spec.add_development_dependency "rake", "~> 13.0"
  spec.add_development_dependency "rspec", "~> 3.0"

  spec.required_ruby_version = ">= 2.7.0"

  spec.metadata = {{
    "rubygems_mfa_required" => "true",
    "source_code_uri" => "https://github.com/Food-Data-Collaboration/DFC-LinkML",
    "dfc_sdk_version" => "{version}",
    "dfc_ontology_version" => "{ontology_version}",
    "dfc_taxonomy_version" => "{taxonomy_version}"
  }}
end
'''


MIT_LICENSE_TEXT = '''MIT License

Copyright (c) 2026 Food Data Collaboration

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
'''


def generate_gemfile(gem_name: str) -> str:
    return f'''source 'https://rubygems.org'

gemspec
'''


def generate_readme(schema_data: dict, gem_name: str) -> str:
    class_count = len(schema_data.get('classes', {}))
    slot_count = len(schema_data.get('slots', {}))
    enum_count = len(schema_data.get('enums', {}))
    version = schema_data.get('version', '0.1.0')
    ontology_version = schema_data.get('ontology_version', version)
    taxonomy_version = schema_data.get('taxonomy_version', version)

    return f'''# {gem_name}

Ruby semantic object connector for the Data Food Consortium (DFC) standard.
Generated from LinkML schema v{version}.

Mimics the interface of [datafoodconsortium/connector-ruby](https://github.com/datafoodconsortium/connector-ruby)
but with full class and property coverage from the LinkML schema.

## Schema Overview

- **Classes**: {class_count}
- **Slots/Properties**: {slot_count}
- **Enumerations**: {enum_count}

## Installation

```ruby
gem '{gem_name}'
```

```bash
bundle install
```

## Usage

```ruby
require 'dfc_linkml_connector'

# Create a connector with specific versions
connector = DfcLinkmlConnector::Core::Connector.new(
  ontology_version: "{ontology_version}",
  taxonomy_version: "{taxonomy_version}"
)

# Load vocabularies from URLs (via w3id redirects)
connector.load_facets_from_url
connector.load_measures_from_url
connector.load_product_types_from_url

# Or load from local files
connector.load_facets(JSON.parse(File.read("vocabularies/facet.jsonld")))

# Create objects
tomato = DfcLinkmlConnector::Models::SuppliedProduct.new(
  "https://myplatform.com/tomato",
  name: "Tomato",
  description: "Awesome tomato",
  totalTheoreticalStock: 100
)

# Export to JSON-LD
jsonld = connector.export(tomato)
puts jsonld

# Import it back. import() raises on input that is not valid JSON, so a broken
# document surfaces as an exception rather than an empty array.
objects = connector.import(jsonld)
```

## Architecture

- **DfcLinkmlConnector::Core::Connector** - Main connector (instantiable, no singleton)
- **DfcLinkmlConnector::Core::SemanticObject** - Base class with type registry
- **DfcLinkmlConnector::Core::JsonLdSerializer** - JSON-LD serialization
- **DfcLinkmlConnector::Core::VocabularyLoader** - SKOS vocabulary loading
- **DfcLinkmlConnector::Models::*** - All 85 DFC model classes

## Vocabularies

- `vocabularies/facet.jsonld` - Product facets
- `vocabularies/measure.jsonld` - Measurement units
- `vocabularies/product_type.jsonld` - Product types

## License

MIT. The generated connectors are MIT licensed; the LinkML codebase that
generates them is licensed separately under AGPLv3 (see the repository root
`LICENSE`).
'''


def main():
    schema_paths = [
        'src/dfc_business_linkml_v2_0.yaml',
        '../src/dfc_business_linkml_v2_0.yaml',
        '../../src/dfc_business_linkml_v2_0.yaml',
    ]

    schema_path = None
    for p in schema_paths:
        if Path(p).exists():
            schema_path = p
            break

    if not schema_path:
        print("Error: Could not find schema file", file=sys.stderr)
        sys.exit(1)

    print(f"Loading schema: {schema_path}", file=sys.stderr)
    schema_data = parse_schema(schema_path)
    _init_has_prefix_keep(schema_data)
    if _HAS_PREFIX_KEEP:
        print(f"Keeping has_ prefix for colliding slots: {sorted(_HAS_PREFIX_KEEP)}", file=sys.stderr)
    _init_parent_overrides(schema_data)
    if _PARENT_OVERRIDES:
        print(f"Parent overrides: {_PARENT_OVERRIDES}", file=sys.stderr)
    api_slots = load_original_api()
    if api_slots:
        print(f"Original API aliases from: config/dfc-original-api.yaml "
              f"({len(api_slots)} slots)", file=sys.stderr)

    gem_name = package_identity.package_name("ruby")
    output_dir = Path("ruby-gem")

    # Hand-written runtime code (lib/auth, lib/dpm) lives inside the gem but is
    # not generated. Explicit allow-list — see scripts/preserve.py.
    preserved_lib = preserve.stash(output_dir, PRESERVED_LIB_SUBTREES)

    if output_dir.exists():
        import shutil
        # Preserve static vocabulary files (SKOS taxonomy exports) across regeneration.
        preserved_vocab = {}
        vocab_dir = output_dir / 'vocabularies'
        if vocab_dir.exists():
            for f in vocab_dir.glob('*.jsonld'):
                preserved_vocab[f.name] = f.read_text(encoding='utf-8')
        # Preserve bundled JSON-LD context files (ruby-gem/contexts) across
        # regeneration. They are hand-maintained, not produced from the schema,
        # but the generated connector loads them at runtime.
        preserved_contexts = {}
        context_dir = output_dir / 'contexts'
        if context_dir.exists():
            for f in context_dir.glob('*.json'):
                preserved_contexts[f.name] = f.read_text(encoding='utf-8')
        # Preserve hand-written rspec tests across regeneration.
        preserved_spec = {}
        spec_dir = output_dir / 'spec'
        if spec_dir.exists():
            for f in spec_dir.rglob('*'):
                if f.is_file():
                    preserved_spec[str(f.relative_to(output_dir))] = f.read_text(encoding='utf-8')
        shutil.rmtree(output_dir)
    else:
        preserved_vocab = {}
        preserved_contexts = {}
        preserved_spec = {}

    output_dir.mkdir()
    (output_dir / 'lib').mkdir()
    (output_dir / 'lib' / 'core').mkdir()
    (output_dir / 'lib' / 'models').mkdir()
    (output_dir / 'vocabularies').mkdir()

    # Restore before generating: lib/dfc_linkml_connector.rb requires the
    # hand-written entries, so lib/dpm.rb must exist when it is written.
    if preserved_lib.subtrees:
        count = preserved_lib.file_count
        names = ', '.join(preserved_lib.subtrees)
        preserved_lib.restore()
        print(f"  - {count} hand-written lib files preserved ({names})",
              file=sys.stderr)

    print(f"Generating gem: {gem_name}", file=sys.stderr)
    print(f"Classes: {len(schema_data['classes'])}", file=sys.stderr)
    print(f"Slots: {len(schema_data['slots'])}", file=sys.stderr)
    print(f"Enums: {len(schema_data['enums'])}", file=sys.stderr)

    print("\nGenerating core files...", file=sys.stderr)
    (output_dir / 'Gemfile').write_text(generate_gemfile(gem_name))
    print("  - Gemfile", file=sys.stderr)

    (output_dir / f'{gem_name}.gemspec').write_text(generate_gemspec(schema_data, gem_name))
    print(f"  - {gem_name}.gemspec", file=sys.stderr)

    (output_dir / 'README.md').write_text(generate_readme(schema_data, gem_name))
    print("  - README.md", file=sys.stderr)

    # The generated connectors are MIT; the LinkML codebase that generates
    # them is AGPLv3 (root LICENSE). Shipping the MIT text here is what lets
    # the gem be redistributed without a copyleft obligation on the consumer.
    (output_dir / 'LICENSE').write_text(MIT_LICENSE_TEXT)
    print("  - LICENSE", file=sys.stderr)

    (output_dir / '.gitignore').write_text('*.gem\n.bundle/\npkg/\nspec/examples.txt\nGemfile.lock\n')
    print("  - .gitignore", file=sys.stderr)

    (output_dir / 'Rakefile').write_text('require "bundler/gem_tasks"\nrequire "rspec/core/rake_task"\n\nRSpec::Core::RakeTask.new(:spec)\n\ntask default: :spec\n')
    print("  - Rakefile", file=sys.stderr)

    print("\nGenerating library files...", file=sys.stderr)

    (output_dir / 'lib' / 'core' / 'semantic_object.rb').write_text(generate_semantic_object_base())
    print("  - lib/core/semantic_object.rb", file=sys.stderr)

    (output_dir / 'lib' / 'core' / 'json_ld_serializer.rb').write_text(generate_json_ld_serializer())
    print("  - lib/core/json_ld_serializer.rb", file=sys.stderr)

    (output_dir / 'lib' / 'core' / 'vocabulary_loader.rb').write_text(generate_vocabulary_loader(schema_data))
    print("  - lib/core/vocabulary_loader.rb", file=sys.stderr)

    (output_dir / 'lib' / 'core' / 'connector.rb').write_text(generate_connector_class(schema_data))
    print("  - lib/core/connector.rb", file=sys.stderr)

    (output_dir / 'lib' / 'dfc_linkml_connector.rb').write_text(
        generate_main_entry_point(
            schema_data, _present_hand_written_entries(output_dir)))
    print("  - lib/dfc_linkml_connector.rb", file=sys.stderr)

    print("\nGenerating vocabulary files...", file=sys.stderr)
    if preserved_vocab:
        for name, content in preserved_vocab.items():
            (output_dir / 'vocabularies' / name).write_text(content, encoding='utf-8')
        print(f"  - {len(preserved_vocab)} vocabulary files preserved (static SKOS exports)", file=sys.stderr)
    else:
        vocab_count = 0
        for enum_name, enum_data in schema_data.get('enums', {}).items():
            content = generate_vocabulary_file(enum_name, enum_data, schema_data)
            file_name = to_snake_case(enum_name) + '.jsonld'
            (output_dir / 'vocabularies' / file_name).write_text(content, encoding='utf-8')
            vocab_count += 1
        print(f"  - {vocab_count} vocabulary files", file=sys.stderr)

    print("\nRestoring bundled context files...", file=sys.stderr)
    if preserved_contexts:
        (output_dir / 'contexts').mkdir(exist_ok=True)
        for name, content in preserved_contexts.items():
            (output_dir / 'contexts' / name).write_text(content, encoding='utf-8')
        print(f"  - {len(preserved_contexts)} context files preserved (static JSON-LD contexts)", file=sys.stderr)

    print("\nGenerating model classes...", file=sys.stderr)
    model_count = 0
    for class_name, class_data in schema_data.get('classes', {}).items():
        model_code = generate_semantic_model(class_name, class_data, schema_data,
                                               api_slots)
        ruby_name = to_ruby_class_name(class_name)
        file_name = to_file_name(ruby_name)
        (output_dir / 'lib' / 'models' / f'{file_name}.rb').write_text(model_code)
        model_count += 1
    print(f"  - {model_count} model files", file=sys.stderr)

    if preserved_spec:
        for rel_path, content in preserved_spec.items():
            target = output_dir / rel_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding='utf-8')
        print(f"  - {len(preserved_spec)} preserved spec files", file=sys.stderr)

    print(f"\nGem generated in: {output_dir}/", file=sys.stderr)
    print(f"To build: cd {output_dir} && gem build {gem_name}.gemspec", file=sys.stderr)


if __name__ == '__main__':
    main()
