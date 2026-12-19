<?php

declare(strict_types=1);

namespace DataFoodConsortium\Connector\Tests;

use DataFoodConsortium\Connector\Dpm\FileScopeStore;
use DataFoodConsortium\Connector\Dpm\InMemoryScopeStore;
use DataFoodConsortium\Connector\Dpm\Scope;
use DataFoodConsortium\Connector\Dpm\ScopeAssignment;
use DataFoodConsortium\Connector\Dpm\ScopeCatalogue;
use DataFoodConsortium\Connector\Dpm\ScopeStore;
use DataFoodConsortium\Connector\Dpm\ScopeStoreException;
use DataFoodConsortium\Connector\Dpm\ScopeVerdict;
use PHPUnit\Framework\TestCase;

/**
 * The scope store gate.
 *
 * The verdict is a coarse gate and has three outcomes only: `allowed`,
 * `no-grant` and `unknown-scope`. Backend failures throw ScopeStoreException
 * instead of returning a verdict so an outage can never masquerade as "no
 * grant" (or, worse, become permissive).
 */
final class DpmScopeStoreTest extends TestCase
{
    private ScopeCatalogue $catalogue;
    private string $owner = 'https://data.example.com/enterprise/e1';
    private string $otherOwner = 'https://data.example.com/enterprise/e2';
    private string $subject = 'https://data.example.com/platform/p1';
    private string $otherSubject = 'https://data.example.com/platform/p2';

    /** @var string[] */
    private array $tempDirs = [];

    protected function setUp(): void
    {
        $this->catalogue = ScopeCatalogue::bundled();
    }

    protected function tearDown(): void
    {
        foreach ($this->tempDirs as $dir) {
            $this->removeTree($dir);
        }
    }

    private function tempDir(): string
    {
        $dir = sys_get_temp_dir() . '/dfc-scope-store-' . bin2hex(random_bytes(8));
        mkdir($dir, 0777, true);
        $this->tempDirs[] = $dir;
        return $dir;
    }

    private function removeTree(string $dir): void
    {
        if (!is_dir($dir)) {
            return;
        }
        foreach (scandir($dir) ?: [] as $entry) {
            if ($entry === '.' || $entry === '..') {
                continue;
            }
            $path = $dir . '/' . $entry;
            if (is_dir($path)) {
                $this->removeTree($path);
            } else {
                @unlink($path);
            }
        }
        @rmdir($dir);
    }

    /** @return array<string, array{string}> */
    public static function storeKinds(): array
    {
        return [
            'InMemoryScopeStore' => ['memory'],
            'FileScopeStore' => ['file'],
        ];
    }

    private function storeFor(string $kind): ScopeStore
    {
        return $kind === 'memory'
            ? new InMemoryScopeStore($this->catalogue)
            : new FileScopeStore($this->tempDir() . '/scopes.json', $this->catalogue);
    }

    /**
     * @dataProvider storeKinds
     */
    public function testReturnsNoGrantAndUnknownScopeOnAnEmptyStore(string $kind): void
    {
        $store = $this->storeFor($kind);
        $this->assertSame(
            ScopeVerdict::NO_GRANT,
            $store->check($this->owner, $this->subject, 'ReadEnterprise')
        );
        $this->assertSame(
            ScopeVerdict::UNKNOWN_SCOPE,
            $store->check($this->owner, $this->subject, 'ReadEverything')
        );
        $this->assertNull($store->get($this->owner, $this->subject));
        $this->assertSame([], $store->list($this->owner));
        $this->assertFalse($store->remove($this->owner, $this->subject));
    }

