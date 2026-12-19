<?php

/*
 * MIT License
 *
 * Copyright (c) 2024 Data Food Consortium
 *
 * Permission is hereby granted, free of charge, to any person obtaining a copy
 * of this software and associated documentation files (the "Software"), to deal
 * in the Software without restriction, including without limitation the rights
 * to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
 * copies of the Software, and to permit persons to whom the Software is
 * furnished to do so, subject to the following conditions:
 *
 * The above copyright notice and this permission notice shall be included in all
 * copies or substantial portions of the Software.
 *
 * THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
 * IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
 * FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
 * AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
 * LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
 * OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
 * SOFTWARE.
*/
namespace DataFoodConsortium\Connector\Dpm;

/**
 * Binds the explicit scope → API path mapping to a scope catalogue.
 *
 * The DFC taxonomy gives the *set* of scopes; it does not say which endpoint
 * each scope guards. That mapping is a convention, so it is written out here
 * rather than derived from the scope names or from reachable_from. The table
 * is bound to the catalogue at construction: a shipped scope with no route, or
 * a route naming no shipped scope, fails loudly.
 *
 * Keyed on skos:notation throughout. If ADR-0014's dotted names land, only
 * this table changes.
 */
final class ScopeRouter
{
    /** The explicit scope → resource segment mapping. */
    public const ROUTES = [
        ['notation' => 'ReadEnterprise', 'segment' => 'enterprises', 'verb' => 'GET'],
        ['notation' => 'WriteEnterprise', 'segment' => 'enterprises', 'verb' => 'PUT'],
        ['notation' => 'ReadProducts', 'segment' => 'products', 'verb' => 'GET'],
        ['notation' => 'WriteProducts', 'segment' => 'products', 'verb' => 'PUT'],
        ['notation' => 'ReadOrders', 'segment' => 'orders', 'verb' => 'GET'],
        ['notation' => 'WriteOrders', 'segment' => 'orders', 'verb' => 'PUT'],
    ];

    private ScopeCatalogue $catalogue;

    /** @var array<string, array{notation: string, segment: string, verb: string}> */
    private array $byNotation = [];

    /** @var array<string, array{notation: string, segment: string, verb: string}> */
    private array $bySegmentVerb = [];

    /**
     * @param ScopeCatalogue|null $catalogue Catalogue whose scopes must match
     *   ROUTES exactly; defaults to the bundled taxonomy.
     * @throws \InvalidArgumentException When a catalogue scope has no route, a
     *   route names a scope the catalogue does not ship, or a route is
     *   declared twice.
     */
    public function __construct(?ScopeCatalogue $catalogue = null)
    {
        $this->catalogue = $catalogue ?? ScopeCatalogue::bundled();
        foreach (self::ROUTES as $route) {
            if (isset($this->byNotation[$route['notation']])) {
                throw new \InvalidArgumentException(
                    'ScopeRouter declares two routes for scope "' . $route['notation'] . '"'
                );
            }
            $key = $route['segment'] . ' ' . $route['verb'];
            if (isset($this->bySegmentVerb[$key])) {
                throw new \InvalidArgumentException(
                    'ScopeRouter declares two scopes for ' . $route['verb'] . ' /' . $route['segment']
                );
            }
            $this->byNotation[$route['notation']] = $route;
            $this->bySegmentVerb[$key] = $route;
        }

        $missing = [];
        foreach ($this->catalogue->all() as $scope) {
            if (!isset($this->byNotation[$scope->notation])) {
                $missing[] = $scope->notation;
            }
        }
        $orphaned = [];
        foreach (array_keys($this->byNotation) as $notation) {
            if (!$this->catalogue->contains($notation)) {
                $orphaned[] = $notation;
            }
        }
        if ($missing !== [] || $orphaned !== []) {
            $parts = [];
            if ($missing !== []) {
                $parts[] = 'no route for shipped scopes: ' . implode(', ', $missing);
            }
            if ($orphaned !== []) {
                $parts[] = 'routes naming unknown scopes: ' . implode(', ', $orphaned);
            }
            throw new \InvalidArgumentException(
                'ScopeRouter route table does not match the scope catalogue (' . implode('; ', $parts) . ')'
            );
        }
    }

    /**
     * The resource segment the scope gates.
     *
     * @param Scope|string $scope A scope, or its skos:notation.
     */
    public function segment(Scope|string $scope): string
    {
        return $this->routeFor($scope)['segment'];
    }

    /**
     * The HTTP verb the scope gates (GET or PUT).
     *
     * @param Scope|string $scope A scope, or its skos:notation.
     */
    public function verb(Scope|string $scope): string
    {
        return $this->routeFor($scope)['verb'];
    }

    /**
     * The scope that gates a resource segment and verb.
     *
     * @throws \InvalidArgumentException When no scope routes that segment/verb pair.
     */
    public function scopeFor(string $segment, string $verb): Scope
    {
        $normalized = strtoupper($verb);
        if (!in_array($normalized, ['GET', 'PUT'], true)) {
            throw new \InvalidArgumentException(
                'Unsupported HTTP verb "' . $verb . '" for DFC scope routing'
            );
        }
        $route = $this->bySegmentVerb[$segment . ' ' . $normalized] ?? null;
        if ($route === null) {
            throw new \InvalidArgumentException(
                'No DFC scope routes ' . $normalized . ' /' . $segment
            );
        }
        return $this->catalogue->fetch($route['notation']);
    }

    /**
     * The DPM platforms collection path for an owner.
     *
     * @return string /enterprises/{owner}/platforms, owner percent-encoded as one path segment.
     */
    public function platformsPath(string $owner): string
    {
        if ($owner === '') {
            throw new \InvalidArgumentException('owner must be a non-empty string');
        }
        return '/enterprises/' . rawurlencode($owner) . '/platforms';
    }

    /**
     * The DPM platform resource path, as the reference client PUTs it.
     *
     * @return string /enterprises/{owner}/platforms/{localId}
     */
    public function platformPath(string $owner, string $localId): string
    {
        if ($localId === '') {
            throw new \InvalidArgumentException('localId must be a non-empty string');
        }
        return $this->platformsPath($owner) . '/' . rawurlencode($localId);
    }

    /**
     * @return array{notation: string, segment: string, verb: string}
     */
    private function routeFor(Scope|string $scope): array
    {
        $notation = is_string($scope) ? $scope : $scope->notation;
        if (!$this->catalogue->contains($notation)) {
            throw new \InvalidArgumentException('Unknown DFC scope "' . $notation . '"');
        }
        $route = $this->byNotation[$notation] ?? null;
        if ($route === null) {
            throw new \InvalidArgumentException('No DFC API route for scope "' . $notation . '"');
        }
        return $route;
    }
}
