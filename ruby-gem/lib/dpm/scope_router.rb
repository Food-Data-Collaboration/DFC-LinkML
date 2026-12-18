# frozen_string_literal: true

module DfcLinkmlConnector
  module Dpm
    # Binds the explicit scope → API path mapping to a scope catalogue.
    #
    # The DFC taxonomy gives the *set* of scopes; it does not say which endpoint
    # each scope guards. That mapping is a convention, so it is written out here
    # rather than derived from the scope names or from +reachable_from+. The
    # table is bound to the catalogue at construction: a shipped scope with no
    # route, or a route naming no shipped scope, fails loudly.
    #
    # Keyed on +skos:notation+ throughout. If ADR-0014's dotted names land, only
    # this table changes.
    class ScopeRouter
      # The explicit scope → resource segment mapping.
      ROUTES = [
        { notation: 'ReadEnterprise', segment: 'enterprises', verb: 'GET' },
        { notation: 'WriteEnterprise', segment: 'enterprises', verb: 'PUT' },
        { notation: 'ReadProducts', segment: 'products', verb: 'GET' },
        { notation: 'WriteProducts', segment: 'products', verb: 'PUT' },
        { notation: 'ReadOrders', segment: 'orders', verb: 'GET' },
        { notation: 'WriteOrders', segment: 'orders', verb: 'PUT' }
      ].map(&:freeze).freeze

      # @param catalogue [ScopeCatalogue] the catalogue whose scopes must match
      #   ROUTES exactly; defaults to the bundled taxonomy
      # @raise [ArgumentError] when a catalogue scope has no route, a route
      #   names a scope the catalogue does not ship, or a route is declared twice
      def initialize(catalogue = ScopeCatalogue.bundled)
        @catalogue = catalogue
        @by_notation = {}
        @by_segment_verb = {}
        ROUTES.each do |route|
          if @by_notation.key?(route[:notation])
            raise ArgumentError,
                  "ScopeRouter declares two routes for scope #{route[:notation].inspect}"
          end

          key = "#{route[:segment]} #{route[:verb]}"
          if @by_segment_verb.key?(key)
            raise ArgumentError,
                  "ScopeRouter declares two scopes for #{route[:verb]} /#{route[:segment]}"
          end

          @by_notation[route[:notation]] = route
          @by_segment_verb[key] = route
        end

        missing = catalogue.all.map(&:notation).reject { |n| @by_notation.key?(n) }
        orphaned = @by_notation.keys.reject { |n| catalogue.contains?(n) }
        return if missing.empty? && orphaned.empty?

        parts = []
        unless missing.empty?
          parts << "no route for shipped scopes: #{missing.join(', ')}"
        end
        unless orphaned.empty?
          parts << "routes naming unknown scopes: #{orphaned.join(', ')}"
        end
        raise ArgumentError,
              "ScopeRouter route table does not match the scope catalogue (#{parts.join('; ')})"
      end

      # The resource segment the scope gates.
      #
      # @param scope [Scope, String] a scope, or its +skos:notation+
      # @return [String]
      def segment(scope)
        route_for(scope)[:segment]
      end

      # The HTTP verb the scope gates (+GET+ or +PUT+).
      #
      # @param scope [Scope, String] a scope, or its +skos:notation+
      # @return [String]
      def verb(scope)
        route_for(scope)[:verb]
      end

      # The scope that gates a resource segment and verb.
      #
      # @param segment [String]
      # @param verb [String] GET or PUT
      # @return [Scope]
      # @raise [ArgumentError] when no scope routes that segment/verb pair
      def scope_for(segment, verb)
        normalized = verb.to_s.upcase
        unless %w[GET PUT].include?(normalized)
          raise ArgumentError,
                "Unsupported HTTP verb #{verb.inspect} for DFC scope routing"
        end

        route = @by_segment_verb["#{segment} #{normalized}"]
        if route.nil?
          raise ArgumentError, "No DFC scope routes #{normalized} /#{segment}"
        end

        @catalogue.fetch(route[:notation])
      end

      # The DPM platforms collection path for an owner.
      #
      # @param owner [String] DFC Agent whose data is shared
      # @return [String] /enterprises/{owner}/platforms, owner percent-encoded
      #   as one path segment
      def platforms_path(owner)
        "/enterprises/#{encode_path_segment(require_non_empty(owner, 'owner'))}/platforms"
      end

      # The DPM platform resource path, as the reference client PUTs it.
      #
      # @param owner [String]
      # @param local_id [String] DPM server-internal id of the platform
      # @return [String] /enterprises/{owner}/platforms/{localId}
      def platform_path(owner, local_id)
        "#{platforms_path(owner)}/#{encode_path_segment(require_non_empty(local_id, 'localId'))}"
      end

      private

      def route_for(scope)
        notation = scope.is_a?(Scope) ? scope.notation : scope.to_s
        unless @catalogue.contains?(notation)
          raise ArgumentError, "Unknown DFC scope #{notation.inspect}"
        end

        route = @by_notation[notation]
        raise ArgumentError, "No DFC API route for scope #{notation.inspect}" if route.nil?

        route
      end

      # Percent-encodes every byte except RFC 3986 unreserved characters.
      def encode_path_segment(value)
        value.encode(Encoding::UTF_8).b.gsub(/[^A-Za-z0-9\-._~]/) do |byte|
          format('%%%02X', byte.ord)
        end.force_encoding(Encoding::UTF_8)
      end

      def require_non_empty(value, field)
        unless value.is_a?(String) && !value.empty?
          raise ArgumentError, "#{field} must be a non-empty string"
        end
        value
      end
    end
  end
end
