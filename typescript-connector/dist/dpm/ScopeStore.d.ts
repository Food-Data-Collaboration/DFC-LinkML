import { Scope } from "./Scope.js";
import { ScopeAssignment, ScopeAssignmentOptions } from "./ScopeAssignment.js";
import { ScopeCatalogue } from "./ScopeCatalogue.js";
/**
 * The verdicts a scope-store gate can return.
 *
 * `unknown-scope` is a denial: a scope the catalogue does not recognise can
 * never be permissive. Storage failures are not verdicts at all — they throw
 * {@link ScopeStoreError} so an outage cannot be mistaken for "no grant".
 */
export declare const ScopeVerdict: {
    readonly ALLOWED: "allowed";
    readonly NO_GRANT: "no-grant";
    readonly UNKNOWN_SCOPE: "unknown-scope";
};
export type ScopeVerdict = (typeof ScopeVerdict)[keyof typeof ScopeVerdict];
/**
 * Thrown when the store backend cannot be read or written.
 *
 * Distinct from {@link ScopeVerdict} on purpose: callers must be able to tell
 * "the subject has no grant" from "storage failed", or an outage becomes a
 * silent permission decision. Fail closed and propagate this error.
 */
export declare class ScopeStoreError extends Error {
    constructor(message: string, options?: {
        cause?: unknown;
    });
}
/**
 * The scope-assignment storage contract.
 *
 * Keyed on `(owner, subject)`, not organisation/platform: `owner` is the DFC
 * Agent whose data is shared and `subject` is the holder of the scopes. The
 * gate is `check(owner, subject, scope)`; in a server `subject` is derived
 * from the verified token and `owner` from the resource being accessed.
 */
export interface ScopeStore {
    /**
     * Replace the assignment for `(owner, subject)`.
     *
     * Every scope must be recognised by the catalogue — storing an unknown scope
     * is rejected loudly rather than persisted. An empty scope list is a valid
     * explicit revocation.
     */
    put(owner: string, subject: string, scopes: Scope[], options?: ScopeAssignmentOptions): void;
    /** The stored assignment, or `null` when none is stored. */
    get(owner: string, subject: string): ScopeAssignment | null;
    /** Every assignment for an owner, ordered by subject. */
    list(owner: string): ScopeAssignment[];
    /** Remove an assignment; returns whether one existed. */
    remove(owner: string, subject: string): boolean;
    /**
     * The gate: is `scope` granted to `(owner, subject)`?
     *
     * @throws ScopeStoreError on backend failure — never a verdict.
     */
    check(owner: string, subject: string, scope: Scope | string): ScopeVerdict;
}
/** Validates an owner argument for owner-scoped operations. */
export declare function assertStoreOwner(owner: unknown): string;
/** Validates the `(owner, subject)` key for per-assignment operations. */
export declare function assertStoreKey(owner: unknown, subject: unknown): void;
/**
 * Validates and canonicalises an assignment before it is stored.
 *
 * Rejects any scope notation the catalogue does not recognise; canonicalises
 * the stored scope IRI from the catalogue so the store keeps one identity per
 * notation.
 */
export declare function prepareStoredAssignment(catalogue: ScopeCatalogue, owner: string, subject: string, scopes: Scope[], options?: ScopeAssignmentOptions): ScopeAssignment;
/** Computes the gate verdict from a loaded assignment. */
export declare function scopeStoreVerdict(catalogue: ScopeCatalogue, assignment: ScopeAssignment | null, scope: Scope | string): ScopeVerdict;
/** Deterministic string ordering (UTF-16 code unit, locale-independent). */
export declare function compareStrings(a: string, b: string): number;