    /**
     * @dataProvider storeKinds
     */
    public function testStoresReadsAndChecksAnAssignment(string $kind): void
    {
        $store = $this->storeFor($kind);
        $store->put(
            $this->owner,
            $this->subject,
            [
                $this->catalogue->fetch('ReadEnterprise'),
                new Scope('WriteOrders', 'https://elsewhere.example/scopes#WriteOrders'),
            ],
            'plat-1',
            'https://id.example.com/users/alice',
            '2026-08-29T10:30:00Z'
        );

        $stored = $store->get($this->owner, $this->subject);
        $this->assertNotNull($stored);
        $this->assertSame($this->owner, $stored->owner);
        $this->assertSame($this->subject, $stored->subject);
        $this->assertSame('plat-1', $stored->localId);
        $this->assertSame('https://id.example.com/users/alice', $stored->decidedBy);
        $this->assertSame('2026-08-29T10:30:00Z', $stored->decidedAt);
        $this->assertSame(
            ['ReadEnterprise', 'WriteOrders'],
            array_map(fn(Scope $s): string => $s->notation, $stored->scopes)
        );
        // The stored IRI is canonicalised from the catalogue for the notation.
        $this->assertSame(
            $this->catalogue->fetch('WriteOrders')->iri,
            $stored->scopes[1]->iri
        );

        $this->assertSame(
            ScopeVerdict::ALLOWED,
            $store->check($this->owner, $this->subject, 'ReadEnterprise')
        );
        $this->assertSame(
            ScopeVerdict::ALLOWED,
            $store->check($this->owner, $this->subject, $this->catalogue->fetch('WriteOrders'))
        );
        $this->assertSame(
            ScopeVerdict::NO_GRANT,
            $store->check($this->owner, $this->subject, 'ReadOrders')
        );
        $this->assertSame(
            ScopeVerdict::UNKNOWN_SCOPE,
            $store->check($this->owner, $this->subject, 'ReadEverything')
        );
        $this->assertSame(
            ScopeVerdict::NO_GRANT,
            $store->check($this->owner, $this->otherSubject, 'ReadEnterprise')
        );
        $this->assertSame(
            ScopeVerdict::NO_GRANT,
            $store->check($this->otherOwner, $this->subject, 'ReadEnterprise')
        );
    }

    /**
     * @dataProvider storeKinds
     */
    public function testReplacesTheAssignmentForTheSameOwnerAndSubject(string $kind): void
    {
        $store = $this->storeFor($kind);
        $store->put($this->owner, $this->subject, [$this->catalogue->fetch('ReadEnterprise')]);
        $store->put($this->owner, $this->subject, [$this->catalogue->fetch('WriteProducts')]);

        $this->assertCount(1, $store->list($this->owner));
        $this->assertSame(
            ScopeVerdict::NO_GRANT,
            $store->check($this->owner, $this->subject, 'ReadEnterprise')
        );
        $this->assertSame(
            ScopeVerdict::ALLOWED,
            $store->check($this->owner, $this->subject, 'WriteProducts')
        );
    }

    /**
     * @dataProvider storeKinds
     */
    public function testAcceptsAnEmptyScopeListAsAnExplicitRevocation(string $kind): void
    {
        $store = $this->storeFor($kind);
        $store->put($this->owner, $this->subject, [$this->catalogue->fetch('ReadEnterprise')]);
        $store->put($this->owner, $this->subject, []);

        $this->assertSame([], $store->get($this->owner, $this->subject)->scopes);
        $this->assertSame(
            ScopeVerdict::NO_GRANT,
            $store->check($this->owner, $this->subject, 'ReadEnterprise')
        );
    }

    /**
     * @dataProvider storeKinds
     */
    public function testListsOwnersSeparatelyOrderedBySubject(string $kind): void
    {
        $store = $this->storeFor($kind);
        $store->put($this->owner, $this->otherSubject, [$this->catalogue->fetch('ReadOrders')]);
        $store->put($this->owner, $this->subject, [$this->catalogue->fetch('ReadOrders')]);
        $store->put($this->otherOwner, $this->subject, [$this->catalogue->fetch('WriteOrders')]);

        $subjects = fn(ScopeAssignment $a): string => $a->subject;
        $this->assertSame(
            [$this->subject, $this->otherSubject],
            array_map($subjects, $store->list($this->owner))
        );
        $this->assertSame(
            [$this->subject],
            array_map($subjects, $store->list($this->otherOwner))
        );
        $this->assertSame([], $store->list('https://data.example.com/enterprise/none'));
    }

