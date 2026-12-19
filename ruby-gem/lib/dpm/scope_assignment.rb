# frozen_string_literal: true

module DfcLinkmlConnector
  module Dpm
    # The scopes assigned to one platform or organisation, sharing the data of
    # a third party.
    #
    # This is the assignment *relation* — "this subject may do these six things
    # with the owner's data" — not an authorisation decision. Scope is a coarse
    # API gate: an assignment is necessary but never sufficient (see ADR-0009
    # and ADR-0014), and the grant layer that decides individual operations is
    # separate from this data.
    #
    # Three roles can be involved: +owner+ is the DFC Agent whose data is
    # shared, +subject+ is the holder of the scopes, and +decided_by+ is the
    # verified OIDC principal that made the change (audit only; it never grants
    # anything).
    #
    # The assignment table is deployment state, differing per installation and
    # per consent decision, which is why this is a hand-written model rather
    # than a class generated from the LinkML schema.
    class ScopeAssignment
      # @return [String] DFC Agent whose data is shared.
      attr_reader :owner

      # @return [String] +@id+ of the platform or organisation holding the scopes.
      attr_reader :subject

      # @return [Array<Scope>] the assigned scopes, in the order given.
      attr_reader :scopes

      # @return [String, nil] DPM server-internal id for the subject. Not identity.
      attr_reader :local_id

      # @return [String, nil] verified OIDC principal that made the change. Audit only.
      attr_reader :decided_by

      # @return [String, nil] ISO-8601 UTC timestamp of the decision. Audit only.
      attr_reader :decided_at

      # UTC ISO-8601 timestamp pattern: YYYY-MM-DDTHH:MM:SS(.fraction)?Z.
      UTC_TIMESTAMP =
        /\A(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?Z\z/.freeze
      private_constant :UTC_TIMESTAMP

      # @param owner [String] DFC Agent whose data is shared
      # @param subject [String] +@id+ of the platform or organisation holding the scopes
      # @param scopes [Array<Scope>] the scopes assigned to it
      # @param local_id [String, nil] DPM server-internal id for the subject
      # @param decided_by [String, nil] verified OIDC principal that made the change
      # @param decided_at [String, nil] ISO-8601 UTC timestamp of the decision
      def initialize(owner, subject, scopes, local_id: nil, decided_by: nil, decided_at: nil)
        @owner = require_non_empty(owner, 'owner')
        @subject = require_non_empty(subject, 'subject')
        unless scopes.is_a?(Array) && scopes.all? { |scope| scope.is_a?(Scope) }
          raise ArgumentError, 'ScopeAssignment scopes must be an array of Scope'
        end

        @scopes = scopes.dup.freeze
        @local_id = optional_non_empty(local_id, 'localId')
        @decided_by = optional_non_empty(decided_by, 'decidedBy')
        @decided_at =
          decided_at.nil? ? nil : validate_utc_timestamp(decided_at, 'decidedAt')
        freeze
      end

      # Whether this assignment includes a scope.
      #
      # @param scope [Scope, String] a scope, or its +skos:notation+
      # @return [Boolean]
      def has?(scope)
        notation = scope.is_a?(Scope) ? scope.notation : scope.to_s
        scopes.any? { |assigned| assigned.notation == notation }
      end

      # The scopes this assignment carries that the catalogue does not recognise.
      #
      # Assignment import never drops what it does not understand — silently
      # discarding a scope would be an authorisation decision made invisibly.
      # This reports the same data so a caller can reject it, warn, or forward
      # it to a newer DPM.
      #
      # @param catalogue [ScopeCatalogue]
      # @return [Array<Scope>]
      def unknown(catalogue)
        scopes.reject { |scope| catalogue.contains?(scope.notation) }
      end

      # This assignment as one platform node of the DPM wire document.
      #
      # +owner+, +decided_by+ and +decided_at+ are deliberately absent: the
      # owner is the document URL context and the audit fields are store
      # metadata.
      #
      # @return [Hash] {"@id" => subject, "@type" => "dfc-t:Platform",
      #   "localId" => …, "dfc-t:hasAssignedScopes" => {"@type" => "rdf:List", "@list" => […]}}
      def to_h
        node = { '@id' => subject, '@type' => DfcTerms::PLATFORM_TYPE }
        node[DfcTerms::LOCAL_ID] = local_id unless local_id.nil?
        node[DfcTerms::HAS_ASSIGNED_SCOPES] = {
          '@type' => DfcTerms::RDF_LIST,
          '@list' => scopes.map(&:to_h)
        }
        node
      end

      # Reads a platform scope assignment from a DPM platform node.
      #
      # Tolerant of the scopes relation shapes that occur in practice: the
      # +dfc-t:hasAssignedScopes+ object with +@list+, a bare array under that
      # predicate, or a node-level +@list+. The platform +@id+ is required and
      # becomes #subject; +owner+ cannot be read from the node and must be
      # supplied by the caller.
      #
      # Nothing is dropped on the way in. An element the catalogue does not
      # recognise is kept as-is and reported by #unknown.
      #
      # @param node [Hash] the platform node to read
      # @param owner [String] DFC Agent whose data is shared (context, not on the wire)
      # @param catalogue [ScopeCatalogue, nil] used to resolve an element that
      #   carries only a +dfc-t:scope+ literal and no +@id+
      # @return [ScopeAssignment]
      # @raise [ArgumentError] when the owner or platform +@id+ is missing, or
      #   an element is malformed
      def self.from_json(node, owner, catalogue = nil)
        raise ArgumentError, "Not a DPM platform node: #{node.inspect}" unless node.is_a?(Hash)

        if node.key?('@type')
          types = node['@type'].is_a?(Array) ? node['@type'] : [node['@type']]
          unless types.include?(DfcTerms::PLATFORM_TYPE)
            raise ArgumentError,
                  "DPM platform node @type must include #{DfcTerms::PLATFORM_TYPE.inspect}: " \
                  "#{node['@type'].inspect}"
          end
        end

        subject = node['@id']
        unless subject.is_a?(String) && !subject.empty?
          raise ArgumentError,
                'ScopeAssignment.from_json needs the platform @id: the document carries none'
        end

        local_id = node[DfcTerms::LOCAL_ID]
        if !local_id.nil? && !(local_id.is_a?(String) && !local_id.empty?)
          raise ArgumentError, 'ScopeAssignment localId must be a non-empty string when supplied'
        end

        list = unwrap_list(node)
        scopes = list.map { |element| from_element(element, catalogue) }
        new(owner, subject, scopes, local_id: local_id)
      end

      def to_s
        "ScopeAssignment(#{subject}[#{scopes.length} scopes])"
      end

      def self.from_element(element, catalogue)
        scope = Scope.from_json(element)
        known = catalogue && catalogue.by_notation(scope.notation)
        return Scope.new(scope.notation, known.iri) if known && scope.iri == scope.notation

        scope
      end
      private_class_method :from_element

      # Peels a platform node down to its scope elements.
      def self.unwrap_list(node)
        relation = node[DfcTerms::HAS_ASSIGNED_SCOPES]
        if relation.nil?
          list = node['@list']
          return list if list.is_a?(Array)

          raise ArgumentError,
                "DPM platform node carries no #{DfcTerms::HAS_ASSIGNED_SCOPES.inspect} " \
                "and no @list: #{node.inspect}"
        end
        return relation if relation.is_a?(Array)

        unless relation.is_a?(Hash) && relation['@list'].is_a?(Array)
          raise ArgumentError,
                "#{DfcTerms::HAS_ASSIGNED_SCOPES.inspect} carries no @list"
        end

        relation['@list']
      end
      private_class_method :unwrap_list

      private

      def require_non_empty(value, field)
        unless value.is_a?(String) && !value.empty?
          raise ArgumentError, "ScopeAssignment #{field} must be a non-empty string"
        end

        value.dup.freeze
      end

      def optional_non_empty(value, field)
        return nil if value.nil?
        unless value.is_a?(String) && !value.empty?
          raise ArgumentError, "ScopeAssignment #{field} must be a non-empty string when supplied"
        end

        value.dup.freeze
      end

      def validate_utc_timestamp(value, field)
        unless value.is_a?(String)
          raise ArgumentError,
                "ScopeAssignment #{field} must be an ISO-8601 UTC timestamp (YYYY-MM-DDTHH:MM:SSZ)"
        end

        match = UTC_TIMESTAMP.match(value)
        unless match
          raise ArgumentError,
                "ScopeAssignment #{field} must be an ISO-8601 UTC timestamp (YYYY-MM-DDTHH:MM:SSZ)"
        end

        year, month, day, hour, minute, second = match.captures[0, 6].map(&:to_i)
        fraction = match[7]
        millis = fraction ? fraction[0, 3].ljust(3, '0').to_i : 0
        valid = year >= 1 &&
                month.between?(1, 12) && day.between?(1, 31) &&
                hour.between?(0, 23) && minute.between?(0, 59) &&
                second.between?(0, 59)
        if valid
          time = Time.utc(year, month, day, hour, minute, second, millis * 1000)
          valid = [time.year, time.month, time.day, time.hour, time.min, time.sec] ==
                  [year, month, day, hour, minute, second]
        end
        unless valid
          raise ArgumentError,
                "ScopeAssignment #{field} is not a valid ISO-8601 UTC timestamp: #{value}"
        end

        value.dup.freeze
      end
    end
  end
end
