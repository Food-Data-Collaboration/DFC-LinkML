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
 * PDO/SQLite reference scope store.
 *
 * The durable server-side reference: one row per (owner, subject), with the
 * scope notations as a JSON array and the audit fields beside them. The table
 * is created on construction if absent. Backend failures raise
 * ScopeStoreException — never a verdict.
 */
final class PdoScopeStore extends AbstractScopeStore implements ScopeStore
{
    private \PDO $pdo;

    /**
     * @param \PDO $pdo An open PDO connection (SQLite in the reference setup).
     * @param ScopeCatalogue|null $catalogue
     */
    public function __construct(\PDO $pdo, ?ScopeCatalogue $catalogue = null)
    {
        parent::__construct($catalogue);
        $this->pdo = $pdo;
        try {
            $this->pdo->setAttribute(\PDO::ATTR_ERRMODE, \PDO::ERRMODE_EXCEPTION);
            $this->pdo->exec(
                'CREATE TABLE IF NOT EXISTS dfc_scope_assignments (
                    owner TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    local_id TEXT NULL,
                    decided_by TEXT NULL,
                    decided_at TEXT NULL,
                    scopes TEXT NOT NULL,
                    PRIMARY KEY (owner, subject)
                )'
            );
        } catch (\Throwable $e) {
            throw new ScopeStoreException(
                'Cannot initialise scope store: ' . $e->getMessage(), 0, $e
            );
        }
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
        $encoded = json_encode(
            array_map(fn(Scope $scope): string => $scope->notation, $assignment->scopes),
            JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE
        );
        if ($encoded === false) {
            throw new ScopeStoreException('Cannot encode scopes for scope store');
        }
        try {
            $stmt = $this->pdo->prepare(
                'INSERT INTO dfc_scope_assignments
                    (owner, subject, local_id, decided_by, decided_at, scopes)
                 VALUES (:owner, :subject, :local_id, :decided_by, :decided_at, :scopes)
                 ON CONFLICT(owner, subject) DO UPDATE SET
                    local_id = excluded.local_id,
                    decided_by = excluded.decided_by,
                    decided_at = excluded.decided_at,
                    scopes = excluded.scopes'
            );
            $stmt->execute([
                ':owner' => $assignment->owner,
                ':subject' => $assignment->subject,
                ':local_id' => $assignment->localId,
                ':decided_by' => $assignment->decidedBy,
                ':decided_at' => $assignment->decidedAt,
                ':scopes' => $encoded,
            ]);
        } catch (\Throwable $e) {
            throw new ScopeStoreException(
                'Cannot write scope store: ' . $e->getMessage(), 0, $e
            );
        }
    }

    public function get(string $owner, string $subject): ?ScopeAssignment
    {
        $this->assertKey($owner, $subject);
        try {
            $stmt = $this->pdo->prepare(
                'SELECT owner, subject, local_id, decided_by, decided_at, scopes
                 FROM dfc_scope_assignments
                 WHERE owner = :owner AND subject = :subject'
            );
            $stmt->execute([':owner' => $owner, ':subject' => $subject]);
            $row = $stmt->fetch(\PDO::FETCH_ASSOC);
        } catch (\Throwable $e) {
            throw new ScopeStoreException(
                'Cannot read scope store: ' . $e->getMessage(), 0, $e
            );
        }
        if ($row === false) {
            return null;
        }
        return $this->rowToAssignment($row);
    }

    /** @return ScopeAssignment[] */
    public function list(string $owner): array
    {
        $this->assertOwner($owner);
        try {
            $stmt = $this->pdo->prepare(
                'SELECT owner, subject, local_id, decided_by, decided_at, scopes
                 FROM dfc_scope_assignments
                 WHERE owner = :owner'
            );
            $stmt->execute([':owner' => $owner]);
            $rows = $stmt->fetchAll(\PDO::FETCH_ASSOC);
        } catch (\Throwable $e) {
            throw new ScopeStoreException(
                'Cannot read scope store: ' . $e->getMessage(), 0, $e
            );
        }
        $out = [];
        foreach ($rows as $row) {
            $out[] = $this->rowToAssignment($row);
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
        try {
            $stmt = $this->pdo->prepare(
                'DELETE FROM dfc_scope_assignments WHERE owner = :owner AND subject = :subject'
            );
            $stmt->execute([':owner' => $owner, ':subject' => $subject]);
            return $stmt->rowCount() > 0;
        } catch (\Throwable $e) {
            throw new ScopeStoreException(
                'Cannot write scope store: ' . $e->getMessage(), 0, $e
            );
        }
    }

    public function check(string $owner, string $subject, Scope|string $scope): string
    {
        $this->assertKey($owner, $subject);
        return $this->verdictFor($this->get($owner, $subject), $scope);
    }

    /**
     * @param array<string, mixed> $row
     */
    private function rowToAssignment(array $row): ScopeAssignment
    {
        $owner = $row['owner'] ?? null;
        $subject = $row['subject'] ?? null;
        if (!is_string($owner) || $owner === '' || !is_string($subject) || $subject === '') {
            throw new ScopeStoreException('Malformed scope store row: missing owner or subject');
        }
        $encoded = $row['scopes'] ?? null;
        $notations = is_string($encoded) ? json_decode($encoded, true) : null;
        if (!is_array($notations) || !array_is_list($notations)) {
            throw new ScopeStoreException(
                'Malformed scope store row for ' . $subject . ': scopes must be a JSON array'
            );
        }
        $scopes = [];
        foreach ($notations as $notation) {
            if (!is_string($notation) || $notation === '') {
                throw new ScopeStoreException(
                    'Malformed scope store row for ' . $subject
                    . ': scope notation must be a non-empty string'
                );
            }
            $known = $this->catalogue->byNotation($notation);
            if ($known === null) {
                throw new ScopeStoreException(
                    'Scope store contains unknown DFC scope "' . $notation . '"'
                );
            }
            $scopes[] = $known;
        }
        $localId = $row['local_id'] ?? null;
        $decidedBy = $row['decided_by'] ?? null;
        $decidedAt = $row['decided_at'] ?? null;
        foreach ([$localId, $decidedBy, $decidedAt] as $optional) {
            if ($optional !== null && (!is_string($optional) || $optional === '')) {
                throw new ScopeStoreException(
                    'Malformed scope store row for ' . $subject . ': optional field must be a string'
                );
            }
        }
        try {
            return new ScopeAssignment(
                $owner,
                $subject,
                $scopes,
                is_string($localId) ? $localId : null,
                is_string($decidedBy) ? $decidedBy : null,
                is_string($decidedAt) ? $decidedAt : null
            );
        } catch (\InvalidArgumentException $e) {
            throw new ScopeStoreException(
                'Malformed scope store row for ' . $subject . ': ' . $e->getMessage(), 0, $e
            );
        }
    }
}
