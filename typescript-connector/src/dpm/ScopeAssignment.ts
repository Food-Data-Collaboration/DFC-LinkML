import {
  HAS_ASSIGNED_SCOPES,
  LOCAL_ID,
  PLATFORM_TYPE,
  RDF_LIST,
} from "./DfcTerms.js";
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
export class ScopeAssignment {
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
  constructor(
    owner: string,
    subject: string,
    scopes: Scope[],
    options: ScopeAssignmentOptions = {},
  ) {
    this.owner = requireNonEmpty(owner, "ScopeAssignment owner");
    this.subject = requireNonEmpty(subject, "ScopeAssignment subject");
    for (const scope of scopes) {
      if (!(scope instanceof Scope)) {
        throw new Error(
          `ScopeAssignment scopes must be Scope instances: ${JSON.stringify(scope)}`,
        );
      }
    }
    this.scopes = [...scopes];
    this.localId = optionalNonEmpty(options.localId, "ScopeAssignment localId");
    this.decidedBy = optionalNonEmpty(
      options.decidedBy,
      "ScopeAssignment decidedBy",
    );
    this.decidedAt =
      options.decidedAt === undefined
        ? undefined
        : assertUtcTimestamp(options.decidedAt, "ScopeAssignment decidedAt");
  }

  /**
   * Whether this assignment includes a scope.
   *
   * @param scope A scope, or its `skos:notation`.
   */
  has(scope: Scope | string): boolean {
    const notation = typeof scope === "string" ? scope : scope.notation;
    return this.scopes.some((s) => s.notation === notation);
  }

  /**
   * The scopes this assignment carries that the catalogue does not recognise.
   *
   * Assignment import never drops what it does not understand — silently
   * discarding a scope would be an authorisation decision made invisibly. This
   * method surfaces the same data so a caller can reject it, warn, or forward
   * it to a newer DPM.
   */
  unknown(catalogue: ScopeCatalogue): Scope[] {
    return this.scopes.filter((s) => !catalogue.contains(s.notation));
  }

  /**
   * This assignment as one platform node of the DPM wire document.
   *
   * @returns `{"@id": …, "@type": "dfc-t:Platform", "localId"?: …, "dfc-t:hasAssignedScopes": {"@type": "rdf:List", "@list": […]}}`.
   *
   * `owner`, `decidedBy` and `decidedAt` are deliberately absent: the owner is
   * the document URL context and the audit fields are store metadata.
   */
  toJSON(): Record<string, unknown> {
    const node: Record<string, unknown> = {
      "@id": this.subject,
      "@type": PLATFORM_TYPE,
    };
    if (this.localId !== undefined) {
      node[LOCAL_ID] = this.localId;
    }
    node[HAS_ASSIGNED_SCOPES] = {
      "@type": RDF_LIST,
      "@list": this.scopes.map((s) => s.toJSON()),
    };
    return node;
  }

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
  static fromJSON(
    node: unknown,
    owner: string,
    catalogue?: ScopeCatalogue,
  ): ScopeAssignment {
    const resolvedOwner = requireNonEmpty(owner, "ScopeAssignment.fromJSON owner");
    const record = ScopeAssignment.asRecord(node, "platform node");
    const rawType = record["@type"];
    if (
      rawType !== undefined &&
      !(Array.isArray(rawType) ? rawType : [rawType]).includes(PLATFORM_TYPE)
    ) {
      throw new Error(
        `DPM platform node @type must include "${PLATFORM_TYPE}": ${JSON.stringify(rawType)}`,
      );
    }
    const subject = record["@id"];
    if (typeof subject !== "string" || subject.length === 0) {
      throw new Error(
        "ScopeAssignment.fromJSON needs the platform @id: the document carries none",
      );
    }
    const localId = optionalNonEmpty(
      record[LOCAL_ID],
      "ScopeAssignment localId",
    );
    const list = ScopeAssignment.unwrapList(record);
    const scopes = list.map((element) => ScopeAssignment.fromElement(element, catalogue));
    return new ScopeAssignment(resolvedOwner, subject, scopes, { localId });
  }

