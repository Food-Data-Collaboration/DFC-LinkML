#!/usr/bin/env ruby
# frozen_string_literal: true

# Adapter for the DFC-LinkML Ruby connector (local lib).
# Subcommands:
#   capabilities            -> JSON classes/predicates map
#   export <scenario.json>  -> JSON-LD (reads scenario from file, writes to stdout)
#   import                  -> canonical summary (reads JSON-LD from stdin)

$LOAD_PATH.unshift(File.expand_path('../../../ruby-gem/lib', __dir__))

require 'json'
require 'tmpdir'
require 'dfc_linkml_connector'

subcommand = ARGV[0]

def normalize_refs(value)
  case value
  when Array
    value.map { |v| normalize_refs(v) }
  when Hash
    value['@id'] || value
  else
    value
  end
end

def capabilities
  classes = {}
  DfcLinkmlConnector::Core::SemanticObject.type_registry.each do |type, klass|
    probe = klass.new('_:probe')
    classes[type] = probe.registered_predicates.sort
  end
  puts JSON.pretty_generate(name: 'our-ruby', classes: classes)
end

# Canonical scenario param name => our-connector constructor kwarg.
PARAM_MAP = {
  'dfc-b:Order' => { 'orderNumber' => :orderNumber, 'orderedBy' => :orderedBy, 'hasPart' => :part },
  'dfc-b:OrderLine' => { 'name' => :name, 'quantity' => :quantity, 'concerns' => :concerns },
  'dfc-b:SuppliedProduct' => { 'name' => :name, 'description' => :description },
  'dfc-b:Enterprise' => { 'name' => :name, 'description' => :description, 'vatNumber' => :vatNumber },
  'dfc-b:Organization' => { 'name' => :name, 'description' => :description, 'vatNumber' => :vatNumber, 'hasAddress' => :address },
  'dfc-b:CatalogItem' => { 'sku' => :sku, 'references' => :references, 'offeredThrough' => :offeredThrough },
  'dfc-b:Price' => { 'vatRate' => :vatRate },
  'dfc-b:Offer' => { 'name' => :name, 'hasPrice' => :price },
  'dfc-b:Address' => {
    'street' => :street, 'city' => :city, 'postcode' => :postcode,
    'region' => :region, 'country' => :country, 'hasCountry' => :hasCountry,
  },
}.freeze

# Unwrap {"$ref": id} markers, including inside a list. Passing the wrappers
# through makes the connector serialise them as blank nodes.
def resolve_param_refs(value)
  return value['$ref'] if value.is_a?(Hash) && value.key?('$ref')
  return value.map { |v| resolve_param_refs(v) } if value.is_a?(Array)

  value
end

def export_scenario(path)
  spec = JSON.parse(File.read(path))
  connector = DfcLinkmlConnector::Core::Connector.new
  instances = spec['objects'].map do |obj|
    type = obj['type'].sub(%r{\Adfc-b:}, '')
    klass = DfcLinkmlConnector::Models.const_get(type)
    map = PARAM_MAP.fetch(obj['type'], {})
    params = {}
    (obj['params'] || {}).each do |canonical, value|
      kwarg = map[canonical]
      next unless kwarg
      params[kwarg] = resolve_param_refs(value)
    end
    klass.new(obj['semanticId'], **params)
  end
  result = instances.length == 1 ? connector.export(instances.first) : connector.export(*instances)
  puts result
end

def import_data
  jsonld = JSON.parse(STDIN.read)
  connector = DfcLinkmlConnector::Core::Connector.new
  objects = connector.import(jsonld)
  list = [objects].flatten
  result = list.length == 1 ? connector.export(list.first) : connector.export(*list)
  puts result
end

DPM = DfcLinkmlConnector::Dpm

def dpm_model(path)
  spec = JSON.parse(File.read(path))
  catalogue = DPM::ScopeCatalogue.bundled
  case spec['kind']
  when 'assignment'
    assignment = DPM::ScopeAssignment.from_json(
      spec['document'], spec['owner'], catalogue
    )
    {
      'kind' => 'assignment',
      'owner' => assignment.owner,
      'subject' => assignment.subject,
      'localId' => assignment.local_id,
      'scopes' => assignment.scopes.map(&:notation),
      'unknown' => assignment.unknown(catalogue).map(&:notation),
      'exported' => assignment.to_h
    }
  when 'collection'
    collection = DPM::PlatformScopes.from_json(
      spec['document'], spec['owner'], catalogue
    )
    {
      'kind' => 'collection',
      'owner' => collection.owner,
      'id' => collection.id,
      'subjects' => collection.assignments.map(&:subject),
      'assignments' => collection.assignments.map do |assignment|
        {
          'subject' => assignment.subject,
          'localId' => assignment.local_id,
          'scopes' => assignment.scopes.map(&:notation),
          'unknown' => assignment.unknown(catalogue).map(&:notation)
        }
      end,
      'unknown' => collection.unknown(catalogue).map(&:notation),
      'exported' => collection.to_h
    }
  else
    raise "Unknown DPM fixture kind: #{spec['kind']}"
  end
