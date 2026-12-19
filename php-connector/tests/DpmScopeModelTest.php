<?php

declare(strict_types=1);

namespace DataFoodConsortium\Connector\Tests;

use DataFoodConsortium\Connector\Dpm\DfcTerms;
use DataFoodConsortium\Connector\Dpm\PlatformScopes;
use DataFoodConsortium\Connector\Dpm\Scope;
use DataFoodConsortium\Connector\Dpm\ScopeAssignment;
use DataFoodConsortium\Connector\Dpm\ScopeCatalogue;
use PHPUnit\Framework\TestCase;

/**
 * The DPM scope model.
 *
 * Scope is a coarse API gate (ADR-0009/ADR-0014): an assignment is necessary
 * but never sufficient, and the grant layer that decides individual operations
 * is separate. These tests cover the assignment relation only — what a platform
 * is allowed to ask for — not whether any particular request is authorised.
 *
 * The wire shape is the one Food-Data-Collaboration/data-sharing-module reads
 * and writes. Its dfc-t: prefix resolves to a GitHub blob URL in the
 * Startinblox context, and hasAssignedScopes is undeclared in the published
 * Technical Ontology, so these strings are matched literally.
 */
final class DpmScopeModelTest extends TestCase
{
    private ScopeCatalogue $catalogue;
    private string $owner = 'https://data.example.com/enterprise/e1';
    private string $subjectId = 'https://data.example.com/platform/p1';
    private string $secondSubjectId = 'https://data.example.com/platform/p2';
    private string $platformsId = 'https://data.example.com/enterprises/e1/platforms';
    private string $readEnterpriseIri =
        'http://w3id.org/dfc/taxonomies/v2.0.0/scopes.rdf#ReadEnterprise';

    protected function setUp(): void
    {
        $this->catalogue = ScopeCatalogue::bundled();
    }

    /**
     * The reference client's platform node shape, as it appears on the wire.
     *
     * The surrounding document also carries
     * "@context": "https://cdn.startinblox.com/owl/context-bis.jsonld". The
     * model deliberately does not own that: the context belongs to whatever
     * document the relation is attached to, and the connector's export sets it.
     */
    private function wirePlatform(
        string $subject,
        array $entries,
        ?string $localId = null
    ): array {
        $node = [
            '@id' => $subject,
            '@type' => DfcTerms::PLATFORM_TYPE,
        ];
        if ($localId !== null) {
            $node[DfcTerms::LOCAL_ID] = $localId;
        }
        $node[DfcTerms::HAS_ASSIGNED_SCOPES] = [
            '@type' => DfcTerms::RDF_LIST,
            '@list' => $entries,
        ];
        return $node;
    }

    private function readEnterprise(string $iri): array
    {
        return [
            '@id' => $iri,
            DfcTerms::SCOPE_TERM => 'ReadEnterprise',
            '@type' => DfcTerms::SCOPE_TYPE,
        ];
    }

    public function testPinsTheUndeclaredDfcTExtensionStringsExactly(): void
    {
        $this->assertSame(
            'https://github.com/datafoodconsortium/ontology/blob/master/'
            . 'src/DFC_TechnicalOntology.owl#',
            DfcTerms::NAMESPACE
        );
        $this->assertSame('dfc-t:', DfcTerms::PREFIX);
        $this->assertSame('dfc-t:hasAssignedScopes', DfcTerms::HAS_ASSIGNED_SCOPES);
        $this->assertSame('dfc-t:Scope', DfcTerms::SCOPE_TYPE);
        $this->assertSame('dfc-t:scope', DfcTerms::SCOPE_TERM);
        $this->assertSame('dfc-t:platforms', DfcTerms::PLATFORMS);
        $this->assertSame('dfc-t:Platform', DfcTerms::PLATFORM_TYPE);
        $this->assertSame('localId', DfcTerms::LOCAL_ID);
        $this->assertSame('rdf:List', DfcTerms::RDF_LIST);
    }

    public function testDerivesItsNotionSetFromTheBundledTaxonomy(): void
    {
        $notations = array_map(
            fn(Scope $scope): string => $scope->notation,
            $this->catalogue->all()
        );
        sort($notations);

        $this->assertSame(
            ['ReadEnterprise', 'ReadOrders', 'ReadProducts',
             'WriteEnterprise', 'WriteOrders', 'WriteProducts'],
            $notations
        );
    }