    /**
     * @dataProvider storeKinds
     */
    public function testRemovesAnAssignment(string $kind): void
    {
        $store = $this->storeFor($kind);
        $store->put($this->owner, $this->subject, [$this->catalogue->fetch('ReadOrders')]);
        $this->assertTrue($store->remove($this->owner, $this->subject));
        $this->assertFalse($store->remove($this->owner, $this->subject));
        $this->assertNull($store->get($this->owner, $this->subject));
        $this->assertSame(
            ScopeVerdict::NO_GRANT,
            $store->check($this->owner, $this->subject, 'ReadOrders')
        );
    }

    /**
     * @dataProvider storeKinds
     */
    public function testRejectsUnknownScopesAndMalformedArgumentsOnPut(string $kind): void
    {
        $store = $this->storeFor($kind);

        try {
            $store->put($this->owner, $this->subject, [new Scope('ReadEverything', 'x')]);
            $this->fail('Expected rejection of unknown scope');
        } catch (\InvalidArgumentException $e) {
            $this->assertMatchesRegularExpression(
                '/Cannot store unknown DFC scope "ReadEverything"/',
                $e->getMessage()
            );
        }
        $this->assertNull($store->get($this->owner, $this->subject));

        foreach ([
            '/owner/' => fn() => $store->put('', $this->subject, []),
            '/subject/' => fn() => $store->put($this->owner, '', []),
            '/ISO-8601 UTC timestamp/' => fn() => $store->put(
                $this->owner,
                $this->subject,
                [],
                null,
                null,
                '2024-02-30T00:00:00Z'
            ),
            '/subject/' => fn() => $store->get($this->owner, ''),
            '/owner/' => fn() => $store->list(''),
        ] as $pattern => $call) {
            try {
                $call();
                $this->fail('Expected rejection matching ' . $pattern);
            } catch (\InvalidArgumentException $e) {
                $this->assertMatchesRegularExpression($pattern, $e->getMessage());
            }
        }
    }

    public function testFileStorePersistsAcrossInstancesInADeterministicEnvelope(): void
    {
        $file = $this->tempDir() . '/scopes.json';
        $first = new FileScopeStore($file, $this->catalogue);
        $first->put(
            $this->owner,
            $this->subject,
            [$this->catalogue->fetch('ReadEnterprise')],
            'plat-1',
            'https://id.example.com/users/alice',
            '2026-08-29T10:30:00Z'
        );
        $first->put($this->owner, $this->otherSubject, [$this->catalogue->fetch('WriteOrders')]);

        $raw = json_decode(file_get_contents($file), true);
        $expectedEntries = [
            [
                'owner' => $this->owner,
                'subject' => $this->subject,
                'localId' => 'plat-1',
                'scopes' => ['ReadEnterprise'],
                'decidedBy' => 'https://id.example.com/users/alice',
                'decidedAt' => '2026-08-29T10:30:00Z',
            ],
            [
                'owner' => $this->owner,
                'subject' => $this->otherSubject,
                'scopes' => ['WriteOrders'],
            ],
        ];
        usort(
            $expectedEntries,
            fn(array $a, array $b): int => strcmp($a['owner'], $b['owner'])
                ?: strcmp($a['subject'], $b['subject'])
        );
        $this->assertSame(
            ['version' => 1, 'assignments' => $expectedEntries],
            $raw
        );

        $reopened = new FileScopeStore($file, $this->catalogue);
        $this->assertSame(
            ScopeVerdict::ALLOWED,
            $reopened->check($this->owner, $this->subject, 'ReadEnterprise')
        );
        $this->assertSame(
            'https://id.example.com/users/alice',
            $reopened->get($this->owner, $this->subject)->decidedBy
        );
        $this->assertNull($reopened->get($this->owner, $this->otherSubject)->localId);
    }

    public function testFileStoreTreatsAMissingFileAsAnEmptyStore(): void
    {
        $store = new FileScopeStore(
            $this->tempDir() . '/does-not-exist.json',
            $this->catalogue
        );
        $this->assertSame([], $store->list($this->owner));
        $this->assertNull($store->get($this->owner, $this->subject));
        $this->assertSame(
            ScopeVerdict::NO_GRANT,
            $store->check($this->owner, $this->subject, 'ReadEnterprise')
        );
    }

