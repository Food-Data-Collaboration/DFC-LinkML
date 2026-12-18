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
 * JSON-file reference scope store.
 *
 * Assignments live in a store envelope (not the bare wire platform node) so
 * owner and the audit fields survive alongside the scopes. Every operation
 * reads the file, so concurrent writers are last-write-wins; writes go through
 * a temporary file and rename. A missing file is an empty store; an
 * unreadable, corrupt or unknown-scope file throws ScopeStoreException — never
 * "no grant".
 */
final class FileScopeStore extends AbstractScopeStore implements ScopeStore
{
    /** Envelope format version for store files. */
    public const FORMAT_VERSION = 1;

    private string $path;

    /**
     * @param string $path Path to the store file; need not exist yet.
     * @param ScopeCatalogue|null $catalogue
     */
    public function __construct(string $path, ?ScopeCatalogue $catalogue = null)
    {
        if ($path === '') {
            throw new \InvalidArgumentException('FileScopeStore path must be a non-empty string');
        }
        parent::__construct($catalogue);
        $this->path = $path;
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
        $entries = $this->loadMap();
        $entries[self::key($assignment->owner, $assignment->subject)] = $assignment;
        $this->writeAll(array_values($entries));
    }

    public function get(string $owner, string $subject): ?ScopeAssignment
    {
        $this->assertKey($owner, $subject);
        return $this->loadMap()[self::key($owner, $subject)] ?? null;
    }

