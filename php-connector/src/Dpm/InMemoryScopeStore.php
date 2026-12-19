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
 * In-memory reference scope store.
 *
 * Process-local and non-durable: useful for tests, single-process demos and
 * embedding. Keyed on (owner, subject).
 */
final class InMemoryScopeStore extends AbstractScopeStore implements ScopeStore
{
    /** @var array<string, ScopeAssignment> */
    private array $entries = [];

    public function __construct(?ScopeCatalogue $catalogue = null)
    {
        parent::__construct($catalogue);
    }

    public function put(
        string $owner,
        string $subject,
        array $scopes,
        ?string $localId = null,
        ?string $decidedBy = null,
        ?string $decidedAt = null
    ): void {
        $assignment = $this->prepareAssignment(
            $owner, $subject, $scopes, $localId, $decidedBy, $decidedAt
        );
        $this->entries[self::key($assignment->owner, $assignment->subject)] = $assignment;
    }

    public function get(string $owner, string $subject): ?ScopeAssignment
    {
        $this->assertKey($owner, $subject);
        return $this->entries[self::key($owner, $subject)] ?? null;
    }

    /** @return ScopeAssignment[] */
    public function list(string $owner): array
    {
        $this->assertOwner($owner);
        $out = [];
        foreach ($this->entries as $assignment) {
            if ($assignment->owner === $owner) {
                $out[] = $assignment;
            }
        }
        usort(
            $out,
            fn(ScopeAssignment $a, ScopeAssignment $b): int => strcmp($a->subject, $b->subject)
        );
        return $out;
    }

    public function remove(string $owner, string $subject): bool
    {
        $this->assertKey($owner, $subject);
        $key = self::key($owner, $subject);
        if (!isset($this->entries[$key])) {
            return false;
        }
        unset($this->entries[$key]);
        return true;
    }

    public function check(string $owner, string $subject, Scope|string $scope): string
    {
        $this->assertKey($owner, $subject);
        return $this->verdictFor($this->entries[self::key($owner, $subject)] ?? null, $scope);
    }

    private static function key(string $owner, string $subject): string
    {
        return $owner . "\0" . $subject;
    }
}
