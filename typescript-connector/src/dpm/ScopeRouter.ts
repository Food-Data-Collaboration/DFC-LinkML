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
export const SCOPE_ROUTES: readonly ScopeRoute[] = [
  { notation: "ReadEnterprise", segment: "enterprises", verb: "GET" },
  { notation: "WriteEnterprise", segment: "enterprises", verb: "PUT" },
  { notation: "ReadProducts", segment: "products", verb: "GET" },
  { notation: "WriteProducts", segment: "products", verb: "PUT" },
  { notation: "ReadOrders", segment: "orders", verb: "GET" },
  { notation: "WriteOrders", segment: "orders", verb: "PUT" },
];

/**
 * Binds the explicit scope routes to a scope catalogue and builds DPM paths.
 */
export class ScopeRouter {
  private readonly catalogue: ScopeCatalogue;
  private readonly byNotation: Map<string, ScopeRoute>;
  private readonly bySegmentVerb: Map<string, ScopeRoute>;

  /**
   * @param catalogue The catalogue whose scopes must match {@link SCOPE_ROUTES}
   *   exactly. Defaults to the bundled taxonomy.
   * @throws Error when a catalogue scope has no route, a route names a scope
   *   the catalogue does not ship, or a route is declared twice.
   */
  constructor(catalogue: ScopeCatalogue = ScopeCatalogue.bundled()) {
    this.catalogue = catalogue;
    this.byNotation = new Map();
    this.bySegmentVerb = new Map();
    for (const route of SCOPE_ROUTES) {
      const key = `${route.segment} ${route.verb}`;
      if (this.byNotation.has(route.notation)) {
        throw new Error(`ScopeRouter declares two routes for scope "${route.notation}"`);
      }
      if (this.bySegmentVerb.has(key)) {
        throw new Error(`ScopeRouter declares two scopes for ${route.verb} /${route.segment}`);
      }
      this.byNotation.set(route.notation, route);
      this.bySegmentVerb.set(key, route);
    }
    const missing = catalogue
      .all()
      .map((scope) => scope.notation)
      .filter((notation) => !this.byNotation.has(notation));
    const orphaned = [...this.byNotation.keys()].filter(
      (notation) => !catalogue.contains(notation),
    );
    if (missing.length > 0 || orphaned.length > 0) {
      const parts: string[] = [];
      if (missing.length > 0) {
        parts.push(`no route for shipped scopes: ${missing.join(", ")}`);
      }
      if (orphaned.length > 0) {
        parts.push(`routes naming unknown scopes: ${orphaned.join(", ")}`);
      }
      throw new Error(
        `ScopeRouter route table does not match the scope catalogue (${parts.join("; ")})`,
      );
    }
  }

  /** The resource segment the scope gates. */
  segment(scope: Scope | string): string {
    return this.routeFor(scope).segment;
  }

  /** The HTTP verb the scope gates (`GET` or `PUT`). */
  verb(scope: Scope | string): "GET" | "PUT" {
    return this.routeFor(scope).verb;
  }

  /**
   * The scope that gates a resource segment and verb.
   *
   * @throws Error when no scope routes that segment/verb pair.
   */
  scopeFor(segment: string, verb: string): Scope {
    const normalized = verb.toUpperCase();
    if (normalized !== "GET" && normalized !== "PUT") {
      throw new Error(`Unsupported HTTP verb "${verb}" for DFC scope routing`);
    }
    const route = this.bySegmentVerb.get(`${segment} ${normalized}`);
    if (route === undefined) {
      throw new Error(`No DFC scope routes ${normalized} /${segment}`);
    }
    return this.catalogue.require(route.notation);
  }

  /**
   * The DPM platforms collection path for an owner.
   *
   * @returns `/enterprises/{owner}/platforms`, with the owner percent-encoded
   *   as one path segment.
   */
  platformsPath(owner: string): string {
    return `/enterprises/${encodePathSegment(requireNonEmpty(owner, "owner"))}/platforms`;
  }

  /**
   * The DPM platform resource path, as the reference client PUTs it.
   *
   * @returns `/enterprises/{owner}/platforms/{localId}`.
   */
  platformPath(owner: string, localId: string): string {
    return `${this.platformsPath(owner)}/${encodePathSegment(requireNonEmpty(localId, "localId"))}`;
  }

  private routeFor(scope: Scope | string): ScopeRoute {
    const notation = typeof scope === "string" ? scope : scope.notation;
    if (!this.catalogue.contains(notation)) {
      throw new Error(`Unknown DFC scope "${notation}"`);
    }
    const route = this.byNotation.get(notation);
    if (route === undefined) {
      throw new Error(`No DFC API route for scope "${notation}"`);
    }
    return route;
  }
}

/** Encodes a value as one RFC 3986 path segment (unreserved characters only). */
function encodePathSegment(value: string): string {
  return encodeURIComponent(value).replace(
    /[!'()*]/g,
    (char) => `%${char.charCodeAt(0).toString(16).toUpperCase()}`,
  );
}

function requireNonEmpty(value: unknown, what: string): string {
  if (typeof value !== "string" || value.length === 0) {
    throw new Error(`${what} must be a non-empty string`);
  }
  return value;
}
