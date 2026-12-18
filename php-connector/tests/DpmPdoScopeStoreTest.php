<?php

declare(strict_types=1);

namespace DataFoodConsortium\Connector\Tests;

use DataFoodConsortium\Connector\Dpm\PdoScopeStore;
use DataFoodConsortium\Connector\Dpm\Scope;
use DataFoodConsortium\Connector\Dpm\ScopeAssignment;
use DataFoodConsortium\Connector\Dpm\ScopeCatalogue;
use DataFoodConsortium\Connector\Dpm\ScopeStoreException;
use DataFoodConsortium\Connector\Dpm\ScopeVerdict;
use PHPUnit\Framework\TestCase;

/**
 * PDO/SQLite reference scope store.
 *
 * Skipped when pdo_sqlite is unavailable; CI installs it for the PHP job.
 */
final class DpmPdoScopeStoreTest extends TestCase
{
    private ScopeCatalogue $catalogue;
    private string $owner = 'https://data.example.com/enterprise/e1';
    private string $otherOwner = 'https://data.example.com/enterprise/e2';
    private string $subject = 'https://data.example.com/platform/p1';
    private string $otherSubject = 'https://data.example.com/platform/p2';

    protected function setUp(): void
    {
        if (!extension_loaded('pdo_sqlite')) {
            $this->markTestSkipped('pdo_sqlite extension is not available');
        }
        $this->catalogue = ScopeCatalogue::bundled();
    }

    private function newStore(): PdoScopeStore
    {
        $pdo = new \PDO('sqlite::memory:');
        return new PdoScopeStore($pdo, $this->catalogue);
    }

    public function testStoresReadsChecksAndRemovesAssignments(): void
    {
        $store = $this->newStore();
        $this->assertSame(
            ScopeVerdict::NO_GRANT,
            $store->check($this->owner, $this->subject, 'ReadEnterprise')
        );
        $this->assertSame(
            ScopeVerdict::UNKNOWN_SCOPE,
            $store->check($this->owner, $this->subject, 'ReadEverything')
        );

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
        $this->assertSame('plat-1', $stored->localId);
        $this->assertSame('https://id.example.com/users/alice', $stored->decidedBy);
        $this->assertSame('2026-08-29T10:30:00Z', $stored->decidedAt);
        $this->assertSame(
            ['ReadEnterprise', 'WriteOrders'],
            array_map(fn(Scope $s): string => $s->notation, $stored->scopes)
        );
        $this->assertSame(
            $this->catalogue->fetch('WriteOrders')->iri,
            $stored->scopes[1]->iri
        );
        $this->assertSame(
            ScopeVerdict::ALLOWED,
            $store->check($this->owner, $this->subject, 'ReadEnterprise')
        );
        $this->assertSame(
            ScopeVerdict::NO_GRANT,
            $store->check($this->owner, $this->subject, 'ReadOrders')
        );

        // Replaces on the same (owner, subject) key.
        $store->put($this->owner, $this->subject, []);
        $this->assertSame([], $store->get($this->owner, $this->subject)->scopes);
        $this->assertSame(
            ScopeVerdict::NO_GRANT,
            $store->check($this->owner, $this->subject, 'ReadEnterprise')
        );

        $store->put($this->owner, $this->subject, [$this->catalogue->fetch('ReadOrders')]);
        $this->assertTrue($store->remove($this->owner, $this->subject));
        $this->assertFalse($store->remove($this->owner, $this->subject));
        $this->assertNull($store->get($this->owner, $this->subject));
    }

    public function testListsOwnersSeparatelyOrderedBySubject(): void
    {
        $store = $this->newStore();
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

    public function testRejectsUnknownScopesAndMalformedArguments(): void
    {
        $store = $this->newStore();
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
        ] as $pattern => $call) {
            try {
                $call();
                $this->fail('Expected rejection matching ' . $pattern);
            } catch (\InvalidArgumentException $e) {
                $this->assertMatchesRegularExpression($pattern, $e->getMessage());
            }
        }
    }

    public function testBackendFailureRaisesScopeStoreExceptionNotAVerdict(): void
    {
        $pdo = new \PDO('sqlite::memory:');
        $store = new PdoScopeStore($pdo, $this->catalogue);
        // Collapse the table out from under the store to simulate an outage.
        $pdo->exec('DROP TABLE dfc_scope_assignments');

        foreach ([
            fn() => $store->check($this->owner, $this->subject, 'ReadEnterprise'),
            fn() => $store->get($this->owner, $this->subject),
            fn() => $store->list($this->owner),
            fn() => $store->put($this->owner, $this->subject, []),
            fn() => $store->remove($this->owner, $this->subject),
        ] as $call) {
            try {
                $call();
                $this->fail('Expected ScopeStoreException');
            } catch (ScopeStoreException) {
                $this->addToAssertionCount(1);
            }
        }
    }
}
