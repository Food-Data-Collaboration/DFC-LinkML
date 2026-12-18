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
 * The platforms a DFC Agent has shared data with, and the scopes assigned to
 * each.
 *
 * This is the reference DPM client's GET collection document:
 * {"@id": "<platforms URL>", "dfc-t:platforms": {"@type": "rdf:List",
 * "@list": [<platform node> …]}}. owner is the DFC Agent whose data is shared;
 * it is context carried in the document URL, not a property of the nodes, and
 * is therefore required on construction and on import.
 */
final class PlatformScopes
{
    /** DFC Agent whose data is shared. */
    public readonly string $owner;

    /** @id of the platforms collection document. */
    public readonly string $id;

    /** @var ScopeAssignment[] the per-platform assignments, in document order. */
    public readonly array $assignments;

    /**
     * @param string $owner DFC Agent whose data is shared.
     * @param string $id @id of the platforms collection document.
     * @param ScopeAssignment[] $assignments One assignment per platform.
     */
    public function __construct(string $owner, string $id, array $assignments)
    {
        if ($owner === '') {
            throw new \InvalidArgumentException('PlatformScopes owner must be a non-empty string');
        }
        if ($id === '') {
            throw new \InvalidArgumentException('PlatformScopes id must be a non-empty string');
        }
        foreach ($assignments as $assignment) {
            if (!$assignment instanceof ScopeAssignment) {
                throw new \InvalidArgumentException(
                    'PlatformScopes assignments must be ScopeAssignment instances: '
                    . json_encode($assignment)
                );
            }
            if ($assignment->owner !== $owner) {
                throw new \InvalidArgumentException(
                    'PlatformScopes assignment owner "' . $assignment->owner
                    . '" does not match collection owner "' . $owner . '"'
                );
            }
        }
        $this->owner = $owner;
        $this->id = $id;
        $this->assignments = array_values($assignments);
    }

    /**
     * The scopes in this collection that the catalogue does not recognise.
     *
     * Nothing is dropped on import; this surfaces unknown scopes across every
     * platform so a caller can reject or forward them.
     *
     * @return Scope[]
     */
    public function unknown(ScopeCatalogue $catalogue): array
    {
        $unknown = [];
        foreach ($this->assignments as $assignment) {
            foreach ($assignment->unknown($catalogue) as $scope) {
                $unknown[] = $scope;
            }
        }
        return $unknown;
    }

    /**
     * This collection as the DPM wire document.
     *
     * @return array<string, mixed>
     */
    public function toArray(): array
    {
        return [
            '@id' => $this->id,
            DfcTerms::PLATFORMS => [
                '@type' => DfcTerms::RDF_LIST,
                '@list' => array_map(
                    fn(ScopeAssignment $assignment): array => $assignment->toArray(),
                    $this->assignments
                ),
            ],
        ];
    }

    /**
     * Reads a DPM platforms collection document.
     *
     * Every element of the dfc-t:platforms list must be a platform node; the
     * platform's @id becomes the assignment's subject. Unknown scopes are kept
     * and reported by unknown().
     *
     * @param mixed $doc The collection document.
     * @param string $owner DFC Agent whose data is shared (context, not on the wire).
     * @param ScopeCatalogue|null $catalogue Used to resolve scope nodes missing an @id.
     * @throws \InvalidArgumentException When the document, owner or collection
     *   @id is malformed.
     */
    public static function fromArray(
        mixed $doc,
        string $owner,
        ?ScopeCatalogue $catalogue = null
    ): self {
        if ($owner === '') {
            throw new \InvalidArgumentException(
                'PlatformScopes::fromArray owner must be a non-empty string'
            );
        }
        if (!is_array($doc) || array_is_list($doc)) {
            throw new \InvalidArgumentException(
                'Not a DPM platforms document: ' . json_encode($doc)
            );
        }
        $id = $doc['@id'] ?? null;
        if (!is_string($id) || $id === '') {
            throw new \InvalidArgumentException(
                'PlatformScopes::fromArray needs the platforms collection @id: the document carries none'
            );
        }
        $relation = $doc[DfcTerms::PLATFORMS] ?? null;
        if ($relation === null) {
            throw new \InvalidArgumentException(
                'DPM platforms document carries no ' . DfcTerms::PLATFORMS
                . ': ' . json_encode($doc)
            );
        }
        if (is_array($relation) && array_is_list($relation)) {
            $list = $relation;
        } elseif (is_array($relation)) {
            if (array_key_exists('@type', $relation) && $relation['@type'] !== DfcTerms::RDF_LIST) {
                throw new \InvalidArgumentException(
                    DfcTerms::PLATFORMS . ' @type must be ' . DfcTerms::RDF_LIST
                    . ': ' . json_encode($relation['@type'])
                );
            }
            if (!isset($relation['@list']) || !is_array($relation['@list'])) {
                throw new \InvalidArgumentException(
                    DfcTerms::PLATFORMS . ' carries no @list'
                );
            }
            $list = array_values($relation['@list']);
        } else {
            throw new \InvalidArgumentException(
                DfcTerms::PLATFORMS . ' must be an rdf:List: ' . json_encode($relation)
            );
        }

        $assignments = array_map(
            fn(mixed $item): ScopeAssignment => ScopeAssignment::fromArray($item, $owner, $catalogue),
            $list
        );
        return new self($owner, $id, $assignments);
    }

    public function __toString(): string
    {
        return 'PlatformScopes(' . $this->owner . ': ' . count($this->assignments) . ' platforms)';
    }
}
