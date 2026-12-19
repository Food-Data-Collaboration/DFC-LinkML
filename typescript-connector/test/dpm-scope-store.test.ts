import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import {
  FILE_SCOPE_STORE_VERSION,
  FileScopeStore,
  InMemoryScopeStore,
  Scope,
  ScopeAssignment,
  ScopeCatalogue,
  ScopeStore,
  ScopeStoreError,
  ScopeVerdict,
} from "../src/index.js";

/**
 * The scope store gate.
 *
 * The verdict is a coarse gate and has three outcomes only: `allowed`,
 * `no-grant` and `unknown-scope`. Backend failures throw `ScopeStoreError`
 * instead of returning a verdict so an outage can never masquerade as "no
 * grant" (or, worse, become permissive).
 */
describe("DPM scope stores", () => {
  const catalogue = ScopeCatalogue.bundled();
  const owner = "https://data.example.com/enterprise/e1";
  const otherOwner = "https://data.example.com/enterprise/e2";
  const subject = "https://data.example.com/platform/p1";
  const otherSubject = "https://data.example.com/platform/p2";

  const tempDirs: string[] = [];
  const tempDir = (): string => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "dfc-scope-store-"));
    tempDirs.push(dir);
    return dir;
  };

  afterEach(() => {
    for (const dir of tempDirs.splice(0)) {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });

  const storeFactories: [string, () => ScopeStore][] = [
    ["InMemoryScopeStore", () => new InMemoryScopeStore(catalogue)],
    [
      "FileScopeStore",
      () => new FileScopeStore(path.join(tempDir(), "scopes.json"), catalogue),
    ],
  ];

  for (const [name, factory] of storeFactories) {
    describe(name, () => {
      it("returns no-grant and unknown-scope correctly on an empty store", () => {
        const store = factory();
        expect(store.check(owner, subject, "ReadEnterprise")).toBe(
          ScopeVerdict.NO_GRANT,
        );
        expect(store.check(owner, subject, "ReadEverything")).toBe(
          ScopeVerdict.UNKNOWN_SCOPE,
        );
        expect(store.get(owner, subject)).toBeNull();
        expect(store.list(owner)).toEqual([]);
        expect(store.remove(owner, subject)).toBe(false);
      });

      it("stores, reads and checks an assignment", () => {
        const store = factory();
        store.put(
          owner,
          subject,
          [
            catalogue.require("ReadEnterprise"),
            new Scope(
              "WriteOrders",
              "https://elsewhere.example/scopes#WriteOrders",
            ),
          ],
          {
            localId: "plat-1",
            decidedBy: "https://id.example.com/users/alice",
            decidedAt: "2026-08-29T10:30:00Z",
          },
        );

        const stored = store.get(owner, subject);
        expect(stored).not.toBeNull();
        expect(stored?.owner).toBe(owner);
        expect(stored?.subject).toBe(subject);
        expect(stored?.localId).toBe("plat-1");
        expect(stored?.decidedBy).toBe("https://id.example.com/users/alice");
        expect(stored?.decidedAt).toBe("2026-08-29T10:30:00Z");
        expect(stored?.scopes.map((s) => s.notation)).toEqual([
          "ReadEnterprise",
          "WriteOrders",
        ]);
        // The stored IRI is canonicalised from the catalogue for the notation.
        expect(stored?.scopes[1].iri).toBe(catalogue.require("WriteOrders").iri);

        expect(store.check(owner, subject, "ReadEnterprise")).toBe(
          ScopeVerdict.ALLOWED,
        );
        expect(store.check(owner, subject, catalogue.require("WriteOrders"))).toBe(
          ScopeVerdict.ALLOWED,
        );
        expect(store.check(owner, subject, "ReadOrders")).toBe(
          ScopeVerdict.NO_GRANT,
        );
        expect(store.check(owner, subject, "ReadEverything")).toBe(
          ScopeVerdict.UNKNOWN_SCOPE,
        );
        expect(store.check(owner, otherSubject, "ReadEnterprise")).toBe(
          ScopeVerdict.NO_GRANT,
        );
        expect(store.check(otherOwner, subject, "ReadEnterprise")).toBe(
          ScopeVerdict.NO_GRANT,
        );
      });

      it("replaces the assignment for the same (owner, subject)", () => {
        const store = factory();
        store.put(owner, subject, [catalogue.require("ReadEnterprise")]);
        store.put(owner, subject, [catalogue.require("WriteProducts")]);

        expect(store.list(owner)).toHaveLength(1);
        expect(store.check(owner, subject, "ReadEnterprise")).toBe(
          ScopeVerdict.NO_GRANT,
        );
        expect(store.check(owner, subject, "WriteProducts")).toBe(
          ScopeVerdict.ALLOWED,
        );
      });

      it("accepts an empty scope list as an explicit revocation", () => {
        const store = factory();
        store.put(owner, subject, [catalogue.require("ReadEnterprise")]);
        store.put(owner, subject, []);

        expect(store.get(owner, subject)?.scopes).toEqual([]);
        expect(store.check(owner, subject, "ReadEnterprise")).toBe(
          ScopeVerdict.NO_GRANT,
        );
      });

      it("lists owners separately, ordered by subject", () => {
        const store = factory();
        store.put(owner, otherSubject, [catalogue.require("ReadOrders")]);
        store.put(owner, subject, [catalogue.require("ReadOrders")]);
        store.put(otherOwner, subject, [catalogue.require("WriteOrders")]);

        expect(store.list(owner).map((a) => a.subject)).toEqual([
          subject,
          otherSubject,
        ].sort());
        expect(store.list(otherOwner).map((a) => a.subject)).toEqual([subject]);
        expect(store.list("https://data.example.com/enterprise/none")).toEqual([]);
      });

      it("removes an assignment", () => {
        const store = factory();
        store.put(owner, subject, [catalogue.require("ReadOrders")]);
        expect(store.remove(owner, subject)).toBe(true);
        expect(store.remove(owner, subject)).toBe(false);
        expect(store.get(owner, subject)).toBeNull();
        expect(store.check(owner, subject, "ReadOrders")).toBe(
          ScopeVerdict.NO_GRANT,
        );
      });

      it("rejects unknown scopes and malformed arguments on put", () => {
        const store = factory();
        expect(() =>
          store.put(owner, subject, [new Scope("ReadEverything", "x")]),
        ).toThrow(/Cannot store unknown DFC scope "ReadEverything"/);
        expect(store.get(owner, subject)).toBeNull();
        expect(() => store.put("", subject, [])).toThrow(/owner/);
        expect(() => store.put(owner, "", [])).toThrow(/subject/);
        expect(() =>
          store.put(owner, subject, [], { decidedAt: "2024-02-30T00:00:00Z" }),
        ).toThrow(/ISO-8601 UTC timestamp/);
        expect(() => store.get(owner, "")).toThrow(/subject/);
        expect(() => store.list("")).toThrow(/owner/);
      });
    });
  }

  describe("FileScopeStore persistence and fail-closed loading", () => {
    it("persists across instances in a deterministic envelope", () => {
      const file = path.join(tempDir(), "scopes.json");
      const first = new FileScopeStore(file, catalogue);
      first.put(owner, subject, [catalogue.require("ReadEnterprise")], {
        localId: "plat-1",
        decidedBy: "https://id.example.com/users/alice",
        decidedAt: "2026-08-29T10:30:00Z",
      });
      first.put(owner, otherSubject, [catalogue.require("WriteOrders")]);

      const raw = JSON.parse(fs.readFileSync(file, "utf8"));
      expect(raw).toEqual({
        version: FILE_SCOPE_STORE_VERSION,
        assignments: [
          {
            owner,
            subject,
            localId: "plat-1",
            scopes: ["ReadEnterprise"],
            decidedBy: "https://id.example.com/users/alice",
            decidedAt: "2026-08-29T10:30:00Z",
          },
          {
            owner,
            subject: otherSubject,
            scopes: ["WriteOrders"],
          },
        ].sort((a, b) => (a.subject < b.subject ? -1 : 1)),
      });

      const reopened = new FileScopeStore(file, catalogue);
      expect(reopened.check(owner, subject, "ReadEnterprise")).toBe(
        ScopeVerdict.ALLOWED,
      );
      expect(reopened.get(owner, subject)?.decidedBy).toBe(
        "https://id.example.com/users/alice",
      );
      expect(reopened.get(owner, otherSubject)?.localId).toBeUndefined();
    });

    it("treats a missing file as an empty store", () => {
      const store = new FileScopeStore(
        path.join(tempDir(), "does-not-exist.json"),
        catalogue,
      );
      expect(store.list(owner)).toEqual([]);
      expect(store.get(owner, subject)).toBeNull();
      expect(store.check(owner, subject, "ReadEnterprise")).toBe(
        ScopeVerdict.NO_GRANT,
      );
    });

    it("fails closed with ScopeStoreError on invalid JSON", () => {
      const file = path.join(tempDir(), "scopes.json");
      fs.writeFileSync(file, "{not json");
      const store = new FileScopeStore(file, catalogue);
      expect(() => store.check(owner, subject, "ReadEnterprise")).toThrow(
        ScopeStoreError,
      );
      expect(() => store.get(owner, subject)).toThrow(ScopeStoreError);
      expect(() => store.list(owner)).toThrow(ScopeStoreError);
      expect(() => store.put(owner, subject, [])).toThrow(ScopeStoreError);
    });

    it("fails closed on unsupported formats and malformed entries", () => {
      const cases: [string, unknown][] = [
        ["not an object", []],
        ["unsupported version", { version: 2, assignments: [] }],
        ["assignments not array", { version: 1, assignments: {} }],
        [
          "assignment not object",
          { version: 1, assignments: ["nope"] },
        ],
        [
          "missing owner",
          {
            version: 1,
            assignments: [{ subject, scopes: ["ReadEnterprise"] }],
          },
        ],
        [
          "missing subject",
          { version: 1, assignments: [{ owner, scopes: ["ReadEnterprise"] }] },
        ],
        [
          "scopes not array",
          {
            version: 1,
            assignments: [{ owner, subject, scopes: "ReadEnterprise" }],
          },
        ],
        [
          "unknown scope",
          {
            version: 1,
            assignments: [{ owner, subject, scopes: ["ReadEverything"] }],
          },
        ],
        [
          "invalid decidedAt",
          {
            version: 1,
            assignments: [
              {
                owner,
                subject,
                scopes: [],
                decidedAt: "2026-02-30T00:00:00Z",
              },
            ],
          },
        ],
        [
          "duplicate assignment",
          {
            version: 1,
            assignments: [
              { owner, subject, scopes: [] },
              { owner, subject, scopes: ["ReadOrders"] },
            ],
          },
        ],
      ];

      for (const [label, doc] of cases) {
        const file = path.join(tempDir(), "scopes.json");
        fs.writeFileSync(file, JSON.stringify(doc));
        const store = new FileScopeStore(file, catalogue);
        expect(() => store.check(owner, subject, "ReadEnterprise"), label).toThrow(
          ScopeStoreError,
        );
      }
    });

    it("fails closed when the path cannot be read or written", () => {
      const dir = tempDir();
      const store = new FileScopeStore(dir, catalogue);
      expect(() => store.check(owner, subject, "ReadEnterprise")).toThrow(
        ScopeStoreError,
      );
      expect(() => store.put(owner, subject, [])).toThrow(ScopeStoreError);
    });
  });

  it("exposes the three verdict strings", () => {
    expect(ScopeVerdict.ALLOWED).toBe("allowed");
    expect(ScopeVerdict.NO_GRANT).toBe("no-grant");
    expect(ScopeVerdict.UNKNOWN_SCOPE).toBe("unknown-scope");
  });
});
