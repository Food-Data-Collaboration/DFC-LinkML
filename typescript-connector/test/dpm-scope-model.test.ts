import { describe, expect, it } from "vitest";
import {
  DFC_TECHNICAL_NAMESPACE,
  DFC_TECHNICAL_PREFIX,
  HAS_ASSIGNED_SCOPES,
  LOCAL_ID,
  PLATFORMS,
  PLATFORM_TYPE,
  PlatformScopes,
  RDF_LIST,
  Scope,
  ScopeAssignment,
  ScopeCatalogue,
  SCOPE_TERM,
  SCOPE_TYPE,
} from "../src/index.js";
import bundledScope from "../src/taxonomies/scope.js";

/**
 * The DPM scope model.
 *
 * Scope is a coarse API gate (ADR-0009/ADR-0014): an assignment is necessary
 * but never sufficient, and the grant layer that decides individual operations
 * is separate. These tests cover the assignment relation only — what a
 * platform is allowed to ask for — not whether any particular request is
 * authorised.
 *
 * The wire shape is the one `Food-Data-Collaboration/data-sharing-module`
 * reads and writes. Its `dfc-t:` prefix resolves to a GitHub blob URL in the
 * Startinblox context, and `hasAssignedScopes` is undeclared in the published
 * Technical Ontology, so these strings are matched literally.
 */
