require 'spec_helper'
require 'tmpdir'

# The scope store gate.
#
# The verdict is a coarse gate and has three outcomes only: `allowed`,
# `no-grant` and `unknown-scope`. Backend failures raise ScopeStoreError
# instead of returning a verdict so an outage can never masquerade as "no
# grant" (or, worse, become permissive).
RSpec.describe 'DPM scope stores' do
  let(:catalogue) { DfcLinkmlConnector::Dpm::ScopeCatalogue.bundled }
  let(:owner) { 'https://data.example.com/enterprise/e1' }
  let(:other_owner) { 'https://data.example.com/enterprise/e2' }
  let(:subject_id) { 'https://data.example.com/platform/p1' }
  let(:other_subject_id) { 'https://data.example.com/platform/p2' }
  let(:verdict) { DfcLinkmlConnector::Dpm::ScopeVerdict }
  let(:error_class) { DfcLinkmlConnector::Dpm::ScopeStoreError }
  let(:scope_class) { DfcLinkmlConnector::Dpm::Scope }

  around do |example|
    Dir.mktmpdir('dfc-scope-store-') do |dir|
      @tmpdir = dir
      example.run
    end
  end

  def file_path(name = 'scopes.json')
    File.join(@tmpdir, name)
  end

  shared_examples 'a scope store' do
    it 'returns no-grant and unknown-scope correctly on an empty store' do
      expect(store.check(owner, subject_id, 'ReadEnterprise'))
        .to eq(verdict::NO_GRANT)
      expect(store.check(owner, subject_id, 'ReadEverything'))
        .to eq(verdict::UNKNOWN_SCOPE)
      expect(store.get(owner, subject_id)).to be_nil
      expect(store.list(owner)).to eq([])
      expect(store.remove(owner, subject_id)).to be false
    end

    it 'stores, reads and checks an assignment' do
      store.put(
        owner, subject_id,
        [catalogue.fetch('ReadEnterprise'),
         scope_class.new('WriteOrders',
                         'https://elsewhere.example/scopes#WriteOrders')],
        local_id: 'plat-1',
        decided_by: 'https://id.example.com/users/alice',
        decided_at: '2026-08-29T10:30:00Z'
      )

      stored = store.get(owner, subject_id)
      expect(stored).not_to be_nil
      expect(stored.owner).to eq(owner)
      expect(stored.subject).to eq(subject_id)
      expect(stored.local_id).to eq('plat-1')
      expect(stored.decided_by).to eq('https://id.example.com/users/alice')
      expect(stored.decided_at).to eq('2026-08-29T10:30:00Z')
      expect(stored.scopes.map(&:notation)).to eq(%w[ReadEnterprise WriteOrders])
      # The stored IRI is canonicalised from the catalogue for the notation.
      expect(stored.scopes.last.iri).to eq(catalogue.fetch('WriteOrders').iri)

      expect(store.check(owner, subject_id, 'ReadEnterprise')).to eq(verdict::ALLOWED)
      expect(store.check(owner, subject_id, catalogue.fetch('WriteOrders')))
        .to eq(verdict::ALLOWED)
      expect(store.check(owner, subject_id, 'ReadOrders')).to eq(verdict::NO_GRANT)
      expect(store.check(owner, subject_id, 'ReadEverything'))
        .to eq(verdict::UNKNOWN_SCOPE)
      expect(store.check(owner, other_subject_id, 'ReadEnterprise'))
        .to eq(verdict::NO_GRANT)
      expect(store.check(other_owner, subject_id, 'ReadEnterprise'))
        .to eq(verdict::NO_GRANT)
    end

    it 'replaces the assignment for the same (owner, subject)' do
      store.put(owner, subject_id, [catalogue.fetch('ReadEnterprise')])
      store.put(owner, subject_id, [catalogue.fetch('WriteProducts')])

      expect(store.list(owner).length).to eq(1)
      expect(store.check(owner, subject_id, 'ReadEnterprise')).to eq(verdict::NO_GRANT)
      expect(store.check(owner, subject_id, 'WriteProducts')).to eq(verdict::ALLOWED)
    end

    it 'accepts an empty scope list as an explicit revocation' do
      store.put(owner, subject_id, [catalogue.fetch('ReadEnterprise')])
      store.put(owner, subject_id, [])

      expect(store.get(owner, subject_id).scopes).to eq([])
      expect(store.check(owner, subject_id, 'ReadEnterprise')).to eq(verdict::NO_GRANT)
    end

    it 'lists owners separately, ordered by subject' do
      store.put(owner, other_subject_id, [catalogue.fetch('ReadOrders')])
      store.put(owner, subject_id, [catalogue.fetch('ReadOrders')])
      store.put(other_owner, subject_id, [catalogue.fetch('WriteOrders')])

      expect(store.list(owner).map(&:subject)).to eq([subject_id, other_subject_id])
      expect(store.list(other_owner).map(&:subject)).to eq([subject_id])
      expect(store.list('https://data.example.com/enterprise/none')).to eq([])
    end

    it 'removes an assignment' do
      store.put(owner, subject_id, [catalogue.fetch('ReadOrders')])
      expect(store.remove(owner, subject_id)).to be true
      expect(store.remove(owner, subject_id)).to be false
      expect(store.get(owner, subject_id)).to be_nil
      expect(store.check(owner, subject_id, 'ReadOrders')).to eq(verdict::NO_GRANT)
    end

    it 'rejects unknown scopes and malformed arguments on put' do
      expect { store.put(owner, subject_id, [scope_class.new('ReadEverything', 'x')]) }
        .to raise_error(ArgumentError, /Cannot store unknown DFC scope "ReadEverything"/)
      expect(store.get(owner, subject_id)).to be_nil
      expect { store.put('', subject_id, []) }.to raise_error(ArgumentError, /owner/)
      expect { store.put(owner, '', []) }.to raise_error(ArgumentError, /subject/)
      expect do
        store.put(owner, subject_id, [], decided_at: '2024-02-30T00:00:00Z')
      end.to raise_error(ArgumentError, /ISO-8601 UTC timestamp/)
      expect { store.get(owner, '') }.to raise_error(ArgumentError, /subject/)
      expect { store.list('') }.to raise_error(ArgumentError, /owner/)
    end
  end

  describe DfcLinkmlConnector::Dpm::InMemoryScopeStore do
    let(:store) { described_class.new(catalogue) }

    it_behaves_like 'a scope store'
  end

  describe DfcLinkmlConnector::Dpm::FileScopeStore do
    let(:store) { described_class.new(file_path, catalogue) }

    it_behaves_like 'a scope store'

    it 'persists across instances in a deterministic envelope' do
      first = described_class.new(file_path, catalogue)
      first.put(owner, subject_id, [catalogue.fetch('ReadEnterprise')],
                local_id: 'plat-1',
                decided_by: 'https://id.example.com/users/alice',
                decided_at: '2026-08-29T10:30:00Z')
      first.put(owner, other_subject_id, [catalogue.fetch('WriteOrders')])

      raw = JSON.parse(File.read(file_path))
      expect(raw).to eq(
        'version' => 1,
        'assignments' => [
          {
            'owner' => owner,
            'subject' => subject_id,
            'localId' => 'plat-1',
            'scopes' => ['ReadEnterprise'],
            'decidedBy' => 'https://id.example.com/users/alice',
            'decidedAt' => '2026-08-29T10:30:00Z'
          },
          {
            'owner' => owner,
            'subject' => other_subject_id,
            'scopes' => ['WriteOrders']
          }
        ].sort_by { |entry| [entry['owner'], entry['subject']] }
      )

      reopened = described_class.new(file_path, catalogue)
      expect(reopened.check(owner, subject_id, 'ReadEnterprise')).to eq(verdict::ALLOWED)
      expect(reopened.get(owner, subject_id).decided_by)
        .to eq('https://id.example.com/users/alice')
      expect(reopened.get(owner, other_subject_id).local_id).to be_nil
    end

    it 'treats a missing file as an empty store' do
      missing = described_class.new(file_path('does-not-exist.json'), catalogue)
      expect(missing.list(owner)).to eq([])
      expect(missing.get(owner, subject_id)).to be_nil
      expect(missing.check(owner, subject_id, 'ReadEnterprise'))
        .to eq(verdict::NO_GRANT)
    end

    it 'fails closed with ScopeStoreError on invalid JSON' do
      File.write(file_path, '{not json')
      bad = described_class.new(file_path, catalogue)
      expect { bad.check(owner, subject_id, 'ReadEnterprise') }
        .to raise_error(error_class)
      expect { bad.get(owner, subject_id) }.to raise_error(error_class)
      expect { bad.list(owner) }.to raise_error(error_class)
      expect { bad.put(owner, subject_id, []) }.to raise_error(error_class)
    end

    it 'fails closed on unsupported formats and malformed entries' do
      cases = {
        'not an object' => [],
        'unsupported version' => { 'version' => 2, 'assignments' => [] },
        'assignments not array' => { 'version' => 1, 'assignments' => {} },
        'assignment not object' => { 'version' => 1, 'assignments' => ['nope'] },
        'missing owner' => {
          'version' => 1,
          'assignments' => [{ 'subject' => subject_id, 'scopes' => ['ReadEnterprise'] }]
        },
        'missing subject' => {
          'version' => 1,
          'assignments' => [{ 'owner' => owner, 'scopes' => ['ReadEnterprise'] }]
        },
        'scopes not array' => {
          'version' => 1,
          'assignments' => [{ 'owner' => owner, 'subject' => subject_id,
                              'scopes' => 'ReadEnterprise' }]
        },
        'unknown scope' => {
          'version' => 1,
          'assignments' => [{ 'owner' => owner, 'subject' => subject_id,
                              'scopes' => ['ReadEverything'] }]
        },
        'invalid decidedAt' => {
          'version' => 1,
          'assignments' => [{ 'owner' => owner, 'subject' => subject_id,
                              'scopes' => [], 'decidedAt' => '2026-02-30T00:00:00Z' }]
        },
        'duplicate assignment' => {
          'version' => 1,
          'assignments' => [
            { 'owner' => owner, 'subject' => subject_id, 'scopes' => [] },
            { 'owner' => owner, 'subject' => subject_id, 'scopes' => ['ReadOrders'] }
          ]
        }
      }

      cases.each do |label, doc|
        File.write(file_path, JSON.generate(doc))
        bad = described_class.new(file_path, catalogue)
        expect { bad.check(owner, subject_id, 'ReadEnterprise') }
          .to raise_error(error_class), "expected #{label} to fail closed"
      end
    end

    it 'fails closed when the path cannot be read or written' do
      bad = described_class.new(@tmpdir, catalogue)
      expect { bad.check(owner, subject_id, 'ReadEnterprise') }
        .to raise_error(error_class)
      expect { bad.put(owner, subject_id, []) }.to raise_error(error_class)
    end
  end

  it 'exposes the three verdict strings' do
    expect(verdict::ALLOWED).to eq('allowed')
    expect(verdict::NO_GRANT).to eq('no-grant')
    expect(verdict::UNKNOWN_SCOPE).to eq('unknown-scope')
  end
end
