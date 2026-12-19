import { ScopeCatalogue } from "./ScopeCatalogue.js";
import { assertStoreKey, assertStoreOwner, compareStrings, prepareStoredAssignment, scopeStoreVerdict, } from "./ScopeStore.js";
/**
 * In-memory reference scope store.
 *
 * Process-local and non-durable: useful for tests, single-process demos and
 * embedding. Keyed on `(owner, subject)`.
 */
export class InMemoryScopeStore {
    catalogue;
    entries = new Map();
    /** @param catalogue Catalogue used for validation and scope resolution. */
    constructor(catalogue = ScopeCatalogue.bundled()) {
        this.catalogue = catalogue;
    }
    put(owner, subject, scopes, options = {}) {
        const assignment = prepareStoredAssignment(this.catalogue, owner, subject, scopes, options);
        this.entries.set(InMemoryScopeStore.key(assignment.owner, assignment.subject), assignment);
    }
    get(owner, subject) {
        assertStoreKey(owner, subject);
        return this.entries.get(InMemoryScopeStore.key(owner, subject)) ?? null;
    }
    list(owner) {
        assertStoreOwner(owner);
        return [...this.entries.values()]
            .filter((assignment) => assignment.owner === owner)
            .sort((a, b) => compareStrings(a.subject, b.subject));
    }
    remove(owner, subject) {
        assertStoreKey(owner, subject);
        return this.entries.delete(InMemoryScopeStore.key(owner, subject));
    }
    check(owner, subject, scope) {
        assertStoreKey(owner, subject);
        const assignment = this.entries.get(InMemoryScopeStore.key(owner, subject)) ?? null;
        return scopeStoreVerdict(this.catalogue, assignment, scope);
    }
    static key(owner, subject) {
        return `${owner}\u0000${subject}`;
    }
}