    /** @return ScopeAssignment[] */
    public function list(string $owner): array
    {
        $this->assertOwner($owner);
        $out = [];
        foreach ($this->loadMap() as $assignment) {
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
        $entries = $this->loadMap();
        $key = self::key($owner, $subject);
        if (!isset($entries[$key])) {
            return false;
        }
        unset($entries[$key]);
        $this->writeAll(array_values($entries));
        return true;
    }

    public function check(string $owner, string $subject, Scope|string $scope): string
    {
        $this->assertKey($owner, $subject);
        return $this->verdictFor($this->loadMap()[self::key($owner, $subject)] ?? null, $scope);
    }

    private static function key(string $owner, string $subject): string
    {
        return $owner . "\0" . $subject;
    }

    private function malformed(string $detail): never
    {
        throw new ScopeStoreException('Malformed scope store at ' . $this->path . ': ' . $detail);
    }

    /** @return array<string, ScopeAssignment> */
    private function loadMap(): array
    {
        if (!file_exists($this->path)) {
            return [];
        }
        if (!is_file($this->path)) {
            throw new ScopeStoreException('Cannot read scope store at ' . $this->path);
        }
        $raw = @file_get_contents($this->path);
        if ($raw === false) {
            throw new ScopeStoreException('Cannot read scope store at ' . $this->path);
        }
        $decoded = json_decode($raw);
        if (json_last_error() !== JSON_ERROR_NONE) {
            throw new ScopeStoreException(
                'Scope store at ' . $this->path . ' is not valid JSON: ' . json_last_error_msg()
            );
        }
        if (!$decoded instanceof \stdClass) {
            $this->malformed('root must be a JSON object');
        }
        $version = $decoded->version ?? null;
        if ($version !== self::FORMAT_VERSION) {
            $this->malformed(
                'unsupported version ' . json_encode($version)
                . ' (expected ' . self::FORMAT_VERSION . ')'
            );
        }
        if (!property_exists($decoded, 'assignments') || !is_array($decoded->assignments)) {
            $this->malformed('"assignments" must be an array');
        }
        $doc = json_decode($raw, true);
        if (!is_array($doc) || !isset($doc['assignments']) || !is_array($doc['assignments'])) {
            $this->malformed('root must be a JSON object');
        }

        $entries = [];
        foreach ($doc['assignments'] as $index => $entry) {
            if (!is_array($entry) || $entry === [] || array_is_list($entry)
                || !($decoded->assignments[$index] instanceof \stdClass)) {
                $this->malformed('each assignment must be an object');
            }
            $owner = $entry['owner'] ?? null;
            $subject = $entry['subject'] ?? null;
            if (!is_string($owner) || $owner === '') {
                $this->malformed('assignment owner must be a non-empty string');
            }
            if (!is_string($subject) || $subject === '') {
                $this->malformed('assignment subject must be a non-empty string');
            }
            $localId = $this->optionalString($entry, 'localId');
            $decidedBy = $this->optionalString($entry, 'decidedBy');
            $decidedAt = $this->optionalString($entry, 'decidedAt');
            if (!isset($entry['scopes']) || !is_array($entry['scopes']) || !array_is_list($entry['scopes'])) {
                $this->malformed('assignment ' . $subject . ': "scopes" must be an array of notations');
            }
            $scopes = [];
            foreach ($entry['scopes'] as $notation) {
                if (!is_string($notation) || $notation === '') {
                    $this->malformed(
                        'assignment ' . $subject . ': scope notation must be a non-empty string'
                    );
                }
                $known = $this->catalogue->byNotation($notation);
                if ($known === null) {
                    throw new ScopeStoreException(
                        'Scope store at ' . $this->path
                        . ' contains unknown DFC scope "' . $notation . '"'
                    );
                }
                $scopes[] = $known;
            }
            try {
                $assignment = new ScopeAssignment(
                    $owner, $subject, $scopes, $localId, $decidedBy, $decidedAt
                );
            } catch (\InvalidArgumentException $e) {
                $this->malformed('assignment ' . $subject . ': ' . $e->getMessage());
            }
            $key = self::key($assignment->owner, $assignment->subject);
            if (isset($entries[$key])) {
                $this->malformed('duplicate assignment for owner/subject (' . $subject . ')');
            }
            $entries[$key] = $assignment;
        }
        return $entries;
    }

    /** @param array<string, mixed> $entry */
    private function optionalString(array $entry, string $field): ?string
    {
        if (!array_key_exists($field, $entry) || $entry[$field] === null) {
            return null;
        }
        $value = $entry[$field];
        if (!is_string($value) || $value === '') {
            $this->malformed($field . ' must be a non-empty string when present');
        }
        return $value;
    }

    /** @param ScopeAssignment[] $assignments */
    private function writeAll(array $assignments): void
    {
        usort(
            $assignments,
            fn(ScopeAssignment $a, ScopeAssignment $b): int =>
                strcmp($a->owner, $b->owner) ?: strcmp($a->subject, $b->subject)
        );
        $entries = [];
        foreach ($assignments as $assignment) {
            $entry = [
                'owner' => $assignment->owner,
                'subject' => $assignment->subject,
            ];
            if ($assignment->localId !== null) {
                $entry['localId'] = $assignment->localId;
            }
            $entry['scopes'] = array_map(
                fn(Scope $scope): string => $scope->notation,
                $assignment->scopes
            );
            if ($assignment->decidedBy !== null) {
                $entry['decidedBy'] = $assignment->decidedBy;
            }
            if ($assignment->decidedAt !== null) {
                $entry['decidedAt'] = $assignment->decidedAt;
            }
            $entries[] = $entry;
        }
        $json = json_encode(
            ['version' => self::FORMAT_VERSION, 'assignments' => $entries],
            JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE
        );
        if ($json === false) {
            throw new ScopeStoreException('Cannot encode scope store for ' . $this->path);
        }
        $json .= "\n";
        $directory = dirname($this->path);
        $tmp = $directory . '/.' . basename($this->path) . '.'
            . getmypid() . '.' . hrtime(true) . '.tmp';
        if (@file_put_contents($tmp, $json) === false) {
            @unlink($tmp);
            throw new ScopeStoreException('Cannot write scope store at ' . $this->path);
        }
        if (!@rename($tmp, $this->path)) {
            @unlink($tmp);
            throw new ScopeStoreException('Cannot write scope store at ' . $this->path);
        }
    }
}
