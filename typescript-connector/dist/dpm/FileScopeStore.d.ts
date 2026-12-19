import { Scope } from "./Scope.js";
import { ScopeAssignment, ScopeAssignmentOptions } from "./ScopeAssignment.js";
import { ScopeCatalogue } from "./ScopeCatalogue.js";
import { ScopeStore, ScopeVerdict } from "./ScopeStore.js";
/** Envelope format version for {@link FileScopeStore} files. */
export declare const FILE_SCOPE_STORE_VERSION = 1;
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
export declare class FileScopeStore implements ScopeStore {
    private readonly filePath;
    private readonly catalogue;
    /**
     * @param filePath Path to the store file. Need not exist yet.
     * @param catalogue Catalogue used for validation and scope resolution.
     */
    constructor(filePath: string, catalogue?: ScopeCatalogue);
    put(owner: string, subject: string, scopes: Scope[], options?: ScopeAssignmentOptions): void;
    get(owner: string, subject: string): ScopeAssignment | null;
    list(owner: string): ScopeAssignment[];
    remove(owner: string, subject: string): boolean;
    check(owner: string, subject: string, scope: Scope | string): ScopeVerdict;
    private static key;
    private malformed;
    private loadMap;
    private readOptionalString;
    private writeAll;
}
