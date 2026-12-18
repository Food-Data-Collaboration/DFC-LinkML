require 'spec_helper'

# The DPM scope model.
#
# Scope is a coarse API gate (ADR-0009/ADR-0014): an assignment is necessary
# but never sufficient, and the grant layer that decides individual operations
# is separate. These examples cover the assignment relation only — what a
# platform is allowed to ask for — not whether any particular request is
# authorised.
#
# The wire shape is the one Food-Data-Collaboration/data-sharing-module reads
# and writes. Its `dfc-t:` prefix resolves to a GitHub blob URL in the
# Startinblox context, and `hasAssignedScopes` is undeclared in the published
# Technical Ontology, so these strings are matched literally.
RSpec.describe DfcLinkmlConnector::Dpm do
  let(:catalogue) { DfcLinkmlConnector::Dpm::ScopeCatalogue.bundled }
  let(:owner) { 'https://data.example.com/enterprise/e1' }
  let(:subject_id) { 'https://data.example.com/platform/p1' }
  let(:second_subject_id) { 'https://data.example.com/platform/p2' }
  let(:platforms_id) { 'https://data.example.com/enterprises/e1/platforms' }
  let(:read_enterprise_iri) do
    'http://w3id.org/dfc/taxonomies/v2.0.0/scopes.rdf#ReadEnterprise'
  end

  # The reference client's payload shape, as it appears on the wire. The
  # surrounding document also carries
  # "@context": "https://cdn.startinblox.com/owl/context-bis.jsonld"; the model
  # deliberately does not own that — the context belongs to whatever document
  # the relation is attached to.
  def wire_platform(subject, entries, local_id = nil)
    node = {
      '@id' => subject,
      '@type' => DfcLinkmlConnector::Dpm::DfcTerms::PLATFORM_TYPE
    }
    node[DfcLinkmlConnector::Dpm::DfcTerms::LOCAL_ID] = local_id unless local_id.nil?
    node[DfcLinkmlConnector::Dpm::DfcTerms::HAS_ASSIGNED_SCOPES] = {
      '@type' => DfcLinkmlConnector::Dpm::DfcTerms::RDF_LIST,
      '@list' => entries
    }
    node
  end

  def read_enterprise(iri)
    { '@id' => iri,
      'dfc-t:scope' => 'ReadEnterprise',
      '@type' => 'dfc-t:Scope' }
  end

  describe DfcLinkmlConnector::Dpm::DfcTerms do
    it 'pins the undeclared dfc-t extension strings exactly' do
      expect(described_class::NAMESPACE).to eq(
        'https://github.com/datafoodconsortium/ontology/blob/master/' \
        'src/DFC_TechnicalOntology.owl#'
      )
      expect(described_class::PREFIX).to eq('dfc-t:')
      expect(described_class::HAS_ASSIGNED_SCOPES).to eq('dfc-t:hasAssignedScopes')
      expect(described_class::SCOPE_TYPE).to eq('dfc-t:Scope')
      expect(described_class::SCOPE_TERM).to eq('dfc-t:scope')
      expect(described_class::PLATFORMS).to eq('dfc-t:platforms')
      expect(described_class::PLATFORM_TYPE).to eq('dfc-t:Platform')
      expect(described_class::LOCAL_ID).to eq('localId')
      expect(described_class::RDF_LIST).to eq('rdf:List')
    end
  end

  describe 'ScopeCatalogue.bundled' do
    it 'derives its notion set from the bundled v2.0.0 taxonomy' do
      expect(catalogue.all.map(&:notation).sort).to eq(
        %w[ReadEnterprise ReadOrders ReadProducts
           WriteEnterprise WriteOrders WriteProducts]
      )
    end

    it 'mints versioned concept IRIs matching the bundled context' do
      # Expanding the bundled dfc-s:ReadEnterprise CURIE yields
      # …/taxonomies/v2.0.0/scopes.rdf#ReadEnterprise; the minted IRI must be
      # the same, so it never follows the default branch to a later taxonomy.
      expect(catalogue.fetch('ReadEnterprise').iri).to eq(read_enterprise_iri)
      expect(read_enterprise_iri)
        .to eq(DfcLinkmlConnector::Dpm::ScopeCatalogue::IRI_BASE + 'ReadEnterprise')
    end

    it 'pins IRI_BASE to the bundled taxonomy dfc-s prefix' do
      # One source for the namespace: the bundle's own @context. A taxonomy
      # bump must move both, or this fails.
      bundle = JSON.parse(
        File.read(DfcLinkmlConnector::Dpm::ScopeCatalogue.bundled_path)
      )
      expect(DfcLinkmlConnector::Dpm::ScopeCatalogue::IRI_BASE)
        .to eq(bundle.dig('@context', 'dfc-s'))
    end

    it 'resolves the legacy unversioned IRI to the same scope' do
      # Payloads written before the namespace was pinned carry the bare
      # …/taxonomies/scopes.rdf#… form; it must still resolve.
      legacy = 'http://w3id.org/dfc/taxonomies/scopes.rdf#ReadEnterprise'
      expect(catalogue.by_iri(legacy).notation).to eq('ReadEnterprise')
      expect(catalogue.by_iri(read_enterprise_iri).notation)
        .to eq('ReadEnterprise')
    end

    it 'does not alias a different taxonomy version' do
      # A v3 IRI is a different term, never an alias for the v2 one.
      v3 = 'http://w3id.org/dfc/taxonomies/v3.0.0/scopes.rdf#ReadEnterprise'
      expect(catalogue.by_iri(v3)).to be_nil
    end

    it 'refuses a notation the taxonomy does not declare' do
      expect { catalogue.fetch('ReadEverything') }
        .to raise_error(ArgumentError, /Unknown DFC scope/)
    end
  end

  describe DfcLinkmlConnector::Dpm::ScopeAssignment do
    it "exports the reference client's platform node shape" do
      assignment = described_class.new(
        owner, subject_id, [catalogue.fetch('ReadEnterprise')], local_id: 'plat-1'
      )

      expect(assignment.to_h).to eq(
        wire_platform(subject_id, [read_enterprise(read_enterprise_iri)], 'plat-1')
      )
    end

    it 'keeps owner and audit metadata off the wire' do
      assignment = described_class.new(
        owner, subject_id, [catalogue.fetch('ReadEnterprise')],
        local_id: 'plat-1',
        decided_by: 'https://id.example.com/users/alice',
        decided_at: '2026-08-29T10:30:00Z'
      )

      expect(assignment.owner).to eq(owner)
      expect(assignment.decided_by).to eq('https://id.example.com/users/alice')
      expect(assignment.decided_at).to eq('2026-08-29T10:30:00Z')
      wire = assignment.to_h
      expect(wire).not_to have_key('owner')
      expect(wire).not_to have_key('decidedBy')
      expect(wire).not_to have_key('decidedAt')
    end

    it 'survives a construct → export → import → re-export round trip' do
      original = described_class.new(
        owner, subject_id,
        [catalogue.fetch('ReadEnterprise'), catalogue.fetch('WriteOrders')],
        local_id: 'plat-1'
      )

      exported = original.to_h
      imported = described_class.from_json(exported, owner, catalogue)

      expect(imported.owner).to eq(owner)
      expect(imported.subject).to eq(subject_id)
      expect(imported.local_id).to eq('plat-1')
      expect(imported.scopes.map(&:notation)).to eq(%w[ReadEnterprise WriteOrders])
      # Both halves of scope identity survive: the IRI the UI matches on and
      # the notation that is authoritative.
      expect(imported.scopes.first.iri).to eq(read_enterprise_iri)
      expect(imported.to_h).to eq(exported)
    end

    it 'validates decided_at as an ISO-8601 UTC timestamp' do
      assignment = described_class.new(
        owner, subject_id, [], decided_at: '2026-08-29T10:30:00.123456Z'
      )
      expect(assignment.decided_at).to eq('2026-08-29T10:30:00.123456Z')

      [
        '2026-08-29',
        '2026-08-29T10:30:00+00:00',
        '2026-08-29T10:30:00',
        '2026-02-30T10:30:00Z',
        '2026-13-01T00:00:00Z',
        '2026-01-01T24:00:00Z',
        '2026-01-01T00:00:60Z',
        'not-a-timestamp'
      ].each do |bad|
        expect { described_class.new(owner, subject_id, [], decided_at: bad) }
          .to raise_error(ArgumentError, /ISO-8601 UTC timestamp/)
      end
    end

    it 'rejects empty metadata strings and invalid owner/subject' do
      expect { described_class.new(owner, subject_id, [], local_id: '') }
        .to raise_error(ArgumentError, /localId/)
      expect { described_class.new(owner, subject_id, [], decided_by: '') }
        .to raise_error(ArgumentError, /decidedBy/)
      expect { described_class.new('', subject_id, []) }
        .to raise_error(ArgumentError, /owner/)
      expect { described_class.new(owner, '', []) }
        .to raise_error(ArgumentError, /subject/)
      expect do
        described_class.from_json(
          { '@id' => subject_id, 'dfc-t:hasAssignedScopes' => { '@list' => [] } },
          '', catalogue
        )
      end.to raise_error(ArgumentError, /owner/)
    end

    it 'accepts a bare array and a node-level @list' do
      entry = read_enterprise(read_enterprise_iri)

      bare = described_class.from_json(
        { '@id' => subject_id, 'dfc-t:hasAssignedScopes' => [entry] },
        owner, catalogue
      )
      expect(bare.subject).to eq(subject_id)
      expect(bare.has?('ReadEnterprise')).to be true

      node_level = described_class.from_json(
        { '@id' => subject_id, '@list' => [entry] }, owner, catalogue
      )
      expect(node_level.subject).to eq(subject_id)
      expect(node_level.has?('ReadEnterprise')).to be true
    end

    it 'reads a bare notation literal in the list' do
      assignment = described_class.from_json(
        {
          '@id' => subject_id,
          'dfc-t:hasAssignedScopes' => { '@type' => 'rdf:List',
                                         '@list' => ['ReadEnterprise'] }
        },
        owner, catalogue
      )

      expect(assignment.subject).to eq(subject_id)
      expect(assignment.has?('ReadEnterprise')).to be true
      expect(assignment.scopes.first.iri).to eq(read_enterprise_iri)
    end

    it 'resolves a scope element with a missing or empty @id via the catalogue' do
      [nil, ''].each do |id|
        element = { 'dfc-t:scope' => 'ReadEnterprise', '@type' => 'dfc-t:Scope' }
        element['@id'] = id unless id.nil?
        assignment = described_class.from_json(
          {
            '@id' => subject_id,
            'dfc-t:hasAssignedScopes' => { '@list' => [element] }
          },
          owner, catalogue
        )

        expect(assignment.subject).to eq(subject_id)
        expect(assignment.scopes.first.iri).to eq(read_enterprise_iri)
      end
    end

    it 'keeps a scope it does not recognise, rather than dropping it' do
      # Discarding it would be an authorisation decision made invisibly.
      payload = wire_platform(subject_id, [
                                 read_enterprise('http://w3id.org/dfc/taxonomies/scopes.rdf#ReadEnterprise'),
                                 { '@id' => 'http://example.org/scopes#ReadEverything',
                                   'dfc-t:scope' => 'ReadEverything',
                                   '@type' => 'dfc-t:Scope' }
                               ])

      assignment = described_class.from_json(payload, owner, catalogue)

      expect(assignment.scopes.length).to eq(2)
      expect(assignment.unknown(catalogue).map(&:notation))
        .to eq(['ReadEverything'])
    end

    it 'accepts @type arrays carrying dfc-t:Platform' do
      assignment = described_class.from_json(
        {
          '@id' => subject_id,
          '@type' => ['other:Thing', 'dfc-t:Platform'],
          'dfc-t:hasAssignedScopes' => { '@list' => [] }
        },
        owner, catalogue
      )
      expect(assignment.subject).to eq(subject_id)
    end

    it 'rejects a platform node with no @id, a wrong @type or no list' do
      expect do
        described_class.from_json(
          { 'dfc-t:hasAssignedScopes' => { '@list' => [] } }, owner, catalogue
        )
      end.to raise_error(ArgumentError, /platform @id/)

      expect do
        described_class.from_json(
          { '@id' => '', 'dfc-t:hasAssignedScopes' => { '@list' => [] } },
          owner, catalogue
        )
      end.to raise_error(ArgumentError, /platform @id/)

      expect do
        described_class.from_json(
          { '@id' => subject_id, '@type' => 'dfc-t:Scope',
            'dfc-t:hasAssignedScopes' => { '@list' => [] } },
          owner, catalogue
        )
      end.to raise_error(ArgumentError, /@type/)

      expect do
        described_class.from_json({ '@id' => subject_id }, owner, catalogue)
      end.to raise_error(ArgumentError, /hasAssignedScopes/)

      expect do
        described_class.from_json(
          { '@id' => subject_id,
            'dfc-t:hasAssignedScopes' => { '@type' => 'rdf:List' } },
          owner, catalogue
        )
      end.to raise_error(ArgumentError, /@list/)

      expect do
        described_class.from_json([], owner, catalogue)
      end.to raise_error(ArgumentError, /Not a DPM platform node/)
    end

    it 'rejects a non-string localId and malformed scope nodes' do
      expect do
        described_class.from_json(
          { '@id' => subject_id, 'localId' => 7,
            'dfc-t:hasAssignedScopes' => { '@list' => [] } },
          owner, catalogue
        )
      end.to raise_error(ArgumentError, /localId/)

      expect do
        described_class.from_json(
          { '@id' => subject_id,
            'dfc-t:hasAssignedScopes' => { '@list' => [{ '@id' => 'x' }] } },
          owner, catalogue
        )
      end.to raise_error(ArgumentError, /dfc-t:scope/)
    end

    it 'answers by notation, not by IRI' do
      assignment = described_class.new(
        owner, subject_id,
        [DfcLinkmlConnector::Dpm::Scope.new('ReadEnterprise',
                                            'https://elsewhere.example/scopes#ReadEnterprise')]
      )

      expect(assignment.has?('ReadEnterprise')).to be true
      expect(assignment.has?(catalogue.fetch('ReadEnterprise'))).to be true
      expect(assignment.has?('WriteOrders')).to be false
    end
  end

  describe DfcLinkmlConnector::Dpm::PlatformScopes do
    it 'exports the collection document shape' do
      read = DfcLinkmlConnector::Dpm::ScopeAssignment.new(
        owner, subject_id, [catalogue.fetch('ReadEnterprise')]
      )
      write = DfcLinkmlConnector::Dpm::ScopeAssignment.new(
        owner, second_subject_id, [catalogue.fetch('WriteOrders')]
      )
      collection = described_class.new(owner, platforms_id, [read, write])

      expect(collection.to_h).to eq(
        '@id' => platforms_id,
        'dfc-t:platforms' => {
          '@type' => 'rdf:List',
          '@list' => [
            wire_platform(subject_id, [read_enterprise(read_enterprise_iri)]),
            wire_platform(second_subject_id, [
                            { '@id' => catalogue.fetch('WriteOrders').iri,
                              'dfc-t:scope' => 'WriteOrders',
                              '@type' => 'dfc-t:Scope' }
                          ])
          ]
        }
      )
    end

    it 'round-trips and aggregates unknown scopes' do
      original = described_class.new(owner, platforms_id, [
                                       DfcLinkmlConnector::Dpm::ScopeAssignment.new(
                                         owner, subject_id, [catalogue.fetch('ReadEnterprise')]
                                       ),
                                       DfcLinkmlConnector::Dpm::ScopeAssignment.new(
                                         owner, second_subject_id,
                                         [DfcLinkmlConnector::Dpm::Scope.new(
                                           'ReadEverything', 'http://example.org/scopes#ReadEverything'
                                         )]
                                       )
                                     ])

      imported = described_class.from_json(original.to_h, owner, catalogue)

      expect(imported.owner).to eq(owner)
      expect(imported.id).to eq(platforms_id)
      expect(imported.assignments.map(&:subject)).to eq([subject_id, second_subject_id])
      expect(imported.unknown(catalogue).map(&:notation)).to eq(['ReadEverything'])
      expect(imported.to_h).to eq(original.to_h)
    end

    it 'accepts a bare platforms list' do
      imported = described_class.from_json(
        { '@id' => platforms_id, 'dfc-t:platforms' => [wire_platform(subject_id, [])] },
        owner, catalogue
      )
      expect(imported.assignments.length).to eq(1)
      expect(imported.assignments.first.owner).to eq(owner)
    end

    it 'rejects mismatched owners and malformed collections' do
      expect do
        described_class.new(owner, platforms_id, [
                              DfcLinkmlConnector::Dpm::ScopeAssignment.new(
                                'https://data.example.com/enterprise/other',
                                subject_id, []
                              )
                            ])
      end.to raise_error(ArgumentError, /does not match collection owner/)

      expect { described_class.new('', platforms_id, []) }
        .to raise_error(ArgumentError, /owner/)
      expect { described_class.new(owner, '', []) }
        .to raise_error(ArgumentError, /id/)

      expect do
        described_class.from_json({ 'dfc-t:platforms' => { '@list' => [] } },
                                  owner, catalogue)
      end.to raise_error(ArgumentError, /collection @id/)

      expect do
        described_class.from_json({ '@id' => platforms_id }, owner, catalogue)
      end.to raise_error(ArgumentError, /dfc-t:platforms/)

      expect do
        described_class.from_json(
          { '@id' => platforms_id,
            'dfc-t:platforms' => { '@type' => 'wrong:Type', '@list' => [] } },
          owner, catalogue
        )
      end.to raise_error(ArgumentError, /@type/)

      expect do
        described_class.from_json(
          { '@id' => platforms_id, 'dfc-t:platforms' => { '@type' => 'rdf:List' } },
          owner, catalogue
        )
      end.to raise_error(ArgumentError, /@list/)
    end
  end
end
