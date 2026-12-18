import * as fs from "node:fs";
import * as path from "node:path";
import { Scope } from "./Scope.js";
import { ScopeAssignment, ScopeAssignmentOptions } from "./ScopeAssignment.js";
import { ScopeCatalogue } from "./ScopeCatalogue.js";
import {
  ScopeStore,
  ScopeStoreError,
  ScopeVerdict,
  assertStoreKey,
  assertStoreOwner,
  compareStrings,
  prepareStoredAssignment,
  scopeStoreVerdict,
} from "./ScopeStore.js";

/** Envelope format version for {@link FileScopeStore} files. */
export const FILE_SCOPE_STORE_VERSION = 1;

/**
 * JSON-file reference scope store.
 *
 * Assignments live in a store envelope (not the bare wire platform node) so
 * `owner` and the audit fields survive alongside the scopes. Every operation
 * reads the file, so concurrent writers are last-write-wins; writes go through
 * a temporary file and rename. A missing file is an empty store; an unreadable,
 * corrupt or unknown-scope file throws {@link ScopeStoreError} — never "no
 * grant".
 */
export class FileScopeStore implements ScopeStore {
  private readonly filePath: string;
  private readonly catalogue: ScopeCatalogue;

  /**
   * @param filePath Path to the store file. Need not exist yet.
   * @param catalogue Catalogue used for validation and scope resolution.
   */
  constructor(
    filePath: string,
    catalogue: ScopeCatalogue = ScopeCatalogue.bundled(),
  ) {
    if (typeof filePath !== "string" || filePath.length === 0) {
      throw new Error("FileScopeStore path must be a non-empty string");
    }
    this.filePath = filePath;
    this.catalogue = catalogue;
  }

  put(
    owner: string,
    subject: string,
    scopes: Scope[],
    options: ScopeAssignmentOptions = {},
  ): void {
    const assignment = prepareStoredAssignment(
      this.catalogue,
      owner,
      subject,
      scopes,
      options,
    );
    const entries = this.loadMap();
    entries.set(FileScopeStore.key(assignment.owner, assignment.subject), assignment);
    this.writeAll([...entries.values()]);
  }

  get(owner: string, subject: string): ScopeAssignment | null {
    assertStoreKey(owner, subject);
    return this.loadMap().get(FileScopeStore.key(owner, subject)) ?? null;
  }

  list(owner: string): ScopeAssignment[] {
    assertStoreOwner(owner);
    return [...this.loadMap().values()]
      .filter((assignment) => assignment.owner === owner)
      .sort((a, b) => compareStrings(a.subject, b.subject));
  }

  remove(owner: string, subject: string): boolean {
    assertStoreKey(owner, subject);
    const entries = this.loadMap();
    if (!entries.delete(FileScopeStore.key(owner, subject))) {
      return false;
    }
    this.writeAll([...entries.values()]);
    return true;
  }

  check(owner: string, subject: string, scope: Scope | string): ScopeVerdict {
    assertStoreKey(owner, subject);
    const assignment = this.loadMap().get(FileScopeStore.key(owner, subject)) ?? null;
    return scopeStoreVerdict(this.catalogue, assignment, scope);
  }

  private static key(owner: string, subject: string): string {
    return `${owner}\u0000${subject}`;
  }

  private malformed(detail: string): never {
    throw new ScopeStoreError(
      `Malformed scope store at ${this.filePath}: ${detail}`,
    );
  }

  private loadMap(): Map<string, ScopeAssignment> {
    let raw: string;
    try {
      raw = fs.readFileSync(this.filePath, "utf8");
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code === "ENOENT") {
        return new Map();
      }
      throw new ScopeStoreError(
        `Cannot read scope store at ${this.filePath}: ${errorMessage(error)}`,
        { cause: error },
      );
    }

    let doc: unknown;
    try {
      doc = JSON.parse(raw);
    } catch (error) {
      throw new ScopeStoreError(
        `Scope store at ${this.filePath} is not valid JSON`,
        { cause: error },
      );
    }
    if (!isRecord(doc)) {
      this.malformed("root must be a JSON object");
    }
    if (doc.version !== FILE_SCOPE_STORE_VERSION) {
      this.malformed(
        `unsupported version ${JSON.stringify(doc.version)} (expected ${FILE_SCOPE_STORE_VERSION})`,
      );
    }
    if (!Array.isArray(doc.assignments)) {
      this.malformed('"assignments" must be an array');
    }