    public function testMintsVersionedConceptIrisMatchingTheBundledContext(): void
    {
        // Expanding the bundled dfc-s:ReadEnterprise CURIE yields
        // …/taxonomies/v2.0.0/scopes.rdf#ReadEnterprise; the minted IRI must be
        // the same, so it never follows the default branch to a later taxonomy.
        $this->assertSame(
            $this->readEnterpriseIri,
            $this->catalogue->fetch('ReadEnterprise')->iri
        );
        $this->assertSame(
            ScopeCatalogue::IRI_BASE . 'ReadEnterprise',
            $this->readEnterpriseIri
        );
    }

    public function testPinsIriBaseToTheBundledTaxonomyDfcSPrefix(): void
    {
        // One source for the namespace: the bundle's own @context. A taxonomy
        // bump must move both, or this fails.
        $bundle = json_decode(file_get_contents(ScopeCatalogue::bundledPath()), true);
        $this->assertSame($bundle['@context']['dfc-s'], ScopeCatalogue::IRI_BASE);
    }

    public function testResolvesTheLegacyUnversionedIriToTheSameScope(): void
    {
        // Payloads written before the namespace was pinned carry the bare
        // …/taxonomies/scopes.rdf#… form; it must still resolve.
        $legacy = 'http://w3id.org/dfc/taxonomies/scopes.rdf#ReadEnterprise';
        $this->assertSame(
            'ReadEnterprise',
            $this->catalogue->byIri($legacy)?->notation
        );
        $this->assertSame(
            'ReadEnterprise',
            $this->catalogue->byIri($this->readEnterpriseIri)?->notation
        );
    }

    public function testDoesNotAliasADifferentTaxonomyVersion(): void
    {
        // A v3 IRI is a different term, never an alias for the v2 one.
        $v3 = 'http://w3id.org/dfc/taxonomies/v3.0.0/scopes.rdf#ReadEnterprise';
        $this->assertNull($this->catalogue->byIri($v3));
    }

    public function testRefusesANotationTheTaxonomyDoesNotDeclare(): void
    {
        $this->expectException(\InvalidArgumentException::class);
        $this->expectExceptionMessageMatches('/Unknown DFC scope/');

        $this->catalogue->fetch('ReadEverything');
    }

    public function testExportsTheReferenceClientsPlatformNodeShape(): void
    {
        $assignment = new ScopeAssignment(
            $this->owner,
            $this->subjectId,
            [$this->catalogue->fetch('ReadEnterprise')],
            'plat-1'
        );

        $this->assertSame(
            $this->wirePlatform(
                $this->subjectId,
                [$this->readEnterprise($this->readEnterpriseIri)],
                'plat-1'
            ),
            $assignment->toArray()
        );
    }

    public function testKeepsOwnerAndAuditMetadataOffTheWire(): void
    {
        $assignment = new ScopeAssignment(
            $this->owner,
            $this->subjectId,
            [$this->catalogue->fetch('ReadEnterprise')],
            'plat-1',
            'https://id.example.com/users/alice',
            '2026-08-29T10:30:00Z'
        );

        $this->assertSame($this->owner, $assignment->owner);
        $this->assertSame('https://id.example.com/users/alice', $assignment->decidedBy);
        $this->assertSame('2026-08-29T10:30:00Z', $assignment->decidedAt);
        $wire = $assignment->toArray();
        $this->assertArrayNotHasKey('owner', $wire);
        $this->assertArrayNotHasKey('decidedBy', $wire);
        $this->assertArrayNotHasKey('decidedAt', $wire);
    }

    public function testSurvivesAConstructExportImportReexportRoundTrip(): void
    {
        $original = new ScopeAssignment(
            $this->owner,
            $this->subjectId,
            [
                $this->catalogue->fetch('ReadEnterprise'),
                $this->catalogue->fetch('WriteOrders'),
            ],
            'plat-1'
        );

        $exported = $original->toArray();
        $imported = ScopeAssignment::fromArray($exported, $this->owner, $this->catalogue);

        $this->assertSame($this->owner, $imported->owner);
        $this->assertSame($this->subjectId, $imported->subject);
        $this->assertSame('plat-1', $imported->localId);
        $this->assertSame(
            ['ReadEnterprise', 'WriteOrders'],
            array_map(fn(Scope $scope): string => $scope->notation, $imported->scopes)
        );
        // Both halves of scope identity survive: the IRI the UI matches on and
        // the notation that is authoritative.
        $this->assertSame($this->readEnterpriseIri, $imported->scopes[0]->iri);
        $this->assertSame($exported, $imported->toArray());
    }

