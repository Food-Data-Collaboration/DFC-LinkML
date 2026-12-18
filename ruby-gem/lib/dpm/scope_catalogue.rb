# frozen_string_literal: true

require 'json'

module DfcLinkmlConnector
  module Dpm
    # The DFC authorisation scopes the connector knows about.
    #
    # The notation set is derived from the bundled v2.0.0 +scopes+ taxonomy, so
    # adding a scope upstream is picked up by regeneration rather than by
    # editing this file. The concept IRIs are versioned —
    # …/taxonomies/v2.0.0/scopes.rdf#ReadEnterprise — matching what the bundled
    # JSON-LD context's +dfc-s+ prefix expands to. The unversioned
    # …/taxonomies/scopes.rdf#ReadEnterprise form some older payloads carry is
    # still accepted by +by_iri+, but only the versioned form is minted: an
    # unversioned term follows whatever the default branch serves next (see
    # AGENTS.md "Versioned DFC URIs").
    class ScopeCatalogue
      # Namespace the taxonomy's scope concept IRIs live in. Versioned.
      IRI_BASE = 'http://w3id.org/dfc/taxonomies/v2.0.0/scopes.rdf#'.freeze

      # Compact and expanded forms, since the bundled JSON-LD uses the former.
      SKOS_CONCEPT = ['skos:Concept',
                      'http://www.w3.org/2004/02/skos/core#Concept'].freeze
      SKOS_NOTATION = ['skos:notation',
                       'http://www.w3.org/2004/02/skos/core#notation'].freeze
      private_constant :SKOS_CONCEPT, :SKOS_NOTATION

      # @return [Array<Scope>] every scope, in taxonomy order.
      attr_reader :all

      # The taxonomy shipped with the gem, as JSON-LD. Offline: nothing is fetched.
      def self.bundled_path
        File.expand_path('../../vocabularies/scope.jsonld', __dir__)
      end

      # The catalogue built from the taxonomy shipped with the gem.
      #
      # @return [ScopeCatalogue]
      # @raise [RuntimeError] when the bundled taxonomy is missing or empty
      def self.bundled
        graph = JSON.parse(File.read(bundled_path))['@graph']
        raise 'Bundled scope taxonomy has no @graph' unless graph.is_a?(Array)

        scopes = graph.select { |entry| concept?(entry) }
                      .map { |entry| from_concept(entry) }
                      .compact
        raise 'Bundled scope taxonomy declares no skos:Concept' if scopes.empty?

        new(scopes)
      end

      # @param scopes [Array<Scope>] every scope the catalogue should offer
      def initialize(scopes)
        @all = scopes.dup.freeze
        @by_notation = {}
        @by_iri = {}
        scopes.each do |scope|
          @by_notation[scope.notation] = scope
          iri_forms(scope.iri).each { |iri| @by_iri[iri] = scope }
        end
        @by_notation.freeze
        @by_iri.freeze
        freeze
      end

      # The versioned IRI plus its versionless legacy alias.
      #
      # Scopes minted before the taxonomy namespace was pinned carry the
      # unversioned …/taxonomies/scopes.rdf#… IRI; +by_iri+ still resolves
      # those. A different *version* is not aliased — a v3 IRI is a different
      # term.
      #
      # @param iri [String]
      # @return [Array<String>]
      def iri_forms(iri)
        alias_iri = iri.sub(%r{/taxonomies/v[^/]+/}, '/taxonomies/')
        alias_iri == iri ? [iri] : [iri, alias_iri]
      end
      private :iri_forms

      # Looks a scope up by its +skos:notation+.
      #
      # @param notation [String]
      # @return [Scope, nil]
      def by_notation(notation)
        @by_notation[notation.to_s]
      end

      # Looks a scope up by concept IRI.
      #
      # @param iri [String]
      # @return [Scope, nil]
      def by_iri(iri)
        @by_iri[iri.to_s]
      end

      # Whether the catalogue recognises this notation.
      #
      # @param notation [String]
      # @return [Boolean]
      def contains?(notation)
        @by_notation.key?(notation.to_s)
      end

      # The scope for this notation.
      #
      # @param notation [String]
      # @return [Scope]
      # @raise [ArgumentError] when the notation is not in the taxonomy
      def fetch(notation)
        by_notation(notation) or
          raise ArgumentError,
                "Unknown DFC scope #{notation.to_s.inspect}. " \
                "Known scopes: #{@by_notation.keys.join(', ')}"
      end

      def self.concept?(entry)
        entry.is_a?(Hash) &&
          Array(entry['@type']).any? { |type| SKOS_CONCEPT.include?(type) }
      end

      def self.from_concept(entry)
        notation = SKOS_NOTATION.map { |key| entry[key] }.compact.first
        return nil if notation.nil? || notation.to_s.empty?

        Scope.new(notation.to_s, IRI_BASE + notation.to_s)
      end
      private_class_method :concept?, :from_concept
    end
  end
end
