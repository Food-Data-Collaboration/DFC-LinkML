import { Scope } from "./Scope.js";
import { ScopeCatalogue } from "./ScopeCatalogue.js";
/**
 * Optional metadata carried beside an assignment.
 *
 * It is store metadata, not part of the platform node on the wire: `localId`
 * is the DPM server's internal id for the holder, and `decidedBy`/`decidedAt`
 * audit the consent decision that produced the assignment.
 */
export interface ScopeAssignmentOptions {
    /** DPM server-internal id for the subject. Not identity. */
    localId?: string;
    /** Verified OIDC principal that made the change. Audit only. */
    decidedBy?: string;
    /** ISO-8601 UTC timestamp of the decision. Audit only. */
    decidedAt?: string;
}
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
 * Three roles can be involved: `owner` is the DFC Agent whose data is shared,
 * `subject` is the holder of the scopes, and `decidedBy` is the verified OIDC
 * principal that made the change (audit only; it never grants anything).
 *
 * The assignment table is deployment state, differing per installation and per
 * consent decision, which is why it is a hand-written model rather than a class
 * generated from the LinkML schema.
 */
export declare class ScopeAssignment {
    /** DFC Agent whose data is shared (`Organization` today, `Person` possible). */
    readonly owner: string;
    /** `@id` of the platform or organisation holding the scopes. */
    readonly subject: string;
    /** The assigned scopes, in the order given. */
    readonly scopes: readonly Scope[];
    /** DPM server-internal id for the subject. Not identity. */
    readonly localId?: string;
    /** Verified OIDC principal that made the change. Audit only. */
    readonly decidedBy?: string;
    /** ISO-8601 UTC timestamp of the decision. Audit only. */
    readonly decidedAt?: string;
    /**
     * @param owner DFC Agent whose data is shared.
     * @param subject `@id` of the platform or organisation holding the scopes.
     * @param scopes The scopes assigned to it.
     * @param options Optional store metadata (localId and audit fields).
     */
    constructor(owner: string, subject: string, scopes: Scope[], options?: ScopeAssignmentOptions);
    /**
     * Whether this assignment includes a scope.
     *
     * @param scope A scope, or its `skos:notation`.
     */
    has(scope: Scope | string): boolean;
    /**
     * The scopes this assignment carries that the catalogue does not recognise.
     *
     * Assignment import never drops what it does not understand — silently
     * discarding a scope would be an authorisation decision made invisibly. This
     * method surfaces the same data so a caller can reject it, warn, or forward
     * it to a newer DPM.
     */
    unknown(catalogue: ScopeCatalogue): Scope[];
    /**
     * This assignment as one platform node of the DPM wire document.
     *
     * @returns `{"@id": …, "@type": "dfc-t:Platform", "localId"?: …, "dfc-t:hasAssignedScopes": {"@type": "rdf:List", "@list": […]}}`.
     *
     * `owner`, `decidedBy` and `decidedAt` are deliberately absent: the owner is
     * the document URL context and the audit fields are store metadata.
     */
    toJSON(): Record<string, unknown>;
    /**
     * Reads a platform scope assignment from a DPM platform node.
     *
     * Tolerant of the scopes relation shapes that occur in practice: the
     * `dfc-t:hasAssignedScopes` object with `@list`, a bare array under that
     * predicate, or a node-level `@list`. The platform's `@id` is required and
     * becomes {@link subject}; `owner` cannot be read from the node and must be
     * supplied by the caller.
     *
     * Nothing is dropped on the way in. An element the catalogue does not
     * recognise is kept as-is and reported by {@link unknown}.
     *
     * @param node The platform node to read.
     * @param owner DFC Agent whose data is shared (context, not on the wire).
     * @param catalogue Catalogue used to resolve an element that carries only a
     *   `dfc-t:scope` literal and no `@id`.
     * @throws Error when the owner or platform `@id` is missing, or an element
     *   is malformed.
     */
    static fromJSON(node: unknown, owner: string, catalogue?: ScopeCatalogue): ScopeAssignment;
    /** e.g. `ScopeAssignment(https://x/platform[2 scopes])`. */
    toString(): string;
    /**
     * Peels a platform node down to its scope elements.
     */
    private static unwrapList;
    private static fromElement;
    private static asRecord;
}