  /** e.g. `ScopeAssignment(https://x/platform[2 scopes])`. */
  toString(): string {
    return `ScopeAssignment(${this.subject}[${this.scopes.length} scopes])`;
  }

  /**
   * Peels a platform node down to its scope elements.
   */
  private static unwrapList(record: Record<string, unknown>): unknown[] {
    const relation = record[HAS_ASSIGNED_SCOPES];
    if (relation === undefined) {
      if (Array.isArray(record["@list"])) {
        return record["@list"] as unknown[];
      }
      throw new Error(
        `DPM platform node carries no "${HAS_ASSIGNED_SCOPES}" and no "@list": ${JSON.stringify(record)}`,
      );
    }
    if (Array.isArray(relation)) {
      return relation;
    }
    const nested = ScopeAssignment.asRecord(
      relation,
      `"${HAS_ASSIGNED_SCOPES}" value`,
    );
    if (!Array.isArray(nested["@list"])) {
      throw new Error(`"${HAS_ASSIGNED_SCOPES}" carries no "@list"`);
    }
    return nested["@list"] as unknown[];
  }

  private static fromElement(
    element: unknown,
    catalogue?: ScopeCatalogue,
  ): Scope {
    const scope = Scope.fromJSON(element);
    const known = catalogue?.byNotation(scope.notation);
    if (scope.iri === scope.notation && known !== undefined) {
      return new Scope(scope.notation, known.iri);
    }
    return scope;
  }

  private static asRecord(
    node: unknown,
    what: string,
  ): Record<string, unknown> {
    if (node === null || typeof node !== "object" || Array.isArray(node)) {
      throw new Error(`Not a DPM ${what}: ${JSON.stringify(node)}`);
    }
    return node as Record<string, unknown>;
  }
}

/** A non-empty string, or a descriptive error. */
function requireNonEmpty(value: unknown, what: string): string {
  if (typeof value !== "string" || value.length === 0) {
    throw new Error(`${what} must be a non-empty string`);
  }
  return value;
}

/** Optional non-empty string; `undefined`/`null` mean absent. */
function optionalNonEmpty(value: unknown, what: string): string | undefined {
  if (value === undefined || value === null) {
    return undefined;
  }
  if (typeof value !== "string" || value.length === 0) {
    throw new Error(`${what} must be a non-empty string when supplied`);
  }
  return value;
}

/** UTC ISO-8601 timestamp pattern: `YYYY-MM-DDTHH:MM:SS(.fraction)?Z`. */
const UTC_TIMESTAMP =
  /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?Z$/;

/**
 * Validates an ISO-8601 UTC timestamp string and returns it unchanged.
 *
 * The same rule is applied in every connector: a date must exist (no rollover
 * of 2024-02-30), the time must be in range, and the zone must be `Z`. Accepts
 * optional fractional seconds of any precision.
 */
function assertUtcTimestamp(value: string, what: string): string {
  const match = UTC_TIMESTAMP.exec(value);
  if (!match) {
    throw new Error(
      `${what} must be an ISO-8601 UTC timestamp (YYYY-MM-DDTHH:MM:SSZ)`,
    );
  }
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const hour = Number(match[4]);
  const minute = Number(match[5]);
  const second = Number(match[6]);
  const fraction = match[7];
  const millis = fraction ? Number(fraction.slice(0, 3).padEnd(3, "0")) : 0;
  const date = new Date(0);
  date.setUTCFullYear(year, month - 1, day);
  date.setUTCHours(hour, minute, second, millis);
  const valid =
    year >= 1 &&
    date.getUTCFullYear() === year &&
    date.getUTCMonth() === month - 1 &&
    date.getUTCDate() === day &&
    date.getUTCHours() === hour &&
    date.getUTCMinutes() === minute &&
    date.getUTCSeconds() === second;
  if (!valid) {
    throw new Error(`${what} is not a valid ISO-8601 UTC timestamp: ${value}`);
  }
  return value;
}
