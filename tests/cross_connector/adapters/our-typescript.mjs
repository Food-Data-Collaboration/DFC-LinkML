#!/usr/bin/env node
// Adapter for the DFC-LinkML TypeScript connector (local dist).
// Subcommands:
//   capabilities            -> JSON classes/predicates map
//   export <scenario.json>  -> JSON-LD (reads scenario from file, writes to stdout)
//   import                  -> JSON-LD re-export (reads JSON-LD from stdin)

import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import {
  Connector,
  FileScopeStore,
  InMemoryScopeStore,
  PlatformScopes,
  SCOPE_ROUTES,
  Scope,
  ScopeAssignment,
  ScopeCatalogue,
  ScopeRouter,
  ScopeStoreError,
  SemanticObject,
} from "../../../typescript-connector/dist/index.js";

const subcommand = process.argv[2];

function readStdin() {
  return new Promise((resolve, reject) => {
    const chunks = [];
    process.stdin.on("data", (c) => chunks.push(c));
    process.stdin.on("end", () => resolve(Buffer.concat(chunks).toString("utf-8")));
    process.stdin.on("error", reject);
  });
}

function capabilities() {
  const classes = {};
  for (const [type, Klass] of SemanticObject.typeRegistry) {
    const probe = new Klass("_:probe");
    classes[type] = probe.getRegisteredPredicates().sort();
  }
  process.stdout.write(JSON.stringify({ name: "our-typescript", classes }, null, 2));
}

const PARAM_MAP = {
  "dfc-b:Order": { orderNumber: "orderNumber", orderedBy: "orderedBy", hasPart: "hasPart" },
  "dfc-b:OrderLine": { name: "name", quantity: "quantity", concerns: "concerns" },
  "dfc-b:SuppliedProduct": { name: "name", description: "description" },
  "dfc-b:Enterprise": { name: "name", description: "description", vatNumber: "vatNumber" },
  "dfc-b:Organization": { name: "name", description: "description", vatNumber: "vatNumber", hasAddress: "hasAddress" },
  "dfc-b:CatalogItem": { sku: "sku", references: "references", offeredThrough: "offeredThrough" },
  "dfc-b:Price": { vatRate: "vatRate" },
  "dfc-b:Offer": { name: "name", hasPrice: "hasPrice" },
  "dfc-b:Address": {
    street: "street",
    city: "city",
    postcode: "postcode",
    region: "region",
    country: "country",
    hasCountry: "hasCountry",
  },
};

function resolveRefs(params) {
  const resolve = (v) => {
    if (Array.isArray(v)) return v.map(resolve);
    if (v && typeof v === "object" && "$ref" in v) return v.$ref;
    return v;
  };
  const out = {};
  for (const [k, v] of Object.entries(params ?? {})) out[k] = resolve(v);
  return out;
}

function exportScenario(path) {
  const spec = JSON.parse(readFileSync(path, "utf-8"));
  const connector = new Connector();
  const instances = spec.objects.map((obj) => {
    const Klass = SemanticObject.typeRegistry.get(obj.type);
    if (!Klass) throw new Error(`Unknown type ${obj.type}`);
    const map = PARAM_MAP[obj.type] ?? {};
    const raw = obj.params ?? {};
    const translated = {};
    for (const [k, v] of Object.entries(raw)) {
      if (k in map) translated[map[k]] = v;
    }
    return new Klass(obj.semanticId, resolveRefs(translated));
  });
  connector.export(...instances)
    .then((json) => process.stdout.write(json))
    .catch((err) => {
      console.error(err);
      process.exit(1);
    });
}

async function importData() {
  const jsonld = JSON.parse(await readStdin());
  const connector = new Connector();
  const objects = connector.import(jsonld);
  const list = Array.isArray(objects) ? objects : [objects];
  const result = await connector.export(...list);
  process.stdout.write(result);
}

function dpmModel(path) {
  const spec = JSON.parse(readFileSync(path, "utf-8"));
  const catalogue = ScopeCatalogue.bundled();
  if (spec.kind === "assignment") {
    const assignment = ScopeAssignment.fromJSON(spec.document, spec.owner, catalogue);
    return {
      kind: "assignment",
      owner: assignment.owner,
      subject: assignment.subject,
      localId: assignment.localId ?? null,
      scopes: assignment.scopes.map((s) => s.notation),
      unknown: assignment.unknown(catalogue).map((s) => s.notation),
      exported: assignment.toJSON(),
    };
  }
  if (spec.kind === "collection") {
    const collection = PlatformScopes.fromJSON(spec.document, spec.owner, catalogue);
    return {
      kind: "collection",
      owner: collection.owner,
      id: collection.id,
      subjects: collection.assignments.map((a) => a.subject),
      assignments: collection.assignments.map((a) => ({
        subject: a.subject,
        localId: a.localId ?? null,
        scopes: a.scopes.map((s) => s.notation),
        unknown: a.unknown(catalogue).map((s) => s.notation),
      })),
      unknown: collection.unknown(catalogue).map((s) => s.notation),
      exported: collection.toJSON(),
    };
  }
  throw new Error(`Unknown DPM fixture kind: ${spec.kind}`);
}

