# frozen_string_literal: true

module DfcLinkmlConnector
  module Dpm
    # The verdicts a scope-store gate can return.
    #
    # +UNKNOWN_SCOPE+ is a denial: a scope the catalogue does not recognise can
    # never be permissive. Storage failures are not verdicts at all — they raise
    # ScopeStoreError so an outage cannot be mistaken for "no grant".
    module ScopeVerdict
      ALLOWED = 'allowed'
      NO_GRANT = 'no-grant'
      UNKNOWN_SCOPE = 'unknown-scope'
    end

    # Raised when the store backend cannot be read or written.
    #
    # Distinct from ScopeVerdict on purpose: callers must be able to tell
    # "the subject has no grant" from "storage failed", or an outage becomes a
    # silent permission decision. Fail closed and propagate this error.
    class ScopeStoreError < StandardError; end

    # The scope-assignment storage contract.
    #
    # Keyed on +(owner, subject)+, not organisation/platform: +owner+ is the
    # DFC Agent whose data is shared and +subject+ is the holder of the scopes.
    # The gate is #check; in a server +subject+ is derived from the verified
    # token and +owner+ from the resource being accessed.
    class ScopeStore
      # @return [ScopeCatalogue] catalogue used for validation and scope resolution.
      attr_reader :catalogue

      # @param catalogue [ScopeCatalogue]
      def initialize(catalogue = ScopeCatalogue.bundled)
        @catalogue = catalogue
      end

      # Replace the assignment for +(owner, subject)+.
      #
      # Every scope must be recognised by the catalogue — storing an unknown
      # scope is rejected loudly rather than persisted. An empty scope list is
      # a valid explicit revocation.
      #
      # @param owner [String]
      # @param subject [String]
      # @param scopes [Array<Scope>]
      # @param local_id [String, nil]
      # @param decided_by [String, nil] verified OIDC principal; audit only
      # @param decided_at [String, nil] ISO-8601 UTC timestamp; audit only
      # @return [void]
      def put(owner, subject, scopes, local_id: nil, decided_by: nil, decided_at: nil)
        raise NotImplementedError
      end

      # The stored assignment, or +nil+ when none is stored.
      # @return [ScopeAssignment, nil]
      def get(_owner, _subject)
        raise NotImplementedError
      end

      # Every assignment for an owner, ordered by subject.
      # @return [Array<ScopeAssignment>]
      def list(_owner)
        raise NotImplementedError
      end

      # Remove an assignment.
      # @return [Boolean] whether one existed
      def remove(_owner, _subject)
        raise NotImplementedError
      end

      # The gate: is +scope+ granted to +(owner, subject)+?
      #
      # @return [String] one of ScopeVerdict
      # @raise [ScopeStoreError] on backend failure — never a verdict
      def check(_owner, _subject, _scope)
        raise NotImplementedError
      end

      protected

      def prepare_assignment(owner, subject, scopes, local_id:, decided_by:, decided_at:)
        unless scopes.is_a?(Array) && scopes.all? { |scope| scope.is_a?(Scope) }
          raise ArgumentError, 'ScopeStore scopes must be an array of Scope'
        end

        canonical = scopes.map do |scope|
          known = catalogue.by_notation(scope.notation)
          if known.nil?
            raise ArgumentError,
                  "Cannot store unknown DFC scope #{scope.notation.inspect}. " \
                  "Known scopes: #{catalogue.all.map(&:notation).join(', ')}"
          end
          known
        end
        ScopeAssignment.new(
          owner, subject, canonical,
          local_id: local_id, decided_by: decided_by, decided_at: decided_at
        )
      end

      def verdict_for(assignment, scope)
        notation = scope.is_a?(Scope) ? scope.notation : scope.to_s
        return ScopeVerdict::UNKNOWN_SCOPE unless catalogue.contains?(notation)
        return ScopeVerdict::NO_GRANT if assignment.nil?

        assignment.has?(notation) ? ScopeVerdict::ALLOWED : ScopeVerdict::NO_GRANT
      end

      def assert_owner(owner)
        unless owner.is_a?(String) && !owner.empty?
          raise ArgumentError, 'ScopeStore owner must be a non-empty string'
        end
      end

      def assert_key(owner, subject)
        assert_owner(owner)
        unless subject.is_a?(String) && !subject.empty?
          raise ArgumentError, 'ScopeStore subject must be a non-empty string'
        end
      end
    end
  end
end
