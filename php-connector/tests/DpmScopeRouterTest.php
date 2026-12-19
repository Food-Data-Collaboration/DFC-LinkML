<?php

declare(strict_types=1);

namespace DataFoodConsortium\Connector\Tests;

use DataFoodConsortium\Connector\Dpm\Scope;
use DataFoodConsortium\Connector\Dpm\ScopeCatalogue;
use DataFoodConsortium\Connector\Dpm\ScopeRouter;
use PHPUnit\Framework\TestCase;

/**
 * Scope-derived API routing.
 *
 * The taxonomy supplies the scope set; this table supplies which endpoint each
 * scope guards. The two are bound at startup: a shipped scope with no route or
 * a route naming an unknown scope must fail loudly, never silently.
 */
final class DpmScopeRouterTest extends TestCase
{
    private ScopeCatalogue $catalogue;
    private ScopeRouter $router;

    protected function setUp(): void
    {
        $this->catalogue = ScopeCatalogue::bundled();
        $this->router = new ScopeRouter($this->catalogue);
    }

    public function testPinsTheExplicitRouteTableKeyedOnSkosNotation(): void
    {
        $this->assertSame([
            ['notation' => 'ReadEnterprise', 'segment' => 'enterprises', 'verb' => 'GET'],
            ['notation' => 'WriteEnterprise', 'segment' => 'enterprises', 'verb' => 'PUT'],
            ['notation' => 'ReadProducts', 'segment' => 'products', 'verb' => 'GET'],
            ['notation' => 'WriteProducts', 'segment' => 'products', 'verb' => 'PUT'],
            ['notation' => 'ReadOrders', 'segment' => 'orders', 'verb' => 'GET'],
            ['notation' => 'WriteOrders', 'segment' => 'orders', 'verb' => 'PUT'],
        ], ScopeRouter::ROUTES);
    }

    public function testMapsEveryShippedScopeToItsSegmentAndVerb(): void
    {
        $segments = [];
        $verbs = [];
        foreach ($this->catalogue->all() as $scope) {
            $segments[$scope->notation] = $this->router->segment($scope);
            $verbs[$scope->notation] = $this->router->verb($scope);
        }
        $this->assertEquals([
            'ReadEnterprise' => 'enterprises',
            'WriteEnterprise' => 'enterprises',
            'ReadProducts' => 'products',
            'WriteProducts' => 'products',
            'ReadOrders' => 'orders',
            'WriteOrders' => 'orders',
        ], $segments);
        $this->assertEquals([
            'ReadEnterprise' => 'GET',
            'WriteEnterprise' => 'PUT',
            'ReadProducts' => 'GET',
            'WriteProducts' => 'PUT',
            'ReadOrders' => 'GET',
            'WriteOrders' => 'PUT',
        ], $verbs);
        // Scope instances and bare notations answer the same.
        $this->assertSame('orders', $this->router->segment($this->catalogue->fetch('ReadOrders')));
        $this->assertSame('PUT', $this->router->verb('WriteProducts'));
    }

    public function testMapsASegmentAndVerbBackToItsScope(): void
    {
        foreach (ScopeRouter::ROUTES as $route) {
            $this->assertSame(
                $route['notation'],
                $this->router->scopeFor($route['segment'], $route['verb'])->notation
            );
        }
        // HTTP verbs are case-insensitive.
        $this->assertSame(
            'ReadEnterprise',
            $this->router->scopeFor('enterprises', 'get')->notation
        );
        $this->assertSame(
            'WriteEnterprise',
            $this->router->scopeFor('enterprises', 'put')->notation
        );
    }

    public function testFailsLoudlyForUnknownScopesSegmentsAndVerbs(): void
    {
        foreach ([
            '/Unknown DFC scope/' => fn() => $this->router->segment('ReadEverything'),
            '/Unknown DFC scope/' => fn() => $this->router->verb(
                new Scope('ReadEverything', 'x')
            ),
            '/No DFC scope routes GET \\/unknown/' => fn() => $this->router->scopeFor(
                'unknown',
                'GET'
            ),
            '/Unsupported HTTP verb/' => fn() => $this->router->scopeFor(
                'enterprises',
                'POST'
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

    public function testFailsStartupValidationWhenTheCatalogueAndTableDisagree(): void
    {
        $extra = new ScopeCatalogue([
            ...$this->catalogue->all(),
            new Scope('ReadEverything', 'http://example.org/scopes#ReadEverything'),
        ]);
        try {
            new ScopeRouter($extra);
            $this->fail('Expected rejection for extra catalogue scope');
        } catch (\InvalidArgumentException $e) {
            $this->assertMatchesRegularExpression(
                '/route table does not match the scope catalogue.*no route for shipped scopes: ReadEverything/',
                $e->getMessage()
            );
        }

        $subset = new ScopeCatalogue(array_slice($this->catalogue->all(), 1));
        try {
            new ScopeRouter($subset);
            $this->fail('Expected rejection for orphaned route');
        } catch (\InvalidArgumentException $e) {
            $this->assertMatchesRegularExpression(
                '/route table does not match the scope catalogue.*routes naming unknown scopes: ReadEnterprise/',
                $e->getMessage()
            );
        }
    }

    public function testBuildsDpmPathsWithPercentEncodedSegments(): void
    {
        $this->assertSame('/enterprises/ent_1/platforms', $this->router->platformsPath('ent_1'));
        $this->assertSame(
            '/enterprises/ent_1/platforms/plat-1',
            $this->router->platformPath('ent_1', 'plat-1')
        );

        // Unreserved characters survive (A-Z a-z 0-9 - . _ ~); everything else,
        // including the separators, is percent-encoded as UTF-8 bytes.
        $this->assertSame(
            '/enterprises/a%20b%2Fc%3Fd%23e%25f/platforms',
            $this->router->platformsPath('a b/c?d#e%f')
        );
        $this->assertSame(
            '/enterprises/org%2F1/platforms/id%20with%20space',
            $this->router->platformPath('org/1', 'id with space')
        );
        $this->assertSame(
            '/enterprises/entr%C3%A9e/platforms/plat~1',
            $this->router->platformPath('entrée', 'plat~1')
        );
        $this->assertSame(
            "/enterprises/a%21b%27c%28d%29e%2Af/platforms",
            $this->router->platformsPath("a!b'c(d)e*f")
        );
        $this->assertSame(
            '/enterprises/e1/platforms/a%E2%80%A6%C3%A9',
            $this->router->platformPath('e1', 'a…é')
        );
    }

    public function testRejectsEmptyOwnerAndLocalId(): void
    {
        try {
            $this->router->platformsPath('');
            $this->fail('Expected empty owner rejection');
        } catch (\InvalidArgumentException $e) {
            $this->assertMatchesRegularExpression('/owner/', $e->getMessage());
        }
        try {
            $this->router->platformPath('e1', '');
            $this->fail('Expected empty localId rejection');
        } catch (\InvalidArgumentException $e) {
            $this->assertMatchesRegularExpression('/localId/', $e->getMessage());
        }
    }
}
