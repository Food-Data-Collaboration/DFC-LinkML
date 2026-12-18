# frozen_string_literal: true

require 'json'

module DfcLinkmlConnector
  module Dpm
    # JSON-file reference scope store.
    #
    # Assignments live in a store envelope (not the bare wire platform node) so
    # +owner+ and the audit fields survive alongside the scopes. Every operation
    # reads the file, so concurrent writers are last-write-wins; writes go
    # through a temporary file and rename. A missing file is an empty store; an
    # unreadable, corrupt or unknown-scope file raises ScopeStoreError — never
    # "no grant".
    class FileScopeStore < ScopeStore
      # Envelope format version for store files.
      FORMAT_VERSION = 1

      # @param path [String] path to the store file; need not exist yet
      # @param catalogue [ScopeCatalogue]
      def initialize(path, catalogue = ScopeCatalogue.bundled)
        unless path.is_a?(String) && !path.empty?
          raise ArgumentError, 'FileScopeStore path must be a non-empty string'
        end

        super(catalogue)
        @path = path
      end

      def put(owner, subject, scopes, local_id: nil, decided_by: nil, decided_at: nil)
        assignment = prepare_assignment(
          owner, subject, scopes,
          local_id: local_id, decided_by: decided_by, decided_at: decided_at
        )
        entries = load_map
        entries[[assignment.owner, assignment.subject]] = assignment
        write_all(entries.values)
      end

      def get(owner, subject)
        assert_key(owner, subject)
        load_map[[owner, subject]]
      end

      def list(owner)
        assert_owner(owner)
        load_map.values.select { |assignment| assignment.owner == owner }
                  .sort_by(&:subject)
      end

      def remove(owner, subject)
        assert_key(owner, subject)
        entries = load_map
        return false if entries.delete([owner, subject]).nil?

        write_all(entries.values)
        true
      end

      def check(owner, subject, scope)
        assert_key(owner, subject)
        verdict_for(load_map[[owner, subject]], scope)
      end

      private

      def malformed(detail)
        raise ScopeStoreError, "Malformed scope store at #{@path}: #{detail}"
      end

      def load_map
        return {} unless File.exist?(@path)

        begin
          raw = File.read(@path)
        rescue SystemCallError, IOError => e
          raise ScopeStoreError, "Cannot read scope store at #{@path}: #{e.message}"
        end

        begin
          doc = JSON.parse(raw)
        rescue JSON::ParserError => e
          raise ScopeStoreError, "Scope store at #{@path} is not valid JSON: #{e.message}"
        end

        malformed('root must be a JSON object') unless doc.is_a?(Hash)
        unless doc['version'] == FORMAT_VERSION
          malformed("unsupported version #{doc['version'].inspect} (expected #{FORMAT_VERSION})")
        end
        malformed('"assignments" must be an array') unless doc['assignments'].is_a?(Array)

        entries = {}
        doc['assignments'].each do |entry|
          malformed('each assignment must be an object') unless entry.is_a?(Hash)
          owner = entry['owner']
          subject = entry['subject']
          unless owner.is_a?(String) && !owner.empty?
            malformed('assignment owner must be a non-empty string')
          end
          unless subject.is_a?(String) && !subject.empty?
            malformed('assignment subject must be a non-empty string')
          end

          local_id = optional_string(entry, 'localId')
          decided_by = optional_string(entry, 'decidedBy')
          decided_at = optional_string(entry, 'decidedAt')
          unless entry['scopes'].is_a?(Array)
            malformed("assignment #{subject}: \"scopes\" must be an array of notations")
          end

          scopes = entry['scopes'].map do |notation|
            unless notation.is_a?(String) && !notation.empty?
              malformed("assignment #{subject}: scope notation must be a non-empty string")
            end
            known = catalogue.by_notation(notation)
            if known.nil?
              raise ScopeStoreError,
                    "Scope store at #{@path} contains unknown DFC scope #{notation.inspect}"
            end
            known
          end

          assignment = begin
            ScopeAssignment.new(
              owner, subject, scopes,
              local_id: local_id, decided_by: decided_by, decided_at: decided_at
            )
          rescue ArgumentError => e
            malformed("assignment #{subject}: #{e.message}")
          end
          key = [assignment.owner, assignment.subject]
          malformed("duplicate assignment for owner/subject (#{subject})") if entries.key?(key)
          entries[key] = assignment
        end
        entries
      end

      def optional_string(entry, key)
        return nil unless entry.key?(key) && !entry[key].nil?

        value = entry[key]
        unless value.is_a?(String) && !value.empty?
          malformed("#{key} must be a non-empty string when present")
        end
        value
      end

      def write_all(assignments)
        sorted = assignments.sort_by { |assignment| [assignment.owner, assignment.subject] }
        doc = {
          'version' => FORMAT_VERSION,
          'assignments' => sorted.map do |assignment|
            entry = { 'owner' => assignment.owner, 'subject' => assignment.subject }
            entry['localId'] = assignment.local_id unless assignment.local_id.nil?
            entry['scopes'] = assignment.scopes.map(&:notation)
            entry['decidedBy'] = assignment.decided_by unless assignment.decided_by.nil?
            entry['decidedAt'] = assignment.decided_at unless assignment.decided_at.nil?
            entry
          end
        }
        json = "#{JSON.pretty_generate(doc)}\n"
        tmp = File.join(
          File.dirname(@path),
          ".#{File.basename(@path)}.#{Process.pid}.#{Time.now.to_f}.tmp"
        )
        begin
          File.write(tmp, json)
          File.rename(tmp, @path)
        rescue SystemCallError, IOError => e
          begin
            File.delete(tmp) if File.exist?(tmp)
          rescue SystemCallError
            nil
          end
          raise ScopeStoreError, "Cannot write scope store at #{@path}: #{e.message}"
        end
      end
    end
  end
end
