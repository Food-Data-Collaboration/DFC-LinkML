/**
 * DPM (Data Permission Module) scope model, routing and storage.
 *
 * These types are hand-written rather than generated: the assignment table is
 * deployment state, not schema, so it does not belong in the LinkML-derived
 * classes. See `docs/concepts/authorization.md`.
 */
export {
  DFC_TECHNICAL_NAMESPACE,
  DFC_TECHNICAL_PREFIX,
  HAS_ASSIGNED_SCOPES,
  LOCAL_ID,
  PLATFORM_TYPE,
  PLATFORMS,
  RDF_LIST,
  SCOPE_TERM,
  SCOPE_TYPE,
} from "./DfcTerms.js";
export { Scope } from "./Scope.js";
export {
  ScopeAssignment,
  type ScopeAssignmentOptions,
} from "./ScopeAssignment.js";
export { ScopeCatalogue } from "./ScopeCatalogue.js";
export { PlatformScopes } from "./PlatformScopes.js";
export { ScopeRouter, SCOPE_ROUTES, type ScopeRoute } from "./ScopeRouter.js";
export { ScopeStoreError, ScopeVerdict, type ScopeStore } from "./ScopeStore.js";
export { InMemoryScopeStore } from "./InMemoryScopeStore.js";
export {
  FileScopeStore,
  FILE_SCOPE_STORE_VERSION,
} from "./FileScopeStore.js";
