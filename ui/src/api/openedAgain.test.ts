// @vitest-environment happy-dom
/**
 * The operator's address opened in a tab that shows the page already: only the fragment differs,
 * so nothing loads, and the page must still take the token and clear it from the address.
 */
import { afterEach, beforeAll, describe, expect, it } from "vitest";

import { actToken, forgetToken, takeTokenWhenOpenedAgain } from "./client";

const changed = (from: string, to: string) => {
  window.history.replaceState(null, "", `/${to}`);
  const event = new Event("hashchange");
  Object.defineProperty(event, "oldURL", { value: `http://localhost/${from}` });
  window.dispatchEvent(event);
};

beforeAll(() => {
  takeTokenWhenOpenedAgain();
});
afterEach(() => {
  forgetToken();
});

describe("the operator's address, opened again in an open tab", () => {
  it("gives the page its token, clears it from the address, and keeps the view", () => {
    changed("#/run/queue?run=a", "#act=secret");
    expect(actToken()).toBe("secret");
    expect(window.location.href).not.toContain("secret");
    expect(window.location.hash).toBe("#/run/queue?run=a");
  });

  it("goes to the first view from a page with none, and never puts an old token back", () => {
    changed("", "#act=secret");
    expect(window.location.hash).toBe("");
    changed("#act=older", "#act=secret");
    expect(window.location.href).not.toContain("act=");
  });

  it("any other change of view leaves the token and the address alone", () => {
    changed("", "#act=secret");
    changed("#/run/queue", "#/run/timeline");
    expect(actToken()).toBe("secret");
    expect(window.location.hash).toBe("#/run/timeline");
  });
});
