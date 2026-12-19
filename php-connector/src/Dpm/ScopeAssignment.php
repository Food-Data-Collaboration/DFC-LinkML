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
 * The scopes assigned to one platform or organisation, sharing the data of a
 * third party.
 *
 * This is the assignment *relation* — "this subject may do these six things
 * with the owner's data" — not an authorisation decision. Scope is a coarse
 * API gate: an assignment is necessary but never sufficient (see ADR-0009 and
 * ADR-0014), and the grant layer that decides individual operations is
 * separate from this data.
 *
 * Three roles can be involved: owner is the DFC Agent whose data is shared,
 * subject is the holder of the scopes, and decidedBy is the verified OIDC
 * principal that made the change (audit only; it never grants anything).
 *
 * The assignment table is deployment state, differing per installation and per
 * consent decision, which is why this is a hand-written model rather than a
 * class generated from the LinkML schema.
 */
final class ScopeAssignment
{
    private const UTC_TIMESTAMP =
        '/\A(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?Z\z/';

    /** DFC Agent whose data is shared. */
    public readonly string $owner;

    /** @id of the platform or organisation holding the scopes. */
    public readonly string $subject;

    /** @var Scope[] the assigned scopes, in the order given. */
    public readonly array $scopes;

    /** DPM server-internal id for the subject. Not identity. */
    public readonly ?string $localId;

    /** Verified OIDC principal that made the change. Audit only. */
    public readonly ?string $decidedBy;

    /** ISO-8601 UTC timestamp of the decision. Audit only. */
    public readonly ?string $decidedAt;

    /**
     * @param string $owner DFC Agent whose data is shared.
     * @param string $subject @id of the platform or organisation holding the scopes.
     * @param Scope[] $scopes The scopes assigned to it.
     * @param string|null $localId DPM server-internal id for the subject.
     * @param string|null $decidedBy Verified OIDC principal that made the change.
     * @param string|null $decidedAt ISO-8601 UTC timestamp of the decision.
     */
    public function __construct(
        string $owner,
        string $subject,
        array $scopes,
        ?string $localId = null,
        ?string $decidedBy = null,
        ?string $decidedAt = null
    ) {
        if ($owner === '') {
            throw new \InvalidArgumentException('ScopeAssignment owner must be a non-empty string');
        }
        if ($subject === '') {
            throw new \InvalidArgumentException('ScopeAssignment subject must be a non-empty string');
        }
        foreach ($scopes as $scope) {
            if (!$scope instanceof Scope) {
                throw new \InvalidArgumentException(
                    'ScopeAssignment scopes must be Scope instances: ' . json_encode($scope)
                );
            }
        }

        $this->owner = $owner;
        $this->subject = $subject;
        $this->scopes = array_values($scopes);
        $this->localId = self::optionalString($localId, 'localId');
        $this->decidedBy = self::optionalString($decidedBy, 'decidedBy');
        $this->decidedAt = $decidedAt === null
            ? null
            : self::validateUtcTimestamp($decidedAt, 'decidedAt');
    }

    /**
     * Whether this assignment includes a scope.
     *
     * @param Scope|string $scope A scope, or its skos:notation.
     */
    public function has(Scope|string $scope): bool
    {
        $notation = is_string($scope) ? $scope : $scope->notation;
        foreach ($this->scopes as $assigned) {
            if ($assigned->notation === $notation) {
                return true;
            }
        }
        return false;
    }

    /**
     * The scopes this assignment carries that the catalogue does not recognise.
     *
     * Assignment import never drops what it does not understand — silently
     * discarding a scope would be an authorisation decision made invisibly. This
     * reports the same data so a caller can reject it, warn, or forward it to a
     * newer DPM.
     *
     * @return Scope[]
     */
    public function unknown(ScopeCatalogue $catalogue): array
    {
        return array_values(array_filter(
            $this->scopes,
            fn(Scope $scope): bool => !$catalogue->contains($scope->notation)
        ));
    }

    /**
     * This assignment as one platform node of the DPM wire document.
     *
     * owner, decidedBy and decidedAt are deliberately absent: the owner is the
     * document URL context and the audit fields are store metadata.
     *
     * @return array<string, mixed>
     */
    public function toArray(): array
    {
        $node = [
            '@id' => $this->subject,
            '@type' => DfcTerms::PLATFORM_TYPE,
        ];
        if ($this->localId !== null) {
            $node[DfcTerms::LOCAL_ID] = $this->localId;
        }
        $node[DfcTerms::HAS_ASSIGNED_SCOPES] = [
            '@type' => DfcTerms::RDF_LIST,
            '@list' => array_map(
                fn(Scope $scope): array => $scope->toArray(),
                $this->scopes
            ),
        ];
        return $node;
    }

