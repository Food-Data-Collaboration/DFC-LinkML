# frozen_string_literal: true

module DfcLinkmlConnector
  module Dpm
    # In-memory reference scope store.
    #
    # Process-local and non-durable: useful for tests, single-process demos and
    # embedding. Keyed on +(owner, subject)+.
    class InMemoryScopeStore < ScopeStore
      # @param catalogue [ScopeCatalogue]
      def initialize(catalogue = ScopeCatalogue.bundled)
        super
        @entries = {}
      end

      def put(owner, subject, scopes, local_id: nil, decided_by: nil, decided_at: nil)
        assignment = prepare_assignment(
          owner, subject, scopes,
          local_id: local_id, decided_by: decided_by, decided_at: decided_at
        )
        @entries[[assignment.owner, assignment.subject]] = assignment
      end

      def get(owner, subject)
        assert_key(owner, subject)
        @entries[[owner, subject]]
      end

      def list(owner)
        assert_owner(owner)
        @entries.values.select { |assignment| assignment.owner == owner }
                .sort_by(&:subject)
      end

      def remove(owner, subject)
        assert_key(owner, subject)
        !@entries.delete([owner, subject]).nil?
      end

      def check(owner, subject, scope)
        assert_key(owner, subject)
        verdict_for(@entries[[owner, subject]], scope)
      end
    end
  end
end
