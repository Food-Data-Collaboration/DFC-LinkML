import { Scope } from "./Scope.js";
/**
 * The DFC authorisation scopes the connector knows about.
 *
 * The notation set is derived from the bundled v2.0.0 `scopes` taxonomy, so
 * adding a scope upstream is picked up by regeneration rather than by editing
 * this file. The concept IRIs are versioned — `…/taxonomies/v2.0.0/scopes.rdf#…`
 * — matching what the bundled JSON-LD context's `dfc-s` prefix expands to. The
 * unversioned `…/taxonomies/scopes.rdf#…` form some older payloads carry is
 * still accepted by {@link byIri}, but only the versioned form is minted: an
 * unversioned term follows whatever the default branch serves next (see
 * AGENTS.md "Versioned DFC URIs").
 */
export declare class ScopeCatalogue {
    /** Namespace the taxonomy's scope concept IRIs live in. Versioned. */
    static readonly IRI_BASE = "http://w3id.org/dfc/taxonomies/v2.0.0/scopes.rdf#";
    private readonly scopes;
    private readonly notationIndex;
    private readonly iriIndex;
    /**
     * @param scopes Every scope the catalogue should offer.
     */
    constructor(scopes: Scope[]);
    /**
     * The versioned IRI plus its versionless legacy alias.
     *
     * Scopes minted before the taxonomy namespace was pinned carry the
     * unversioned `…/taxonomies/scopes.rdf#…` IRI; `byIri` still resolves those.
     * A different *version* is not aliased — a v3 IRI is a different term.
     */
    private static iriForms;
    /**
     * The catalogue built from the taxonomy shipped with the package.
     *
     * Works offline; nothing is fetched.
     */
    static bundled(): ScopeCatalogue;
    /** Every scope, in taxonomy order. */
    all(): readonly Scope[];
    /**
     * Looks a scope up by its `skos:notation`.
     *
     * @returns The scope, or `undefined` when the notation is unknown.
     */
    byNotation(notation: string): Scope | undefined;
    /**
     * Looks a scope up by concept IRI.
     *
     * @returns The scope, or `undefined` when the IRI is unknown.
     */
    byIri(iri: string): Scope | undefined;
    /** Whether the catalogue recognises this notation. */
    contains(notation: string): boolean;
    /**
     * The scope for this notation.
     *
     * @throws Error when the notation is not in the taxonomy.
     */
    require(notation: string): Scope;
}