    public function testValidatesDecidedAtAsAnIso8601UtcTimestamp(): void
    {
        $assignment = new ScopeAssignment(
            $this->owner,
            $this->subjectId,
            [],
            null,
            null,
            '2026-08-29T10:30:00.123456Z'
        );
        $this->assertSame('2026-08-29T10:30:00.123456Z', $assignment->decidedAt);

        foreach ([
            '2026-08-29',
            '2026-08-29T10:30:00+00:00',
            '2026-08-29T10:30:00',
            '2026-02-30T10:30:00Z',
            '2026-13-01T00:00:00Z',
            '2026-01-01T24:00:00Z',
            '2026-01-01T00:00:60Z',
            'not-a-timestamp',
        ] as $bad) {
            try {
                new ScopeAssignment($this->owner, $this->subjectId, [], null, null, $bad);
                $this->fail('Expected rejection of decidedAt ' . $bad);
            } catch (\InvalidArgumentException $e) {
                $this->assertMatchesRegularExpression('/ISO-8601 UTC timestamp/', $e->getMessage());
            }
        }
    }

    public function testRejectsEmptyMetadataStringsAndInvalidOwnerSubject(): void
    {
        foreach ([
            fn() => new ScopeAssignment($this->owner, $this->subjectId, [], ''),
            fn() => new ScopeAssignment(
                $this->owner,
                $this->subjectId,
                [],
                null,
                ''
            ),
            fn() => new ScopeAssignment('', $this->subjectId, []),
            fn() => new ScopeAssignment($this->owner, '', []),
            fn() => ScopeAssignment::fromArray(
                ['@id' => $this->subjectId,
                 DfcTerms::HAS_ASSIGNED_SCOPES => ['@list' => []]],
                '',
                $this->catalogue
            ),
        ] as $index => $call) {
            try {
                $call();
                $this->fail('Expected rejection in case ' . $index);
            } catch (\InvalidArgumentException) {
                $this->addToAssertionCount(1);
            }
        }
    }

    public function testAcceptsABareArrayANodeLevelListAndBareNotations(): void
    {
        $entry = $this->readEnterprise($this->readEnterpriseIri);

        $bare = ScopeAssignment::fromArray(
            ['@id' => $this->subjectId, DfcTerms::HAS_ASSIGNED_SCOPES => [$entry]],
            $this->owner,
            $this->catalogue
        );
        $this->assertSame($this->subjectId, $bare->subject);
        $this->assertTrue($bare->has('ReadEnterprise'));

        $nodeLevel = ScopeAssignment::fromArray(
            ['@id' => $this->subjectId, '@list' => [$entry]],
            $this->owner,
            $this->catalogue
        );
        $this->assertSame($this->subjectId, $nodeLevel->subject);
        $this->assertTrue($nodeLevel->has('ReadEnterprise'));

        $literal = ScopeAssignment::fromArray(
            ['@id' => $this->subjectId,
             DfcTerms::HAS_ASSIGNED_SCOPES => [
                 '@type' => DfcTerms::RDF_LIST,
                 '@list' => ['ReadEnterprise'],
             ]],
            $this->owner,
            $this->catalogue
        );
        $this->assertSame($this->subjectId, $literal->subject);
        $this->assertTrue($literal->has('ReadEnterprise'));
        $this->assertSame($this->readEnterpriseIri, $literal->scopes[0]->iri);
    }

    public function testResolvesAScopeElementWithMissingOrEmptyIdViaTheCatalogue(): void
    {
        foreach ([null, ''] as $id) {
            $element = [
                DfcTerms::SCOPE_TERM => 'ReadEnterprise',
                '@type' => DfcTerms::SCOPE_TYPE,
            ];
            if ($id !== null) {
                $element['@id'] = $id;
            }
            $assignment = ScopeAssignment::fromArray(
                ['@id' => $this->subjectId,
                 DfcTerms::HAS_ASSIGNED_SCOPES => ['@list' => [$element]]],
                $this->owner,
                $this->catalogue
            );
            $this->assertSame($this->subjectId, $assignment->subject);
            $this->assertSame($this->readEnterpriseIri, $assignment->scopes[0]->iri);
        }
    }