end

def dpm_routes(path)
  spec = JSON.parse(File.read(path))
  catalogue = DPM::ScopeCatalogue.bundled
  router = DPM::ScopeRouter.new(catalogue)
  {
    'routes' => DPM::ScopeRouter::ROUTES.map(&:dup),
    'segments' => catalogue.all.to_h { |scope| [scope.notation, router.segment(scope)] },
    'verbs' => catalogue.all.to_h { |scope| [scope.notation, router.verb(scope)] },
    'scopeFor' => (spec['scope_for'] || []).map do |item|
      {
        'segment' => item['segment'],
        'verb' => item['verb'],
        'notation' => router.scope_for(item['segment'], item['verb']).notation
      }
    end,
    'paths' => (spec['path_cases'] || []).map do |item|
      if item['kind'] == 'platforms'
        router.platforms_path(item['owner'])
      else
        router.platform_path(item['owner'], item['localId'])
      end
    end
  }
end

def dpm_scope(catalogue, notation)
  known = catalogue.by_notation(notation)
  DPM::Scope.new(notation, known ? known.iri : notation)
end

def dpm_assignment_summary(assignment)
  {
    'owner' => assignment.owner,
    'subject' => assignment.subject,
    'localId' => assignment.local_id,
    'scopes' => assignment.scopes.map(&:notation),
    'decidedBy' => assignment.decided_by,
    'decidedAt' => assignment.decided_at
  }
end

def classify_store_error(error)
  return 'store-error' if error.is_a?(DPM::ScopeStoreError)
  if error.message.include?('Cannot store unknown DFC scope')
    return 'unknown-scope'
  end

  'invalid-argument'
end

def run_store_steps(catalogue, steps)
  transcript = []
  steps.each do |step|
    store = yield
    begin
      case step['op']
      when 'put'
        scopes = (step['scopes'] || []).map { |n| dpm_scope(catalogue, n) }
        store.put(
          step['owner'], step['subject'], scopes,
          local_id: step['localId'],
          decided_by: step['decidedBy'],
          decided_at: step['decidedAt']
        )
        transcript << { 'op' => 'put', 'ok' => true }
      when 'get'
        assignment = store.get(step['owner'], step['subject'])
        transcript << {
          'op' => 'get',
          'assignment' => assignment.nil? ? nil : dpm_assignment_summary(assignment)
        }
      when 'list'
        transcript << {
          'op' => 'list',
          'subjects' => store.list(step['owner']).map(&:subject)
        }
      when 'remove'
        transcript << {
          'op' => 'remove',
          'removed' => store.remove(step['owner'], step['subject'])
        }
      when 'check'
        transcript << {
          'op' => 'check',
          'verdict' => store.check(step['owner'], step['subject'], step['scope'])
        }
      else
        raise "Unknown DPM store operation: #{step['op']}"
      end
    rescue StandardError => e
      transcript << { 'op' => step['op'], 'error' => classify_store_error(e) }
    end
  end
  transcript
end

def dpm_store(path)
  spec = JSON.parse(File.read(path))
  catalogue = DPM::ScopeCatalogue.bundled
  memory_store = DPM::InMemoryScopeStore.new(catalogue)
  memory = run_store_steps(catalogue, spec['steps']) { memory_store }
  file_result = Dir.mktmpdir('dfc-dpm-store-') do |dir|
    file = File.join(dir, 'scopes.json')
    run_store_steps(catalogue, spec['steps']) do
      DPM::FileScopeStore.new(file, catalogue)
    end
  end
  { 'memory' => memory, 'file' => file_result }
end

case subcommand
when 'capabilities'
  capabilities
when 'export'
  export_scenario(ARGV[1])
when 'import'
  import_data
when 'dpm-model'
  puts JSON.generate(dpm_model(ARGV[1]))
when 'dpm-routes'
  puts JSON.generate(dpm_routes(ARGV[1]))
when 'dpm-store'
  puts JSON.generate(dpm_store(ARGV[1]))
else
  warn "usage: our-ruby.rb {capabilities|export <scenario.json>|import|dpm-model <fixture.json>|dpm-routes <fixture.json>|dpm-store <fixture.json>}"
  exit 1
end
