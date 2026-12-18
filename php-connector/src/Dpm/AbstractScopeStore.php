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
 * Shared validation and verdict logic for reference scope stores.
 *
 * Kept internal to the Dpm namespace: consumers should depend on ScopeStore.
 */
abstract class AbstractScopeStore
{
    protected ScopeCatalogue $catalogue;

    public function __construct(?ScopeCatalogue $catalogue = null)
    {
        $this->catalogue = $catalogue ?? ScopeCatalogue::bundled();
    }

    /**
     * Validates and canonicalises an assignment before it is stored.
     *
     * @param Scope[] $scopes
     * @throws \InvalidArgumentException When a scope is unknown or input is malformed.
     */
    protected function prepareAssignment(
        string $owner,
        string $subject,
        array $scopes,
        ?string $localId,
        ?string $decidedBy,
        ?string $decidedAt
    ): ScopeAssignment {
        $canonical = [];
        foreach ($scopes as $scope) {
            if (!$scope instanceof Scope) {
                throw new \InvalidArgumentException(
                    'ScopeStore scopes must be Scope instances: ' . json_encode($scope)
                );
            }
            $known = $this->catalogue->byNotation($scope->notation);
            if ($known === null) {
                $knownNotations = array_map(
                    fn(Scope $candidate): string => $candidate->notation,
                    $this->catalogue->all()
                );
                throw new \InvalidArgumentException(
                    'Cannot store unknown DFC scope "' . $scope->notation
                    . '". Known scopes: ' . implode(', ', $knownNotations)
                );
            }
            $canonical[] = $known;
        }
        return new ScopeAssignment($owner, $subject, $canonical, $localId, $decidedBy, $decidedAt);
    }

    /**
     * Computes the gate verdict from a loaded assignment.
     */
    protected function verdictFor(?ScopeAssignment $assignment, Scope|string $scope): string
    {
        $notation = is_string($scope) ? $scope : $scope->notation;
        if (!$this->catalogue->contains($notation)) {
            return ScopeVerdict::UNKNOWN_SCOPE;
        }
        if ($assignment === null) {
            return ScopeVerdict::NO_GRANT;
        }
        return $assignment->has($notation) ? ScopeVerdict::ALLOWED : ScopeVerdict::NO_GRANT;
    }

    protected function assertOwner(string $owner): void
    {
        if ($owner === '') {
            throw new \InvalidArgumentException('ScopeStore owner must be a non-empty string');
        }
    }

    protected function assertKey(string $owner, string $subject): void
    {
        $this->assertOwner($owner);
        if ($subject === '') {
            throw new \InvalidArgumentException('ScopeStore subject must be a non-empty string');
        }
    }
}