    public function testKeepsAScopeItDoesNotRecogniseRatherThanDroppingIt(): void
    {
        // Discarding it would be an authorisation decision made invisibly.
        $payload = $this->wirePlatform($this->subjectId, [
            $this->readEnterprise('http://w3id.org/dfc/taxonomies/scopes.rdf#ReadEnterprise'),
            [
                '@id' => 'http://example.org/scopes#ReadEverything',
                DfcTerms::SCOPE_TERM => 'ReadEverything',
                '@type' => DfcTerms::SCOPE_TYPE,
            ],
        ]);

        $assignment = ScopeAssignment::fromArray($payload, $this->owner, $this->catalogue);

        $this->assertCount(2, $assignment->scopes);
        $this->assertSame(
            ['ReadEverything'],
            array_map(
                fn(Scope $scope): string => $scope->notation,
                $assignment->unknown($this->catalogue)
            )
        );
    }

    public function testAcceptsTypeArraysCarryingPlatformType(): void
    {
        $assignment = ScopeAssignment::fromArray(
            [
                '@id' => $this->subjectId,
                '@type' => ['other:Thing', DfcTerms::PLATFORM_TYPE],
                DfcTerms::HAS_ASSIGNED_SCOPES => ['@list' => []],
            ],
            $this->owner,
            $this->catalogue
        );
        $this->assertSame($this->subjectId, $assignment->subject);
    }

    public function testRejectsMissingIdWrongTypeOrMissingList(): void
    {
        foreach ([
            'platform @id' => fn() => ScopeAssignment::fromArray(
                [DfcTerms::HAS_ASSIGNED_SCOPES => ['@list' => []]],
                $this->owner,
                $this->catalogue
            ),
            'platform @id' => fn() => ScopeAssignment::fromArray(
                ['@id' => '', DfcTerms::HAS_ASSIGNED_SCOPES => ['@list' => []]],
                $this->owner,
                $this->catalogue
            ),
            '@type' => fn() => ScopeAssignment::fromArray(
                [
                    '@id' => $this->subjectId,
                    '@type' => DfcTerms::SCOPE_TYPE,
                    DfcTerms::HAS_ASSIGNED_SCOPES => ['@list' => []],
                ],
                $this->owner,
                $this->catalogue
            ),
            'hasAssignedScopes' => fn() => ScopeAssignment::fromArray(
                ['@id' => $this->subjectId],
                $this->owner,
                $this->catalogue
            ),
            '@list' => fn() => ScopeAssignment::fromArray(
                [
                    '@id' => $this->subjectId,
                    DfcTerms::HAS_ASSIGNED_SCOPES => ['@type' => DfcTerms::RDF_LIST],
                ],
                $this->owner,
                $this->catalogue
            ),
            'Not a DPM platform node' => fn() => ScopeAssignment::fromArray(
                [],
                $this->owner,
                $this->catalogue
            ),
        ] as $pattern => $call) {
            try {
                $call();
                $this->fail('Expected rejection matching ' . $pattern);
            } catch (\InvalidArgumentException $e) {
                $this->assertMatchesRegularExpression('/' . preg_quote($pattern, '/') . '/', $e->getMessage());
            }
        }
    }

    public function testRejectsNonStringLocalIdAndMalformedScopeNodes(): void
    {
        try {
            ScopeAssignment::fromArray(
                [
                    '@id' => $this->subjectId,
                    DfcTerms::LOCAL_ID => 7,
                    DfcTerms::HAS_ASSIGNED_SCOPES => ['@list' => []],
                ],
                $this->owner,
                $this->catalogue
            );
            $this->fail('Expected rejection of non-string localId');
        } catch (\InvalidArgumentException $e) {
            $this->assertMatchesRegularExpression('/localId/', $e->getMessage());
        }

        try {
            ScopeAssignment::fromArray(
                [
                    '@id' => $this->subjectId,
                    DfcTerms::HAS_ASSIGNED_SCOPES => ['@list' => [['@id' => 'x']]],
                ],
                $this->owner,
                $this->catalogue
            );
            $this->fail('Expected rejection of malformed scope node');
        } catch (\InvalidArgumentException $e) {
            $this->assertMatchesRegularExpression('/dfc-t:scope/', $e->getMessage());
        }
    }

    public function testAnswersByNotationNotByIri(): void
    {
        $assignment = new ScopeAssignment($this->owner, $this->subjectId, [
            new Scope('ReadEnterprise', 'https://elsewhere.example/scopes#ReadEnterprise'),
        ]);

        $this->assertTrue($assignment->has('ReadEnterprise'));
        $this->assertTrue($assignment->has($this->catalogue->fetch('ReadEnterprise')));
        $this->assertFalse($assignment->has('WriteOrders'));
    }