describe("DPM scope model", () => {
  const catalogue = ScopeCatalogue.bundled();
  const owner = "https://data.example.com/enterprise/e1";
  const subjectId = "https://data.example.com/platform/p1";
  const secondSubjectId = "https://data.example.com/platform/p2";
  const platformsId = "https://data.example.com/enterprises/e1/platforms";

  /**
   * The reference client's payload shape, as it appears on the wire.
   *
   * The surrounding document also carries
   * `"@context": "https://cdn.startinblox.com/owl/context-bis.jsonld"`. The
   * model deliberately does not own that: the context belongs to whatever
   * document the relation is attached to, and the connector's export sets it.
   */
  const wirePlatform = (
    subject: string,
    entries: Record<string, string>[],
    localId?: string,
  ) => {
    const node: Record<string, unknown> = {
      "@id": subject,
      "@type": PLATFORM_TYPE,
    };
    if (localId !== undefined) {
      node[LOCAL_ID] = localId;
    }
    node[HAS_ASSIGNED_SCOPES] = {
      "@type": RDF_LIST,
      "@list": entries,
    };
    return node;
  };

  const readEnterprise = (iri: string) => ({
    "@id": iri,
    [SCOPE_TERM]: "ReadEnterprise",
    "@type": SCOPE_TYPE,
  });

  describe("DfcTerms", () => {
    it("pins the undeclared dfc-t extension strings exactly", () => {
      expect(DFC_TECHNICAL_NAMESPACE).toBe(
        "https://github.com/datafoodconsortium/ontology/blob/master/src/DFC_TechnicalOntology.owl#",
      );
      expect(DFC_TECHNICAL_PREFIX).toBe("dfc-t:");
      expect(HAS_ASSIGNED_SCOPES).toBe("dfc-t:hasAssignedScopes");
      expect(SCOPE_TYPE).toBe("dfc-t:Scope");
      expect(SCOPE_TERM).toBe("dfc-t:scope");
      expect(PLATFORMS).toBe("dfc-t:platforms");
      expect(PLATFORM_TYPE).toBe("dfc-t:Platform");
      expect(LOCAL_ID).toBe("localId");
      expect(RDF_LIST).toBe("rdf:List");
    });
  });

  describe("ScopeCatalogue.bundled()", () => {
    it("derives its notion set from the bundled v2.0.0 taxonomy", () => {
      expect(catalogue.all().map((s) => s.notation).sort()).toEqual([
        "ReadEnterprise",
        "ReadOrders",
        "ReadProducts",
        "WriteEnterprise",
        "WriteOrders",
        "WriteProducts",
      ]);
    });

    it("mints versioned concept IRIs matching the bundled context", () => {
      // Expanding the bundled dfc-s:ReadEnterprise CURIE yields
      // …/taxonomies/v2.0.0/scopes.rdf#ReadEnterprise; the minted IRI must be
      // the same, so it never follows the default branch to a later taxonomy.
      const scope = catalogue.require("ReadEnterprise");
      expect(scope.iri).toBe(
        "http://w3id.org/dfc/taxonomies/v2.0.0/scopes.rdf#ReadEnterprise",
      );
      expect(scope.iri).toBe(`${ScopeCatalogue.IRI_BASE}ReadEnterprise`);
    });

    it("pins IRI_BASE to the bundled taxonomy's dfc-s prefix", () => {
      // One source for the namespace: the bundle's own @context. A taxonomy
      // bump must move both, or this fails.
      expect(ScopeCatalogue.IRI_BASE).toBe(
        (bundledScope["@context"] as Record<string, string>)["dfc-s"],
      );
    });

    it("resolves the legacy unversioned IRI to the same scope", () => {
      // Payloads written before the namespace was pinned carry the bare
      // …/taxonomies/scopes.rdf#… form; it must still resolve.
      const legacy = "http://w3id.org/dfc/taxonomies/scopes.rdf#ReadEnterprise";
      expect(catalogue.byIri(legacy)?.notation).toBe("ReadEnterprise");
      expect(catalogue.byIri(`${ScopeCatalogue.IRI_BASE}ReadEnterprise`)?.notation).toBe(
        "ReadEnterprise",
      );
    });

    it("does not alias a different taxonomy version", () => {
      // A v3 IRI is a different term, never an alias for the v2 one.
      expect(
        catalogue.byIri("http://w3id.org/dfc/taxonomies/v3.0.0/scopes.rdf#ReadEnterprise"),
      ).toBeUndefined();
    });

    it("refuses a notation the taxonomy does not declare", () => {
      expect(() => catalogue.require("ReadEverything")).toThrow(/Unknown DFC scope/);
    });
  });

  describe("ScopeAssignment", () => {
    it("exports the reference client's platform node shape", () => {
      const assignment = new ScopeAssignment(
        owner,
        subjectId,
        [catalogue.require("ReadEnterprise")],
        { localId: "plat-1" },
      );

      expect(assignment.toJSON()).toEqual(
        wirePlatform(
          subjectId,
          [readEnterprise(catalogue.require("ReadEnterprise").iri)],
          "plat-1",
        ),
      );
    });

    it("keeps owner and audit metadata off the wire", () => {
      const assignment = new ScopeAssignment(
        owner,
        subjectId,
        [catalogue.require("ReadEnterprise")],
        {
          localId: "plat-1",
          decidedBy: "https://id.example.com/users/alice",
          decidedAt: "2026-08-29T10:30:00Z",
        },
      );

      expect(assignment.owner).toBe(owner);
      expect(assignment.decidedBy).toBe("https://id.example.com/users/alice");
      expect(assignment.decidedAt).toBe("2026-08-29T10:30:00Z");
      const wire = assignment.toJSON();
      expect(wire).not.toHaveProperty("owner");
      expect(wire).not.toHaveProperty("decidedBy");
      expect(wire).not.toHaveProperty("decidedAt");
    });

    it("survives a construct → export → import → re-export round trip", () => {
      const original = new ScopeAssignment(
        owner,
        subjectId,
        [catalogue.require("ReadEnterprise"), catalogue.require("WriteOrders")],
        { localId: "plat-1" },
      );

      const exported = original.toJSON();
      const imported = ScopeAssignment.fromJSON(exported, owner, catalogue);

      expect(imported.owner).toBe(owner);
      expect(imported.subject).toBe(subjectId);
      expect(imported.localId).toBe("plat-1");
      expect(imported.scopes.map((s) => s.notation)).toEqual([
        "ReadEnterprise",
        "WriteOrders",
      ]);
      // Both halves of scope identity survive: the IRI the UI matches on and
      // the notation that is authoritative.
      expect(imported.scopes[0].iri).toBe(catalogue.require("ReadEnterprise").iri);
      expect(imported.toJSON()).toEqual(exported);
    });

    it("validates decidedAt as an ISO-8601 UTC timestamp", () => {
      expect(
        new ScopeAssignment(owner, subjectId, [], {
          decidedAt: "2026-08-29T10:30:00.123456Z",
        }).decidedAt,
      ).toBe("2026-08-29T10:30:00.123456Z");

      for (const bad of [
        "2026-08-29",
        "2026-08-29T10:30:00+00:00",
        "2026-08-29T10:30:00",
        "2026-02-30T10:30:00Z",
        "2026-13-01T00:00:00Z",
        "2026-01-01T24:00:00Z",
        "2026-01-01T00:00:60Z",
        "not-a-timestamp",
      ]) {
        expect(
          () => new ScopeAssignment(owner, subjectId, [], { decidedAt: bad }),
        ).toThrow(/ISO-8601 UTC timestamp/);
      }
    });

    it("rejects empty metadata strings and invalid owner/subject", () => {
      expect(
        () => new ScopeAssignment(owner, subjectId, [], { localId: "" }),
      ).toThrow(/localId/);
      expect(
        () => new ScopeAssignment(owner, subjectId, [], { decidedBy: "" }),
      ).toThrow(/decidedBy/);
      expect(() => new ScopeAssignment("", subjectId, [])).toThrow(/owner/);
      expect(() => new ScopeAssignment(owner, "", [])).toThrow(/subject/);
      expect(
        () =>
          ScopeAssignment.fromJSON(
            { "@id": subjectId, [`${HAS_ASSIGNED_SCOPES}`]: { "@list": [] } },
            "",
            catalogue,
          ),
      ).toThrow(/owner/);
    });

    it("accepts a bare array and a node-level @list", () => {
      const entry = readEnterprise(catalogue.require("ReadEnterprise").iri);

      const bare = ScopeAssignment.fromJSON(
        { "@id": subjectId, [HAS_ASSIGNED_SCOPES]: [entry] },
        owner,
        catalogue,
      );
      expect(bare.subject).toBe(subjectId);
      expect(bare.has("ReadEnterprise")).toBe(true);

      const nodeLevel = ScopeAssignment.fromJSON(
        { "@id": subjectId, "@list": [entry] },
        owner,
        catalogue,
      );
      expect(nodeLevel.subject).toBe(subjectId);
      expect(nodeLevel.has("ReadEnterprise")).toBe(true);
    });

    it("reads a bare notation literal in the list", () => {
      const assignment = ScopeAssignment.fromJSON(
        {
          "@id": subjectId,
          [HAS_ASSIGNED_SCOPES]: { "@type": RDF_LIST, "@list": ["ReadEnterprise"] },
        },
        owner,
        catalogue,
      );

      expect(assignment.subject).toBe(subjectId);
      expect(assignment.has("ReadEnterprise")).toBe(true);
      expect(assignment.scopes[0].iri).toBe(
        catalogue.require("ReadEnterprise").iri,
      );
    });

    it("resolves a scope element with a missing or empty @id via the catalogue", () => {
      for (const id of [undefined, ""]) {
        const element: Record<string, unknown> = {
          [SCOPE_TERM]: "ReadEnterprise",
          "@type": SCOPE_TYPE,
        };
        if (id !== undefined) {
          element["@id"] = id;
        }
        const assignment = ScopeAssignment.fromJSON(
          {
            "@id": subjectId,
            [HAS_ASSIGNED_SCOPES]: { "@list": [element] },
          },
          owner,
          catalogue,
        );

        expect(assignment.subject).toBe(subjectId);
        expect(assignment.scopes[0].iri).toBe(
          catalogue.require("ReadEnterprise").iri,
        );
      }
    });

    it("keeps a scope it does not recognise, rather than dropping it", () => {
      // Discarding it would be an authorisation decision made invisibly.
      const payload = wirePlatform(subjectId, [
        readEnterprise("http://w3id.org/dfc/taxonomies/scopes.rdf#ReadEnterprise"),
        {
          "@id": "http://w3id.org/dfc/taxonomies/scopes.rdf#ReadEverything",
          "dfc-t:scope": "ReadEverything",
          "@type": "dfc-t:Scope",
        },
      ]);

      const assignment = ScopeAssignment.fromJSON(payload, owner, catalogue);

      expect(assignment.scopes).toHaveLength(2);
      expect(assignment.unknown(catalogue).map((s) => s.notation)).toEqual([
        "ReadEverything",
      ]);
    });

    it("accepts @type arrays carrying dfc-t:Platform", () => {
      const assignment = ScopeAssignment.fromJSON(
        {
          "@id": subjectId,
          "@type": ["other:Thing", PLATFORM_TYPE],
          [HAS_ASSIGNED_SCOPES]: { "@list": [] },
        },
        owner,
        catalogue,
      );
      expect(assignment.subject).toBe(subjectId);
    });

    it("rejects a platform node with no @id, a wrong @type or no list", () => {
      expect(() =>
        ScopeAssignment.fromJSON(
          { [HAS_ASSIGNED_SCOPES]: { "@list": [] } },
          owner,
          catalogue,
        ),
      ).toThrow(/platform @id/);

      expect(() =>
        ScopeAssignment.fromJSON(
          { "@id": "", [HAS_ASSIGNED_SCOPES]: { "@list": [] } },
          owner,
          catalogue,
        ),
      ).toThrow(/platform @id/);

      expect(() =>
        ScopeAssignment.fromJSON(
          {
            "@id": subjectId,
            "@type": SCOPE_TYPE,
            [HAS_ASSIGNED_SCOPES]: { "@list": [] },
          },
          owner,
          catalogue,
        ),
      ).toThrow(/@type/);

      expect(() =>
        ScopeAssignment.fromJSON({ "@id": subjectId }, owner, catalogue),
      ).toThrow(/hasAssignedScopes/);

      expect(() =>
        ScopeAssignment.fromJSON(
          { "@id": subjectId, [HAS_ASSIGNED_SCOPES]: { "@type": RDF_LIST } },
          owner,
          catalogue,
        ),
      ).toThrow(/@list/);

      expect(() =>
        ScopeAssignment.fromJSON([], owner, catalogue),
      ).toThrow(/Not a DPM platform node/);
    });

    it("rejects a non-empty localId that is not a string and malformed scope nodes", () => {
      expect(() =>
        ScopeAssignment.fromJSON(
          { "@id": subjectId, [LOCAL_ID]: 7, [HAS_ASSIGNED_SCOPES]: { "@list": [] } },
          owner,
          catalogue,
        ),
      ).toThrow(/localId/);

      expect(() =>
        ScopeAssignment.fromJSON(
          {
            "@id": subjectId,
            [HAS_ASSIGNED_SCOPES]: { "@list": [{ "@id": "x" }] },
          },
          owner,
          catalogue,
        ),
      ).toThrow(/dfc-t:scope/);
    });

    it("answers by notation, not by IRI", () => {
      const assignment = new ScopeAssignment(owner, subjectId, [
        new Scope("ReadEnterprise", "https://elsewhere.example/scopes#ReadEnterprise"),
      ]);

      expect(assignment.has("ReadEnterprise")).toBe(true);
      expect(assignment.has(catalogue.require("ReadEnterprise"))).toBe(true);
      expect(assignment.has("WriteOrders")).toBe(false);
    });
  });

  describe("PlatformScopes", () => {
    it("exports the collection document shape", () => {
      const read = new ScopeAssignment(owner, subjectId, [
        catalogue.require("ReadEnterprise"),
      ]);
      const write = new ScopeAssignment(owner, secondSubjectId, [
        catalogue.require("WriteOrders"),
      ]);
      const collection = new PlatformScopes(owner, platformsId, [read, write]);

      expect(collection.toJSON()).toEqual({
        "@id": platformsId,
        [PLATFORMS]: {
          "@type": RDF_LIST,
          "@list": [
            wirePlatform(
              subjectId,
              [readEnterprise(catalogue.require("ReadEnterprise").iri)],
            ),
            wirePlatform(secondSubjectId, [
              {
                "@id": catalogue.require("WriteOrders").iri,
                [SCOPE_TERM]: "WriteOrders",
                "@type": SCOPE_TYPE,
              },
            ]),
          ],
        },
      });
    });

    it("round-trips and aggregates unknown scopes", () => {
      const original = new PlatformScopes(owner, platformsId, [
        new ScopeAssignment(owner, subjectId, [catalogue.require("ReadEnterprise")]),
        new ScopeAssignment(owner, secondSubjectId, [
          new Scope("ReadEverything", "http://example.org/scopes#ReadEverything"),
        ]),
      ]);

      const imported = PlatformScopes.fromJSON(
        original.toJSON(),
        owner,
        catalogue,
      );

      expect(imported.owner).toBe(owner);
      expect(imported.id).toBe(platformsId);
      expect(imported.assignments.map((a) => a.subject)).toEqual([
        subjectId,
        secondSubjectId,
      ]);
      expect(imported.unknown(catalogue).map((s) => s.notation)).toEqual([
        "ReadEverything",
      ]);
      expect(imported.toJSON()).toEqual(original.toJSON());
    });

    it("accepts a bare platforms list", () => {
      const imported = PlatformScopes.fromJSON(
        {
          "@id": platformsId,
          [PLATFORMS]: [wirePlatform(subjectId, [])],
        },
        owner,
        catalogue,
      );
      expect(imported.assignments).toHaveLength(1);
      expect(imported.assignments[0].owner).toBe(owner);
    });

    it("rejects mismatched owners and malformed collections", () => {
      expect(
        () =>
          new PlatformScopes(owner, platformsId, [
            new ScopeAssignment(
              "https://data.example.com/enterprise/other",
              subjectId,
              [],
            ),
          ]),
      ).toThrow(/does not match collection owner/);

      expect(() => new PlatformScopes("", platformsId, [])).toThrow(/owner/);
      expect(() => new PlatformScopes(owner, "", [])).toThrow(/id/);

      expect(() =>
        PlatformScopes.fromJSON({ [PLATFORMS]: { "@list": [] } }, owner, catalogue),
      ).toThrow(/collection @id/);

      expect(() =>
        PlatformScopes.fromJSON({ "@id": platformsId }, owner, catalogue),
      ).toThrow(/dfc-t:platforms/);

      expect(() =>
        PlatformScopes.fromJSON(
          {
            "@id": platformsId,
            [PLATFORMS]: { "@type": "wrong:Type", "@list": [] },
          },
          owner,
          catalogue,
        ),
      ).toThrow(/@type/);

      expect(() =>
        PlatformScopes.fromJSON(
          { "@id": platformsId, [PLATFORMS]: { "@type": RDF_LIST } },
          owner,
          catalogue,
        ),
      ).toThrow(/@list/);
    });
  });
});
