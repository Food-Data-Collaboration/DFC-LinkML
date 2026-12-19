import { describe, expect, it } from "vitest";
import {
  SCOPE_ROUTES,
  Scope,
  ScopeCatalogue,
  ScopeRouter,
} from "../src/index.js";

/**
 * Scope-derived API routing.
 *
 * The taxonomy supplies the scope set; this table supplies which endpoint each
 * scope guards. The two are bound at startup: a shipped scope with no route or
 * a route naming an unknown scope must fail loudly, never silently.
 */
describe("ScopeRouter", () => {
  const catalogue = ScopeCatalogue.bundled();
  const router = new ScopeRouter(catalogue);

  it("pins the explicit route table keyed on skos:notation", () => {
    expect(SCOPE_ROUTES).toEqual([
      { notation: "ReadEnterprise", segment: "enterprises", verb: "GET" },
      { notation: "WriteEnterprise", segment: "enterprises", verb: "PUT" },
      { notation: "ReadProducts", segment: "products", verb: "GET" },
      { notation: "WriteProducts", segment: "products", verb: "PUT" },
      { notation: "ReadOrders", segment: "orders", verb: "GET" },
      { notation: "WriteOrders", segment: "orders", verb: "PUT" },
    ]);
  });

  it("maps every shipped scope to its segment and verb", () => {
    const segments = Object.fromEntries(
      catalogue.all().map((scope) => [scope.notation, router.segment(scope)]),
    );
    const verbs = Object.fromEntries(
      catalogue.all().map((scope) => [scope.notation, router.verb(scope)]),
    );
    expect(segments).toEqual({
      ReadEnterprise: "enterprises",
      WriteEnterprise: "enterprises",
      ReadProducts: "products",
      WriteProducts: "products",
      ReadOrders: "orders",
      WriteOrders: "orders",
    });
    expect(verbs).toEqual({
      ReadEnterprise: "GET",
      WriteEnterprise: "PUT",
      ReadProducts: "GET",
      WriteProducts: "PUT",
      ReadOrders: "GET",
      WriteOrders: "PUT",
    });
    // Scope instances and bare notations answer the same.
    expect(router.segment(catalogue.require("ReadOrders"))).toBe("orders");
    expect(router.verb("WriteProducts")).toBe("PUT");
  });

  it("maps a segment and verb back to its scope", () => {
    for (const route of SCOPE_ROUTES) {
      expect(router.scopeFor(route.segment, route.verb).notation).toBe(
        route.notation,
      );
    }
    // HTTP verbs are case-insensitive.
    expect(router.scopeFor("enterprises", "get").notation).toBe("ReadEnterprise");
    expect(router.scopeFor("enterprises", "put").notation).toBe("WriteEnterprise");
  });

  it("fails loudly for unknown scopes, segments and verbs", () => {
    expect(() => router.segment("ReadEverything")).toThrow(/Unknown DFC scope/);
    expect(() => router.verb(new Scope("ReadEverything", "x"))).toThrow(
      /Unknown DFC scope/,
    );
    expect(() => router.scopeFor("unknown", "GET")).toThrow(
      /No DFC scope routes GET \/unknown/,
    );
    expect(() => router.scopeFor("enterprises", "POST")).toThrow(
      /Unsupported HTTP verb/,
    );
  });

  it("fails startup validation when the catalogue and table disagree", () => {
    const extra = new ScopeCatalogue([
      ...catalogue.all(),
      new Scope("ReadEverything", "http://example.org/scopes#ReadEverything"),
    ]);
    expect(() => new ScopeRouter(extra)).toThrow(
      /route table does not match the scope catalogue.*no route for shipped scopes: ReadEverything/,
    );

    const subset = new ScopeCatalogue(catalogue.all().slice(1));
    expect(() => new ScopeRouter(subset)).toThrow(
      /route table does not match the scope catalogue.*routes naming unknown scopes: ReadEnterprise/,
    );
  });

  it("builds DPM paths with percent-encoded segments", () => {
    expect(router.platformsPath("ent_1")).toBe("/enterprises/ent_1/platforms");
    expect(router.platformPath("ent_1", "plat-1")).toBe(
      "/enterprises/ent_1/platforms/plat-1",
    );

    // Unreserved characters survive (A-Z a-z 0-9 - . _ ~); everything else,
    // including the separators, is percent-encoded as UTF-8 bytes.
    expect(router.platformsPath("a b/c?d#e%f")).toBe(
      "/enterprises/a%20b%2Fc%3Fd%23e%25f/platforms",
    );
    expect(router.platformPath("org/1", "id with space")).toBe(
      "/enterprises/org%2F1/platforms/id%20with%20space",
    );
    expect(router.platformPath("entrée", "plat~1")).toBe(
      "/enterprises/entr%C3%A9e/platforms/plat~1",
    );
    expect(router.platformsPath("a!b'c(d)e*f")).toBe(
      "/enterprises/a%21b%27c%28d%29e%2Af/platforms",
    );
    expect(router.platformPath("e1", "a…é")).toBe(
      "/enterprises/e1/platforms/a%E2%80%A6%C3%A9",
    );
  });

  it("rejects empty owner and localId", () => {
    expect(() => router.platformsPath("")).toThrow(/owner/);
    expect(() => router.platformPath("e1", "")).toThrow(/localId/);
  });
});
