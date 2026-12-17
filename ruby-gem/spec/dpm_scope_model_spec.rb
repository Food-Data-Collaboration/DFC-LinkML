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
  let(:subject_id) { 'https://data.example.com/platform/p1' }
  let(:read_enterprise_iri) do
    'http://w3id.org/dfc/taxonomies/v2.0.0/scopes.rdf#ReadEnterprise'
  end

  # The reference client's payload shape, as it appears on the wire. The
  # surrounding document also carries
  # "@context": "https://cdn.startinblox.com/owl/context-bis.jsonld"; the model
  # deliberately does not own that — the context belongs to whatever document
  # the relation is attached to.
  def wire_payload(id, entries)
    {
      '@id' => id,
      'dfc-t:hasAssignedScopes' => { '@type' => 'rdf:List', '@list' => entries }
    }
  end

  def read_enterprise(iri)
    { '@id' => iri, 'dfc-t:scope' => 'ReadEnterprise',
      '@type' => 'dfc-t:Scope' }
  end

  describe '.bundled' do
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
    it "exports the reference client's list shape verbatim" do
      assignment = described_class.new(
        subject_id, [catalogue.fetch('ReadEnterprise')]
      )

      expect(assignment.to_h).to eq(
        wire_payload(subject_id, [read_enterprise(read_enterprise_iri)])
      )
    end

    it 'survives a construct → export → import → re-export round trip' do
      original = described_class.new(
        subject_id,
        [catalogue.fetch('ReadEnterprise'), catalogue.fetch('WriteOrders')]
      )

      exported = original.to_h
      imported = described_class.from_json(exported, nil, catalogue)

      expect(imported.subject).to eq(subject_id)
      expect(imported.scopes.map(&:notation)).to eq(%w[ReadEnterprise WriteOrders])
      # Both halves of scope identity survive: the IRI the UI matches on and
      # the notation that is authoritative.
      expect(imported.scopes.first.iri).to eq(read_enterprise_iri)
      expect(imported.to_h).to eq(exported)
    end

    it 'keeps a scope it does not recognise, rather than dropping it' do
      # Discarding it would be an authorisation decision made invisibly.
      payload = wire_payload(subject_id, [
                               read_enterprise(read_enterprise_iri),
                               { '@id' => 'http://example.org/scopes#ReadEverything',
                                 'dfc-t:scope' => 'ReadEverything',
                                 '@type' => 'dfc-t:Scope' }
                             ])

      assignment = described_class.from_json(payload, nil, catalogue)

      expect(assignment.scopes.length).to eq(2)
      expect(assignment.unknown(catalogue).map(&:notation))
        .to eq(['ReadEverything'])
    end

    it 'accepts a bare array of scope nodes' do
      assignment = described_class.from_json(
        [read_enterprise(read_enterprise_iri)], subject_id, catalogue
      )

      expect(assignment.subject).to eq(subject_id)
      expect(assignment.has?('ReadEnterprise')).to be true
    end

    it 'reads a bare notation literal in the list' do
      assignment = described_class.from_json(
        ['ReadEnterprise'], subject_id, catalogue
      )

      expect(assignment.subject).to eq(subject_id)
      expect(assignment.has?('ReadEnterprise')).to be true
      expect(assignment.scopes.first.iri).to eq(read_enterprise_iri)
    end

    it 'treats an empty @id as absent' do
      assignment = described_class.from_json(
        { '@id' => '', 'dfc-t:hasAssignedScopes' => { '@list' => [] } },
        subject_id, catalogue
      )

      expect(assignment.subject).to eq(subject_id)
    end

    it 'needs a subject from somewhere' do
      expect { described_class.from_json([], nil, catalogue) }
        .to raise_error(ArgumentError, /platform @id/)
    end

    it 'answers by notation, not by IRI' do
      assignment = described_class.new(
        subject_id,
        [DfcLinkmlConnector::Dpm::Scope.new('ReadEnterprise',
                                            'https://elsewhere.example/scopes#ReadEnterprise')]
      )

      expect(assignment.has?('ReadEnterprise')).to be true
      expect(assignment.has?(catalogue.fetch('ReadEnterprise'))).to be true
      expect(assignment.has?('WriteOrders')).to be false
    end
  end
end
