require 'spec_helper'

# Scope-derived API routing.
#
# The taxonomy supplies the scope set; this table supplies which endpoint each
# scope guards. The two are bound at startup: a shipped scope with no route or
# a route naming an unknown scope must fail loudly, never silently.
RSpec.describe DfcLinkmlConnector::Dpm::ScopeRouter do
  let(:catalogue) { DfcLinkmlConnector::Dpm::ScopeCatalogue.bundled }
  let(:router) { described_class.new(catalogue) }

  it 'pins the explicit route table keyed on skos:notation' do
    expect(described_class::ROUTES).to eq(
      [
        { notation: 'ReadEnterprise', segment: 'enterprises', verb: 'GET' },
        { notation: 'WriteEnterprise', segment: 'enterprises', verb: 'PUT' },
        { notation: 'ReadProducts', segment: 'products', verb: 'GET' },
        { notation: 'WriteProducts', segment: 'products', verb: 'PUT' },
        { notation: 'ReadOrders', segment: 'orders', verb: 'GET' },
        { notation: 'WriteOrders', segment: 'orders', verb: 'PUT' }
      ]
    )
  end

  it 'maps every shipped scope to its segment and verb' do
    segments = catalogue.all.to_h { |scope| [scope.notation, router.segment(scope)] }
    verbs = catalogue.all.to_h { |scope| [scope.notation, router.verb(scope)] }
    expect(segments).to eq(
      'ReadEnterprise' => 'enterprises',
      'WriteEnterprise' => 'enterprises',
      'ReadProducts' => 'products',
      'WriteProducts' => 'products',
      'ReadOrders' => 'orders',
      'WriteOrders' => 'orders'
    )
    expect(verbs).to eq(
      'ReadEnterprise' => 'GET',
      'WriteEnterprise' => 'PUT',
      'ReadProducts' => 'GET',
      'WriteProducts' => 'PUT',
      'ReadOrders' => 'GET',
      'WriteOrders' => 'PUT'
    )
    # Scope instances and bare notations answer the same.
    expect(router.segment(catalogue.fetch('ReadOrders'))).to eq('orders')
    expect(router.verb('WriteProducts')).to eq('PUT')
  end

  it 'maps a segment and verb back to its scope' do
    described_class::ROUTES.each do |route|
      expect(router.scope_for(route[:segment], route[:verb]).notation)
        .to eq(route[:notation])
    end
    # HTTP verbs are case-insensitive.
    expect(router.scope_for('enterprises', 'get').notation).to eq('ReadEnterprise')
    expect(router.scope_for('enterprises', 'put').notation).to eq('WriteEnterprise')
  end

  it 'fails loudly for unknown scopes, segments and verbs' do
    expect { router.segment('ReadEverything') }
      .to raise_error(ArgumentError, /Unknown DFC scope/)
    expect { router.verb(DfcLinkmlConnector::Dpm::Scope.new('ReadEverything', 'x')) }
      .to raise_error(ArgumentError, /Unknown DFC scope/)
    expect { router.scope_for('unknown', 'GET') }
      .to raise_error(ArgumentError, %r{No DFC scope routes GET /unknown})
    expect { router.scope_for('enterprises', 'POST') }
      .to raise_error(ArgumentError, /Unsupported HTTP verb/)
  end

  it 'fails startup validation when the catalogue and table disagree' do
    extra = DfcLinkmlConnector::Dpm::ScopeCatalogue.new(
      catalogue.all + [DfcLinkmlConnector::Dpm::Scope.new('ReadEverything', 'x')]
    )
    expect { described_class.new(extra) }.to raise_error(
      ArgumentError,
      /route table does not match the scope catalogue.*no route for shipped scopes: ReadEverything/
    )

    subset = DfcLinkmlConnector::Dpm::ScopeCatalogue.new(catalogue.all[1..])
    expect { described_class.new(subset) }.to raise_error(
      ArgumentError,
      /route table does not match the scope catalogue.*routes naming unknown scopes: ReadEnterprise/
    )
  end

  it 'builds DPM paths with percent-encoded segments' do
    expect(router.platforms_path('ent_1')).to eq('/enterprises/ent_1/platforms')
    expect(router.platform_path('ent_1', 'plat-1'))
      .to eq('/enterprises/ent_1/platforms/plat-1')

    # Unreserved characters survive (A-Z a-z 0-9 - . _ ~); everything else,
    # including the separators, is percent-encoded as UTF-8 bytes.
    expect(router.platforms_path('a b/c?d#e%f'))
      .to eq('/enterprises/a%20b%2Fc%3Fd%23e%25f/platforms')
    expect(router.platform_path('org/1', 'id with space'))
      .to eq('/enterprises/org%2F1/platforms/id%20with%20space')
    expect(router.platform_path('entrée', 'plat~1'))
      .to eq('/enterprises/entr%C3%A9e/platforms/plat~1')
    expect(router.platforms_path("a!b'c(d)e*f"))
      .to eq('/enterprises/a%21b%27c%28d%29e%2Af/platforms')
    expect(router.platform_path('e1', 'a…é'))
      .to eq('/enterprises/e1/platforms/a%E2%80%A6%C3%A9')
  end

  it 'rejects empty owner and localId' do
    expect { router.platforms_path('') }.to raise_error(ArgumentError, /owner/)
    expect { router.platform_path('e1', '') }.to raise_error(ArgumentError, /localId/)
  end
end
