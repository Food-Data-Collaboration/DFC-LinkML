# frozen_string_literal: true

module DfcLinkmlConnector
  module Dpm
    # The platforms a DFC Agent has shared data with, and the scopes assigned
    # to each.
    #
    # This is the reference DPM client's GET collection document:
    # {"@id" => "<platforms URL>", "dfc-t:platforms" => {"@type" => "rdf:List",
    # "@list" => [<platform node> …]}}. +owner+ is the DFC Agent whose data is
    # shared; it is context carried in the document URL, not a property of the
    # nodes, and is therefore required on construction and on import.
    class PlatformScopes
      # @return [String] DFC Agent whose data is shared.
      attr_reader :owner

      # @return [String] +@id+ of the platforms collection document.
      attr_reader :id

      # @return [Array<ScopeAssignment>] the per-platform assignments, in document order.
      attr_reader :assignments

      # @param owner [String] DFC Agent whose data is shared
      # @param id [String] +@id+ of the platforms collection document
      # @param assignments [Array<ScopeAssignment>] one assignment per platform
      def initialize(owner, id, assignments)
        @owner = require_non_empty(owner, 'owner')
        @id = require_non_empty(id, 'id')
        unless assignments.is_a?(Array) &&
               assignments.all? { |assignment| assignment.is_a?(ScopeAssignment) }
          raise ArgumentError, 'PlatformScopes assignments must be an array of ScopeAssignment'
        end
        mismatched = assignments.find { |assignment| assignment.owner != @owner }
        if mismatched
          raise ArgumentError,
                "PlatformScopes assignment owner #{mismatched.owner.inspect} " \
                "does not match collection owner #{@owner.inspect}"
        end

        @assignments = assignments.dup.freeze
        freeze
      end

      # The scopes in this collection that the catalogue does not recognise.
      #
      # Nothing is dropped on import; this surfaces unknown scopes across every
      # platform so a caller can reject or forward them.
      #
      # @param catalogue [ScopeCatalogue]
      # @return [Array<Scope>]
      def unknown(catalogue)
        assignments.flat_map { |assignment| assignment.unknown(catalogue) }
      end

      # This collection as the DPM wire document.
      #
      # @return [Hash] {"@id" => id, "dfc-t:platforms" => {"@type" => "rdf:List", "@list" => […]}}
      def to_h
        {
          '@id' => id,
          DfcTerms::PLATFORMS => {
            '@type' => DfcTerms::RDF_LIST,
            '@list' => assignments.map(&:to_h)
          }
        }
      end

      # Reads a DPM platforms collection document.
      #
      # Every element of the +dfc-t:platforms+ list must be a platform node;
      # the platform's +@id+ becomes the assignment's subject. Unknown scopes
      # are kept and reported by #unknown.
      #
      # @param doc [Hash] the collection document
      # @param owner [String] DFC Agent whose data is shared (context, not on the wire)
      # @param catalogue [ScopeCatalogue, nil] used to resolve scope nodes missing an +@id+
      # @return [PlatformScopes]
      # @raise [ArgumentError] when the document, owner or collection +@id+ is malformed
      def self.from_json(doc, owner, catalogue = nil)
        raise ArgumentError, "Not a DPM platforms document: #{doc.inspect}" unless doc.is_a?(Hash)

        id = doc['@id']
        unless id.is_a?(String) && !id.empty?
          raise ArgumentError,
                'PlatformScopes.from_json needs the platforms collection @id: the document carries none'
        end

        relation = doc[DfcTerms::PLATFORMS]
        if relation.nil?
          raise ArgumentError,
                "DPM platforms document carries no #{DfcTerms::PLATFORMS.inspect}: #{doc.inspect}"
        end

        list = unwrap_list(relation)
        assignments = list.map { |item| ScopeAssignment.from_json(item, owner, catalogue) }
        new(owner, id, assignments)
      end

      def to_s
        "PlatformScopes(#{owner}: #{assignments.length} platforms)"
      end

      def self.unwrap_list(relation)
        return relation if relation.is_a?(Array)
        unless relation.is_a?(Hash)
          raise ArgumentError, "#{DfcTerms::PLATFORMS.inspect} must be an rdf:List: #{relation.inspect}"
        end

        if relation.key?('@type') && relation['@type'] != DfcTerms::RDF_LIST
          raise ArgumentError,
                "#{DfcTerms::PLATFORMS.inspect} @type must be #{DfcTerms::RDF_LIST.inspect}: " \
                "#{relation['@type'].inspect}"
        end
        list = relation['@list']
        unless list.is_a?(Array)
          raise ArgumentError, "#{DfcTerms::PLATFORMS.inspect} carries no @list"
        end

        list
      end
      private_class_method :unwrap_list

      private

      def require_non_empty(value, field)
        unless value.is_a?(String) && !value.empty?
          raise ArgumentError, "PlatformScopes #{field} must be a non-empty string"
        end

        value.dup.freeze
      end
    end
  end
end