    public function testFileStoreFailsClosedWithScopeStoreExceptionOnInvalidJson(): void
    {
        $file = $this->tempDir() . '/scopes.json';
        file_put_contents($file, '{not json');
        $store = new FileScopeStore($file, $this->catalogue);

        foreach ([
            fn() => $store->check($this->owner, $this->subject, 'ReadEnterprise'),
            fn() => $store->get($this->owner, $this->subject),
            fn() => $store->list($this->owner),
            fn() => $store->put($this->owner, $this->subject, []),
        ] as $call) {
            try {
                $call();
                $this->fail('Expected ScopeStoreException');
            } catch (ScopeStoreException) {
                $this->addToAssertionCount(1);
            }
        }
    }

    public function testFileStoreFailsClosedOnUnsupportedFormatsAndMalformedEntries(): void
    {
        $cases = [
            'not an object' => [],
            'unsupported version' => ['version' => 2, 'assignments' => []],
            'assignments not array' => ['version' => 1, 'assignments' => new \stdClass()],
            'assignment not object' => ['version' => 1, 'assignments' => ['nope']],
            'missing owner' => [
                'version' => 1,
                'assignments' => [['subject' => $this->subject, 'scopes' => ['ReadEnterprise']]],
            ],
            'missing subject' => [
                'version' => 1,
                'assignments' => [['owner' => $this->owner, 'scopes' => ['ReadEnterprise']]],
            ],
            'scopes not array' => [
                'version' => 1,
                'assignments' => [[
                    'owner' => $this->owner,
                    'subject' => $this->subject,
                    'scopes' => 'ReadEnterprise',
                ]],
            ],
            'unknown scope' => [
                'version' => 1,
                'assignments' => [[
                    'owner' => $this->owner,
                    'subject' => $this->subject,
                    'scopes' => ['ReadEverything'],
                ]],
            ],
            'invalid decidedAt' => [
                'version' => 1,
                'assignments' => [[
                    'owner' => $this->owner,
                    'subject' => $this->subject,
                    'scopes' => [],
                    'decidedAt' => '2026-02-30T00:00:00Z',
                ]],
            ],
            'duplicate assignment' => [
                'version' => 1,
                'assignments' => [
                    ['owner' => $this->owner, 'subject' => $this->subject, 'scopes' => []],
                    ['owner' => $this->owner, 'subject' => $this->subject, 'scopes' => ['ReadOrders']],
                ],
            ],
        ];

        foreach ($cases as $label => $doc) {
            $file = $this->tempDir() . '/scopes.json';
            // Encode an explicit object for "assignments not array" so it is
            // not indistinguishable from a list on decode.
            file_put_contents($file, json_encode($doc));
            $store = new FileScopeStore($file, $this->catalogue);
            try {
                $store->check($this->owner, $this->subject, 'ReadEnterprise');
                $this->fail('Expected ScopeStoreException for ' . $label);
            } catch (ScopeStoreException) {
                $this->addToAssertionCount(1);
            }
        }
    }

    public function testFileStoreFailsClosedWhenThePathCannotBeReadOrWritten(): void
    {
        $dir = $this->tempDir();
        $store = new FileScopeStore($dir, $this->catalogue);

        try {
            $store->check($this->owner, $this->subject, 'ReadEnterprise');
            $this->fail('Expected ScopeStoreException');
        } catch (ScopeStoreException) {
            $this->addToAssertionCount(1);
        }
        try {
            $store->put($this->owner, $this->subject, []);
            $this->fail('Expected ScopeStoreException');
        } catch (ScopeStoreException) {
            $this->addToAssertionCount(1);
        }
    }

    public function testExposesTheThreeVerdictStrings(): void
    {
        $this->assertSame('allowed', ScopeVerdict::ALLOWED);
        $this->assertSame('no-grant', ScopeVerdict::NO_GRANT);
        $this->assertSame('unknown-scope', ScopeVerdict::UNKNOWN_SCOPE);
    }
}
