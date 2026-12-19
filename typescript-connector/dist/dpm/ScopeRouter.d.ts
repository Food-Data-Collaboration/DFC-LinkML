import { Scope } from "./Scope.js";
import { ScopeCatalogue } from "./ScopeCatalogue.js";
/** One explicit scope → resource segment mapping. */
export interface ScopeRoute {
    /** `skos:notation` of the scope that gates the route. */
    readonly notation: string;
    /** Resource segment the scope gates, e.g. `"enterprises"`. */
    readonly segment: string;
    /** HTTP verb the scope gates: `"GET"` for Read*, `"PUT"` for Write*. */
    readonly verb: "GET" | "PUT";
}
/**
 * The explicit scope → API path mapping.
 *
 * The DFC taxonomy gives the *set* of scopes; it does not say which endpoint
 * each scope guards. That mapping is a convention, so it is written out here
 * rather than derived from the scope names or from `reachable_from`. The table
 * is bound to the catalogue at construction: a shipped scope with no route, or
 * a route naming no shipped scope, fails loudly.
 *
 * Keyed on `skos:notation` throughout. If ADR-0014's dotted names land, only
 * this table changes.
 */
export declare const SCOPE_ROUTES: readonly ScopeRoute[];
/**
 * Binds the explicit scope routes to a scope catalogue and builds DPM paths.
 */
export declare class ScopeRouter {
    private readonly catalogue;
    private readonly byNotation;
    private readonly bySegmentVerb;
    /**
     * @param catalogue The catalogue whose scopes must match {@link SCOPE_ROUTES}
     *   exactly. Defaults to the bundled taxonomy.
     * @throws Error when a catalogue scope has no route, a route names a scope
     *   the catalogue does not ship, or a route is declared twice.
     */
    constructor(catalogue?: ScopeCatalogue);
    /** The resource segment the scope gates. */
    segment(scope: Scope | string): string;
    /** The HTTP verb the scope gates (`GET` or `PUT`). */
    verb(scope: Scope | string): "GET" | "PUT";
    /**
     * The scope that gates a resource segment and verb.
     *
     * @throws Error when no scope routes that segment/verb pair.
     */
    scopeFor(segment: string, verb: string): Scope;
    /**
     * The DPM platforms collection path for an owner.
     *
     * @returns `/enterprises/{owner}/platforms`, with the owner percent-encoded
     *   as one path segment.
     */
    platformsPath(owner: string): string;
    /**
     * The DPM platform resource path, as the reference client PUTs it.
     *
     * @returns `/enterprises/{owner}/platforms/{localId}`.
     */
    platformPath(owner: string, localId: string): string;
    private routeFor;
}