    const entries = new Map<string, ScopeAssignment>();
    for (const rawEntry of doc.assignments) {
      if (!isRecord(rawEntry)) {
        this.malformed("each assignment must be an object");
      }
      const entry = rawEntry;
      const owner = entry.owner;
      const subject = entry.subject;
      if (typeof owner !== "string" || owner.length === 0) {
        this.malformed("assignment owner must be a non-empty string");
      }
      if (typeof subject !== "string" || subject.length === 0) {
        this.malformed("assignment subject must be a non-empty string");
      }
      const localId = this.readOptionalString(entry.localId, "localId");
      const decidedBy = this.readOptionalString(entry.decidedBy, "decidedBy");
      const decidedAt = this.readOptionalString(entry.decidedAt, "decidedAt");
      if (!Array.isArray(entry.scopes)) {
        this.malformed(`assignment ${subject}: "scopes" must be an array of notations`);
      }
      const scopes: Scope[] = entry.scopes.map((notation) => {
        if (typeof notation !== "string" || notation.length === 0) {
          this.malformed(`assignment ${subject}: scope notation must be a non-empty string`);
        }
        const known = this.catalogue.byNotation(notation);
        if (known === undefined) {
          throw new ScopeStoreError(
            `Scope store at ${this.filePath} contains unknown DFC scope "${notation}"`,
          );
        }
        return known;
      });
      let assignment: ScopeAssignment;
      try {
        assignment = new ScopeAssignment(owner, subject, scopes, {
          localId,
          decidedBy,
          decidedAt,
        });
      } catch (error) {
        this.malformed(`assignment ${subject}: ${errorMessage(error)}`);
      }
      const key = FileScopeStore.key(assignment.owner, assignment.subject);
      if (entries.has(key)) {
        this.malformed(`duplicate assignment for owner/subject (${subject})`);
      }
      entries.set(key, assignment);
    }
    return entries;
  }

  private readOptionalString(value: unknown, field: string): string | undefined {
    if (value === undefined || value === null) {
      return undefined;
    }
    if (typeof value !== "string" || value.length === 0) {
      this.malformed(`${field} must be a non-empty string when present`);
    }
    return value;
  }

  private writeAll(assignments: ScopeAssignment[]): void {
    const sorted = [...assignments].sort((a, b) => {
      const byOwner = compareStrings(a.owner, b.owner);
      return byOwner !== 0 ? byOwner : compareStrings(a.subject, b.subject);
    });
    const doc = {
      version: FILE_SCOPE_STORE_VERSION,
      assignments: sorted.map((assignment) => {
        const entry: Record<string, unknown> = {
          owner: assignment.owner,
          subject: assignment.subject,
        };
        if (assignment.localId !== undefined) {
          entry.localId = assignment.localId;
        }
        entry.scopes = assignment.scopes.map((scope) => scope.notation);
        if (assignment.decidedBy !== undefined) {
          entry.decidedBy = assignment.decidedBy;
        }
        if (assignment.decidedAt !== undefined) {
          entry.decidedAt = assignment.decidedAt;
        }
        return entry;
      }),
    };
    const json = `${JSON.stringify(doc, null, 2)}\n`;
    const directory = path.dirname(this.filePath);
    const tmpPath = path.join(
      directory,
      `.${path.basename(this.filePath)}.${process.pid}.${Date.now()}.tmp`,
    );
    try {
      fs.writeFileSync(tmpPath, json, "utf8");
      fs.renameSync(tmpPath, this.filePath);
    } catch (error) {
      try {
        fs.rmSync(tmpPath, { force: true });
      } catch {
        // Best-effort cleanup; the original failure is what matters.
      }
      throw new ScopeStoreError(
        `Cannot write scope store at ${this.filePath}: ${errorMessage(error)}`,
        { cause: error },
      );
    }
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}
