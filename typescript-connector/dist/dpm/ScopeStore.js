import { Scope } from "./Scope.js";
import { ScopeAssignment } from "./ScopeAssignment.js";
/**
 * The verdicts a scope-store gate can return.
 *
 * `unknown-scope` is a denial: a scope the catalogue does not recognise can
 * never be permissive. Storage failures are not verdicts at all — they throw
 * {@link ScopeStoreError} so an outage cannot be mistaken for "no grant".
 */
export const ScopeVerdict = {
    ALLOWED: "allowed",
    NO_GRANT: "no-grant",
    UNKNOWN_SCOPE: "unknown-scope",
};
/**
 * Thrown when the store backend cannot be read or written.
 *
 * Distinct from {@link ScopeVerdict} on purpose: callers must be able to tell
 * "the subject has no grant" from "storage failed", or an outage becomes a
 * silent permission decision. Fail closed and propagate this error.
 */
export class ScopeStoreError extends Error {
    constructor(message, options) {
        super(message);
        this.name = "ScopeStoreError";
        if (options?.cause !== undefined) {
            this.cause = options.cause;
        }
    }
}
/** Validates an owner argument for owner-scoped operations. */
export function assertStoreOwner(owner) {
    if (typeof owner !== "string" || owner.length === 0) {
        throw new Error("ScopeStore owner must be a non-empty string");
    }
    return owner;
}
/** Validates the `(owner, subject)` key for per-assignment operations. */
export function assertStoreKey(owner, subject) {
    assertStoreOwner(owner);
    if (typeof subject !== "string" || subject.length === 0) {
        throw new Error("ScopeStore subject must be a non-empty string");
    }
}
/**
 * Validates and canonicalises an assignment before it is stored.
 *
 * Rejects any scope notation the catalogue does not recognise; canonicalises
 * the stored scope IRI from the catalogue so the store keeps one identity per
 * notation.
 */
export function prepareStoredAssignment(catalogue, owner, subject, scopes, options = {}) {
    if (!Array.isArray(scopes)) {
        throw new Error("ScopeStore scopes must be an array of Scope");
    }
    const canonical = scopes.map((scope) => {
        if (!(scope instanceof Scope)) {
            throw new Error(`ScopeStore scopes must be Scope instances: ${JSON.stringify(scope)}`);
        }
        const known = catalogue.byNotation(scope.notation);
        if (known === undefined) {
            throw new Error(`Cannot store unknown DFC scope "${scope.notation}". Known scopes: ${catalogue
                .all()
                .map((s) => s.notation)
                .join(", ")}`);
        }
        return known;
    });
    return new ScopeAssignment(owner, subject, canonical, options);
}
/** Computes the gate verdict from a loaded assignment. */
export function scopeStoreVerdict(catalogue, assignment, scope) {
    const notation = typeof scope === "string" ? scope : scope.notation;
    if (!catalogue.contains(notation)) {
        return ScopeVerdict.UNKNOWN_SCOPE;
    }
    if (assignment === null) {
        return ScopeVerdict.NO_GRANT;
    }
    return assignment.has(notation)
        ? ScopeVerdict.ALLOWED
        : ScopeVerdict.NO_GRANT;
}
/** Deterministic string ordering (UTF-16 code unit, locale-independent). */
export function compareStrings(a, b) {
    return a < b ? -1 : a > b ? 1 : 0;
}
