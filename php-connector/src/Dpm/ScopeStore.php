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
 * The scope-assignment storage contract.
 *
 * Keyed on (owner, subject), not organisation/platform: owner is the DFC Agent
 * whose data is shared and subject is the holder of the scopes. The gate is
 * check(); in a server subject is derived from the verified token and owner
 * from the resource being accessed.
 */
interface ScopeStore
{
    /**
     * Replace the assignment for (owner, subject).
     *
     * Every scope must be recognised by the catalogue — storing an unknown
     * scope is rejected loudly rather than persisted. An empty scope list is a
     * valid explicit revocation.
     *
     * @param Scope[] $scopes
     * @param string|null $localId DPM server-internal id for the subject.
     * @param string|null $decidedBy Verified OIDC principal; audit only.
     * @param string|null $decidedAt ISO-8601 UTC timestamp; audit only.
     * @throws \InvalidArgumentException When a scope is unknown or input is malformed.
     * @throws ScopeStoreException On backend failure.
     */
    public function put(
        string $owner,
        string $subject,
        array $scopes,
        ?string $localId = null,
        ?string $decidedBy = null,
        ?string $decidedAt = null
    ): void;

    /**
     * The stored assignment, or null when none is stored.
     *
     * @throws ScopeStoreException On backend failure.
     */
    public function get(string $owner, string $subject): ?ScopeAssignment;

    /**
     * Every assignment for an owner, ordered by subject.
     *
     * @return ScopeAssignment[]
     * @throws ScopeStoreException On backend failure.
     */
    public function list(string $owner): array;

    /**
     * Remove an assignment; returns whether one existed.
     *
     * @throws ScopeStoreException On backend failure.
     */
    public function remove(string $owner, string $subject): bool;

    /**
     * The gate: is $scope granted to (owner, subject)?
     *
     * @param Scope|string $scope A scope, or its skos:notation.
     * @return string One of ScopeVerdict::ALLOWED, NO_GRANT or UNKNOWN_SCOPE.
     * @throws ScopeStoreException On backend failure — never a verdict.
     */
    public function check(string $owner, string $subject, Scope|string $scope): string;
}
