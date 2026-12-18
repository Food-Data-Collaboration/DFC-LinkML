import { Scope } from "./Scope.js";
import { ScopeAssignment, ScopeAssignmentOptions } from "./ScopeAssignment.js";
import { ScopeCatalogue } from "./ScopeCatalogue.js";
import { ScopeStore, ScopeVerdict } from "./ScopeStore.js";
/**
 * In-memory reference scope store.
 *
 * Process-local and non-durable: useful for tests, single-process demos and
 * embedding. Keyed on `(owner, subject)`.
 */
export declare class InMemoryScopeStore implements ScopeStore {
    private readonly catalogue;
    private readonly entries;
    /** @param catalogue Catalogue used for validation and scope resolution. */
    constructor(catalogue?: ScopeCatalogue);
    put(owner: string, subject: string, scopes: Scope[], options?: ScopeAssignmentOptions): void;
    get(owner: string, subject: string): ScopeAssignment | null;
    list(owner: string): ScopeAssignment[];
    remove(owner: string, subject: string): boolean;
    check(owner: string, subject: string, scope: Scope | string): ScopeVerdict;
    private static key;
}