    /**
     * Reads a platform scope assignment from a DPM platform node.
     *
     * Tolerant of the scopes relation shapes that occur in practice: the
     * dfc-t:hasAssignedScopes object with @list, a bare array under that
     * predicate, or a node-level @list. The platform's @id is required and
     * becomes $subject; $owner cannot be read from the node and must be
     * supplied by the caller.
     *
     * Nothing is dropped on the way in. An element the catalogue does not
     * recognise is kept as-is and reported by unknown().
     *
     * @param mixed $node The platform node to read.
     * @param string $owner DFC Agent whose data is shared (context, not on the wire).
     * @param ScopeCatalogue|null $catalogue Used to resolve an element that
     *   carries only a dfc-t:scope literal and no @id.
     * @throws \InvalidArgumentException When the owner or platform @id is
     *   missing, or an element is malformed.
     */
    public static function fromArray(
        mixed $node,
        string $owner,
        ?ScopeCatalogue $catalogue = null
    ): self {
        if ($owner === '') {
            throw new \InvalidArgumentException(
                'ScopeAssignment::fromArray owner must be a non-empty string'
            );
        }
        if (!is_array($node) || array_is_list($node)) {
            throw new \InvalidArgumentException(
                'Not a DPM platform node: ' . json_encode($node)
            );
        }
        if (array_key_exists('@type', $node)) {
            $types = is_array($node['@type']) ? $node['@type'] : [$node['@type']];
            if (!in_array(DfcTerms::PLATFORM_TYPE, $types, true)) {
                throw new \InvalidArgumentException(
                    'DPM platform node @type must include ' . DfcTerms::PLATFORM_TYPE
                    . ': ' . json_encode($node['@type'])
                );
            }
        }

        $subject = $node['@id'] ?? null;
        if (!is_string($subject) || $subject === '') {
            throw new \InvalidArgumentException(
                'ScopeAssignment::fromArray needs the platform @id: the document carries none'
            );
        }
        $localId = $node[DfcTerms::LOCAL_ID] ?? null;
        if ($localId !== null && (!is_string($localId) || $localId === '')) {
            throw new \InvalidArgumentException(
                'ScopeAssignment localId must be a non-empty string when supplied'
            );
        }

        $scopes = array_map(
            fn(mixed $element): Scope => self::fromElement($element, $catalogue),
            self::unwrapList($node)
        );
        return new self($owner, $subject, $scopes, $localId);
    }

    public function __toString(): string
    {
        return 'ScopeAssignment(' . $this->subject . '[' . count($this->scopes) . ' scopes])';
    }

    /**
     * Peels a platform node down to its scope elements.
     *
     * @param array<string, mixed> $node
     * @return array<int, mixed>
     */
    private static function unwrapList(array $node): array
    {
        $relation = $node[DfcTerms::HAS_ASSIGNED_SCOPES] ?? null;
        if ($relation === null) {
            if (isset($node['@list']) && is_array($node['@list'])) {
                return array_values($node['@list']);
            }
            throw new \InvalidArgumentException(
                'DPM platform node carries no ' . DfcTerms::HAS_ASSIGNED_SCOPES
                . ' and no @list: ' . json_encode($node)
            );
        }
        if (is_array($relation) && array_is_list($relation)) {
            return $relation;
        }
        if (!is_array($relation) || !isset($relation['@list']) || !is_array($relation['@list'])) {
            throw new \InvalidArgumentException(
                DfcTerms::HAS_ASSIGNED_SCOPES . ' carries no @list'
            );
        }
        return array_values($relation['@list']);
    }

    private static function fromElement(mixed $element, ?ScopeCatalogue $catalogue): Scope
    {
        $scope = Scope::fromArray($element);
        $known = $catalogue?->byNotation($scope->notation);
        if ($known !== null && $scope->iri === $scope->notation) {
            return new Scope($scope->notation, $known->iri);
        }
        return $scope;
    }

    private static function optionalString(?string $value, string $field): ?string
    {
        if ($value === null) {
            return null;
        }
        if ($value === '') {
            throw new \InvalidArgumentException(
                'ScopeAssignment ' . $field . ' must be a non-empty string when supplied'
            );
        }
        return $value;
    }

    private static function validateUtcTimestamp(string $value, string $field): string
    {
        if (!preg_match(self::UTC_TIMESTAMP, $value, $match)) {
            throw new \InvalidArgumentException(
                'ScopeAssignment ' . $field
                . ' must be an ISO-8601 UTC timestamp (YYYY-MM-DDTHH:MM:SSZ)'
            );
        }
        $year = (int) $match[1];
        $month = (int) $match[2];
        $day = (int) $match[3];
        $hour = (int) $match[4];
        $minute = (int) $match[5];
        $second = (int) $match[6];
        if (
            $year < 1
            || !checkdate($month, $day, $year)
            || $hour > 23
            || $minute > 59
            || $second > 59
        ) {
            throw new \InvalidArgumentException(
                'ScopeAssignment ' . $field
                . ' is not a valid ISO-8601 UTC timestamp: ' . $value
            );
        }
        return $value;
    }
}