    public function testPlatformScopesExportsTheCollectionDocumentShape(): void
    {
        $read = new ScopeAssignment(
            $this->owner,
            $this->subjectId,
            [$this->catalogue->fetch('ReadEnterprise')]
        );
        $write = new ScopeAssignment(
            $this->owner,
            $this->secondSubjectId,
            [$this->catalogue->fetch('WriteOrders')]
        );
        $collection = new PlatformScopes($this->owner, $this->platformsId, [$read, $write]);

        $this->assertSame(
            [
                '@id' => $this->platformsId,
                DfcTerms::PLATFORMS => [
                    '@type' => DfcTerms::RDF_LIST,
                    '@list' => [
                        $this->wirePlatform(
                            $this->subjectId,
                            [$this->readEnterprise($this->readEnterpriseIri)]
                        ),
                        $this->wirePlatform($this->secondSubjectId, [[
                            '@id' => $this->catalogue->fetch('WriteOrders')->iri,
                            DfcTerms::SCOPE_TERM => 'WriteOrders',
                            '@type' => DfcTerms::SCOPE_TYPE,
                        ]]),
                    ],
                ],
            ],
            $collection->toArray()
        );
    }

    public function testPlatformScopesRoundTripsAndAggregatesUnknownScopes(): void
    {
        $original = new PlatformScopes($this->owner, $this->platformsId, [
            new ScopeAssignment(
                $this->owner,
                $this->subjectId,
                [$this->catalogue->fetch('ReadEnterprise')]
            ),
            new ScopeAssignment(
                $this->owner,
                $this->secondSubjectId,
                [new Scope('ReadEverything', 'http://example.org/scopes#ReadEverything')]
            ),
        ]);

        $imported = PlatformScopes::fromArray(
            $original->toArray(),
            $this->owner,
            $this->catalogue
        );

        $this->assertSame($this->owner, $imported->owner);
        $this->assertSame($this->platformsId, $imported->id);
        $this->assertSame(
            [$this->subjectId, $this->secondSubjectId],
            array_map(fn(ScopeAssignment $a): string => $a->subject, $imported->assignments)
        );
        $this->assertSame(
            ['ReadEverything'],
            array_map(
                fn(Scope $scope): string => $scope->notation,
                $imported->unknown($this->catalogue)
            )
        );
        $this->assertSame($original->toArray(), $imported->toArray());
    }

    public function testPlatformScopesAcceptsABarePlatformsList(): void
    {
        $imported = PlatformScopes::fromArray(
            [
                '@id' => $this->platformsId,
                DfcTerms::PLATFORMS => [$this->wirePlatform($this->subjectId, [])],
            ],
            $this->owner,
            $this->catalogue
        );
        $this->assertCount(1, $imported->assignments);
        $this->assertSame($this->owner, $imported->assignments[0]->owner);
    }

    public function testPlatformScopesRejectsMismatchedOwnersAndMalformedCollections(): void
    {
        try {
            new PlatformScopes($this->owner, $this->platformsId, [
                new ScopeAssignment(
                    'https://data.example.com/enterprise/other',
                    $this->subjectId,
                    []
                ),
            ]);
            $this->fail('Expected mismatched owner rejection');
        } catch (\InvalidArgumentException $e) {
            $this->assertMatchesRegularExpression('/does not match collection owner/', $e->getMessage());
        }

        foreach ([
            'owner' => fn() => new PlatformScopes('', $this->platformsId, []),
            'id' => fn() => new PlatformScopes($this->owner, '', []),
            'collection @id' => fn() => PlatformScopes::fromArray(
                [DfcTerms::PLATFORMS => ['@list' => []]],
                $this->owner,
                $this->catalogue
            ),
            'dfc-t:platforms' => fn() => PlatformScopes::fromArray(
                ['@id' => $this->platformsId],
                $this->owner,
                $this->catalogue
            ),
            '@type' => fn() => PlatformScopes::fromArray(
                [
                    '@id' => $this->platformsId,
                    DfcTerms::PLATFORMS => ['@type' => 'wrong:Type', '@list' => []],
                ],
                $this->owner,
                $this->catalogue
            ),
            '@list' => fn() => PlatformScopes::fromArray(
                [
                    '@id' => $this->platformsId,
                    DfcTerms::PLATFORMS => ['@type' => DfcTerms::RDF_LIST],
                ],
                $this->owner,
                $this->catalogue
            ),
        ] as $pattern => $call) {
            try {
                $call();
                $this->fail('Expected rejection matching ' . $pattern);
            } catch (\InvalidArgumentException $e) {
                $this->assertMatchesRegularExpression('/' . preg_quote($pattern, '/') . '/', $e->getMessage());
            }
        }
    }
}
