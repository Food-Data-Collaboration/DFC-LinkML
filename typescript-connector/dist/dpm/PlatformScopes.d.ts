import { Scope } from "./Scope.js";
import { ScopeAssignment } from "./ScopeAssignment.js";
import { ScopeCatalogue } from "./ScopeCatalogue.js";
/**
 * The platforms a DFC Agent has shared data with, and the scopes assigned to
 * each.
 *
 * This is the reference DPM client's GET collection document:
 * `{"@id": "<platforms URL>", "dfc-t:platforms": {"@type": "rdf:List",
 * "@list": [ <platform node> … ]}}`. `owner` is the DFC Agent whose data is
 * shared; it is context carried in the document URL, not a property of the
 * nodes, and is therefore required on construction and on import.
 */
export declare class PlatformScopes {
    /** DFC Agent whose data is shared. */
    readonly owner: string;
    /** `@id` of the platforms collection document, e.g. `/enterprises/{owner}/platforms`. */
    readonly id: string;
    /** The per-platform scope assignments, in document order. */
    readonly assignments: readonly ScopeAssignment[];
    /**
     * @param owner DFC Agent whose data is shared.
     * @param id `@id` of the platforms collection document.
     * @param assignments One assignment per platform.
     */
    constructor(owner: string, id: string, assignments: ScopeAssignment[]);
    /**
     * The scopes in this collection that the catalogue does not recognise.
     *
     * Nothing is dropped on import; this surfaces unknown scopes across every
     * platform so a caller can reject or forward them.
     */
    unknown(catalogue: ScopeCatalogue): Scope[];
    /**
     * This collection as the DPM wire document.
     *
     * @returns `{"@id": …, "dfc-t:platforms": {"@type": "rdf:List", "@list": […]}}`.
     */
    toJSON(): Record<string, unknown>;
    /**
     * Reads a DPM platforms collection document.
     *
     * Every element of the `dfc-t:platforms` list must be a platform node; the
     * platform's `@id` becomes the assignment's subject. Unknown scopes are kept
     * and reported by {@link unknown}.
     *
     * @param doc The collection document.
     * @param owner DFC Agent whose data is shared (context, not on the wire).
     * @param catalogue Catalogue used to resolve scope nodes missing an `@id`.
     * @throws Error when the document, owner or collection `@id` is malformed.
     */
    static fromJSON(doc: unknown, owner: string, catalogue?: ScopeCatalogue): PlatformScopes;
    /** e.g. `PlatformScopes(https://x:[2 platforms])`. */
    toString(): string;
}
