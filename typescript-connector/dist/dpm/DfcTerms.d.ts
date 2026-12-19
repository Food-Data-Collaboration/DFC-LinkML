/**
 * The JSON-LD terms the DPM wire contract uses.
 *
 * `hasAssignedScopes`, `Scope` and `scope` are a de-facto extension. They are
 * absent from the published DFC Technical Ontology, and their `dfc-t:` prefix
 * resolves to a GitHub blob URL rather than the w3id namespace the rest of the
 * DFC vocabulary uses. They are pinned here as exact strings because the
 * reference client in `Food-Data-Collaboration/data-sharing-module` matches on
 * them literally.
 */
/** The namespace `dfc-t:` resolves to in the DPM's JSON-LD context. */
export declare const DFC_TECHNICAL_NAMESPACE = "https://github.com/datafoodconsortium/ontology/blob/master/src/DFC_TechnicalOntology.owl#";
/** Compact form of {@link DFC_TECHNICAL_NAMESPACE}. */
export declare const DFC_TECHNICAL_PREFIX = "dfc-t:";
/** `dfc-t:hasAssignedScopes` — the relation from a platform to its scopes. */
export declare const HAS_ASSIGNED_SCOPES = "dfc-t:hasAssignedScopes";
/** `dfc-t:Scope` — the `@type` each element of that relation carries. */
export declare const SCOPE_TYPE = "dfc-t:Scope";
/** `dfc-t:scope` — the `skos:notation` literal inside each list element. */
export declare const SCOPE_TERM = "dfc-t:scope";
/** `dfc-t:platforms` — the rdf:List of platform nodes in a DPM collection. */
export declare const PLATFORMS = "dfc-t:platforms";
/** `dfc-t:Platform` — the `@type` of a platform node in a DPM document. */
export declare const PLATFORM_TYPE = "dfc-t:Platform";
/** `localId` — the DPM server-internal id of a platform's holder. Not identity. */
export declare const LOCAL_ID = "localId";
/** `rdf:List` — the `@type` of the list wrapper itself. */
export declare const RDF_LIST = "rdf:List";