function dpmRoutes(path) {
  const spec = JSON.parse(readFileSync(path, "utf-8"));
  const catalogue = ScopeCatalogue.bundled();
  const router = new ScopeRouter(catalogue);
  return {
    routes: SCOPE_ROUTES.map((route) => ({ ...route })),
    segments: Object.fromEntries(
      catalogue.all().map((scope) => [scope.notation, router.segment(scope)]),
    ),
    verbs: Object.fromEntries(
      catalogue.all().map((scope) => [scope.notation, router.verb(scope)]),
    ),
    scopeFor: (spec.scope_for ?? []).map((item) => ({
      segment: item.segment,
      verb: item.verb,
      notation: router.scopeFor(item.segment, item.verb).notation,
    })),
    paths: (spec.path_cases ?? []).map((item) =>
      item.kind === "platforms"
        ? router.platformsPath(item.owner)
        : router.platformPath(item.owner, item.localId),
    ),
  };
}

function scopeOf(catalogue, notation) {
  const known = catalogue.byNotation(notation);
  return new Scope(notation, known ? known.iri : notation);
}

function storeAssignment(assignment) {
  return {
    owner: assignment.owner,
    subject: assignment.subject,
    localId: assignment.localId ?? null,
    scopes: assignment.scopes.map((s) => s.notation),
    decidedBy: assignment.decidedBy ?? null,
    decidedAt: assignment.decidedAt ?? null,
  };
}

function classifyStoreError(err) {
  if (err instanceof ScopeStoreError) return "store-error";
  if (err instanceof Error && err.message.includes("Cannot store unknown DFC scope")) {
    return "unknown-scope";
  }
  return "invalid-argument";
}

function runStoreSteps(catalogue, makeStore, steps) {
  const transcript = [];
  for (const step of steps) {
    const store = makeStore();
    try {
      switch (step.op) {
        case "put":
          store.put(
            step.owner,
            step.subject,
            (step.scopes ?? []).map((notation) => scopeOf(catalogue, notation)),
            {
              localId: step.localId,
              decidedBy: step.decidedBy,
              decidedAt: step.decidedAt,
            },
          );
          transcript.push({ op: "put", ok: true });
          break;
        case "get": {
          const assignment = store.get(step.owner, step.subject);
          transcript.push({
            op: "get",
            assignment: assignment === null ? null : storeAssignment(assignment),
          });
          break;
        }
        case "list":
          transcript.push({
            op: "list",
            subjects: store.list(step.owner).map((a) => a.subject),
          });
          break;
        case "remove":
          transcript.push({
            op: "remove",
            removed: store.remove(step.owner, step.subject),
          });
          break;
        case "check":
          transcript.push({
            op: "check",
            verdict: store.check(step.owner, step.subject, step.scope),
          });
          break;
        default:
          throw new Error(`Unknown DPM store operation: ${step.op}`);
      }
    } catch (err) {
      transcript.push({ op: step.op, error: classifyStoreError(err) });
    }
  }
  return transcript;
}

function dpmStore(path) {
  const spec = JSON.parse(readFileSync(path, "utf-8"));
  const catalogue = ScopeCatalogue.bundled();
  const memoryStore = new InMemoryScopeStore(catalogue);
  const memory = runStoreSteps(catalogue, () => memoryStore, spec.steps);
  const dir = mkdtempSync(join(tmpdir(), "dfc-dpm-store-"));
  try {
    const file = join(dir, "scopes.json");
    const fileTranscript = runStoreSteps(
      catalogue,
      () => new FileScopeStore(file, catalogue),
      spec.steps,
    );
    return { memory, file: fileTranscript };
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

function writeJson(value) {
  process.stdout.write(JSON.stringify(value));
}

switch (subcommand) {
  case "capabilities":
    capabilities();
    break;
  case "export":
    try {
      exportScenario(process.argv[3]);
    } catch (err) {
      console.error(err);
      process.exit(1);
    }
    break;
  case "import":
    importData().catch((err) => {
      console.error(err);
      process.exit(1);
    });
    break;
  case "dpm-model":
    try {
      writeJson(dpmModel(process.argv[3]));
    } catch (err) {
      console.error(err);
      process.exit(1);
    }
    break;
  case "dpm-routes":
    try {
      writeJson(dpmRoutes(process.argv[3]));
    } catch (err) {
      console.error(err);
      process.exit(1);
    }
    break;
  case "dpm-store":
    try {
      writeJson(dpmStore(process.argv[3]));
    } catch (err) {
      console.error(err);
      process.exit(1);
    }
    break;
  default:
    console.error(
      "usage: our-typescript.mjs {capabilities|export <scenario.json>|import|dpm-model <fixture.json>|dpm-routes <fixture.json>|dpm-store <fixture.json>}",
    );
    process.exit(1);
}
