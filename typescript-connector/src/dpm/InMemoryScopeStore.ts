import { Scope } from "./Scope.js";
import { ScopeAssignment, ScopeAssignmentOptions } from "./ScopeAssignment.js";
import { ScopeCatalogue } from "./ScopeCatalogue.js";
import {
  ScopeStore,
  ScopeVerdict,
  assertStoreKey,
  assertStoreOwner,
  compareStrings,
  prepareStoredAssignment,
  scopeStoreVerdict,
} from "./ScopeStore.js";

/**
 * In-memory reference scope store.
 *
 * Process-local and non-durable: useful for tests, single-process demos and
 * embedding. Keyed on `(owner, subject)`.
 */
export class InMemoryScopeStore implements ScopeStore {
  private readonly catalogue: ScopeCatalogue;
  private readonly entries = new Map<string, ScopeAssignment>();

  /** @param catalogue Catalogue used for validation and scope resolution. */
  constructor(catalogue: ScopeCatalogue = ScopeCatalogue.bundled()) {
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
    this.entries.set(InMemoryScopeStore.key(assignment.owner, assignment.subject), assignment);
  }

  get(owner: string, subject: string): ScopeAssignment | null {
    assertStoreKey(owner, subject);
    return this.entries.get(InMemoryScopeStore.key(owner, subject)) ?? null;
  }

  list(owner: string): ScopeAssignment[] {
    assertStoreOwner(owner);
    return [...this.entries.values()]
      .filter((assignment) => assignment.owner === owner)
      .sort((a, b) => compareStrings(a.subject, b.subject));
  }

  remove(owner: string, subject: string): boolean {
    assertStoreKey(owner, subject);
    return this.entries.delete(InMemoryScopeStore.key(owner, subject));
  }

  check(owner: string, subject: string, scope: Scope | string): ScopeVerdict {
    assertStoreKey(owner, subject);
    const assignment =
      this.entries.get(InMemoryScopeStore.key(owner, subject)) ?? null;
    return scopeStoreVerdict(this.catalogue, assignment, scope);
  }

  private static key(owner: string, subject: string): string {
    return `${owner}\u0000${subject}`;
  }
}
