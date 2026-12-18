import { PLATFORMS, RDF_LIST } from "./DfcTerms.js";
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
export class PlatformScopes {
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
  constructor(owner: string, id: string, assignments: ScopeAssignment[]) {
    this.owner = requireNonEmpty(owner, "PlatformScopes owner");
    this.id = requireNonEmpty(id, "PlatformScopes id");
    for (const assignment of assignments) {
      if (!(assignment instanceof ScopeAssignment)) {
        throw new Error(
          `PlatformScopes assignments must be ScopeAssignment instances: ${JSON.stringify(assignment)}`,
        );
      }
      if (assignment.owner !== this.owner) {
        throw new Error(
          `PlatformScopes assignment owner "${assignment.owner}" does not match collection owner "${this.owner}"`,
        );
      }
    }
    this.assignments = [...assignments];
  }

  /**
   * The scopes in this collection that the catalogue does not recognise.
   *
   * Nothing is dropped on import; this surfaces unknown scopes across every
   * platform so a caller can reject or forward them.
   */
  unknown(catalogue: ScopeCatalogue): Scope[] {
    return this.assignments.flatMap((assignment) =>
      assignment.unknown(catalogue),
    );
  }

  /**
   * This collection as the DPM wire document.
   *
   * @returns `{"@id": …, "dfc-t:platforms": {"@type": "rdf:List", "@list": […]}}`.
   */
  toJSON(): Record<string, unknown> {
    return {
      "@id": this.id,
      [PLATFORMS]: {
        "@type": RDF_LIST,
        "@list": this.assignments.map((assignment) => assignment.toJSON()),
      },
    };
  }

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
  static fromJSON(
    doc: unknown,
    owner: string,
    catalogue?: ScopeCatalogue,
  ): PlatformScopes {
    const resolvedOwner = requireNonEmpty(owner, "PlatformScopes.fromJSON owner");
    if (doc === null || typeof doc !== "object" || Array.isArray(doc)) {
      throw new Error(`Not a DPM platforms document: ${JSON.stringify(doc)}`);
    }
    const record = doc as Record<string, unknown>;
    const id = record["@id"];
    if (typeof id !== "string" || id.length === 0) {
      throw new Error(
        "PlatformScopes.fromJSON needs the platforms collection @id: the document carries none",
      );
    }
    const relation = record[PLATFORMS];
    if (relation === undefined) {
      throw new Error(
        `DPM platforms document carries no "${PLATFORMS}": ${JSON.stringify(doc)}`,
      );
    }
    let list: unknown[];
    if (Array.isArray(relation)) {
      list = relation;
    } else if (relation !== null && typeof relation === "object") {
      const nested = relation as Record<string, unknown>;
      if (nested["@type"] !== undefined && nested["@type"] !== RDF_LIST) {
        throw new Error(
          `"${PLATFORMS}" @type must be "${RDF_LIST}": ${JSON.stringify(nested["@type"])}`,
        );
      }
      if (!Array.isArray(nested["@list"])) {
        throw new Error(`"${PLATFORMS}" carries no "@list"`);
      }
      list = nested["@list"] as unknown[];
    } else {
      throw new Error(
        `"${PLATFORMS}" must be an rdf:List: ${JSON.stringify(relation)}`,
      );
    }
    const assignments = list.map((item) =>
      ScopeAssignment.fromJSON(item, resolvedOwner, catalogue),
    );
    return new PlatformScopes(resolvedOwner, id, assignments);
  }

  /** e.g. `PlatformScopes(https://x:[2 platforms])`. */
  toString(): string {
    return `PlatformScopes(${this.owner}: ${this.assignments.length} platforms)`;
  }
}

function requireNonEmpty(value: unknown, what: string): string {
  if (typeof value !== "string" || value.length === 0) {
    throw new Error(`${what} must be a non-empty string`);
  }
  return value;
}
