"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const {test} = require("node:test");

function storefront(response, request) {
  const elements = new Map();
  const context = vm.createContext({
    document: {
      querySelector(selector) {
        if (!elements.has(selector)) elements.set(selector, {hidden: true, textContent: "", addEventListener() {}});
        return elements.get(selector);
      },
      querySelectorAll: () => [],
      createElement: () => ({dataset: {}, addEventListener() {}}),
    },
    fetch: async (url, options) => {
      if (url === "/api/bootstrap") return new Promise(() => {});
      if (request) return request(url, options);
      assert.equal(url, "/.auth/me");
      assert.equal(options.credentials, "same-origin");
      assert.equal(options.cache, "no-store");
      return response;
    },
    setInterval() {},
    Intl, URLSearchParams,
  });
  context.document.querySelector("#scenarios").append = () => {};
  vm.runInContext(fs.readFileSync(path.join(__dirname, "../web/app.js"), "utf8"), context);
  return {elements, context, discover: () => vm.runInContext("discoverSignIn()", context)};
}

test("EasyAuth identity shows a safely rendered name and Sign out, even without a stored token", async () => {
  const fixture = storefront({ok: true, status: 200, json: async () => [
    {provider_name: "aad", user_claims: [{typ: "name", val: "<b>Shopper</b>"}]},
  ]});
  await fixture.discover();
  assert.equal(fixture.elements.get("#signin").hidden, true);
  assert.equal(fixture.elements.get("#signout").hidden, false);
  assert.equal(fixture.elements.get("#signed-in-user").textContent, "<b>Shopper</b>");
  assert.equal(vm.runInContext("state.token", fixture.context), null);
});

test("Anonymous discovery clears old token and name and restores Sign in", async () => {
  for (const response of [{ok: false, status: 401}, {ok: true, status: 200, json: async () => []}]) {
    const fixture = storefront(response);
    vm.runInContext("state.token = 'previous-token'", fixture.context);
    await fixture.discover();
    assert.equal(fixture.elements.get("#signin").hidden, false);
    assert.equal(fixture.elements.get("#signout").hidden, true);
    assert.equal(fixture.elements.get("#signed-in-user").hidden, true);
    assert.equal(fixture.elements.get("#signed-in-user").textContent, "");
    assert.equal(vm.runInContext("state.token", fixture.context), null);
  }
});

test("Discovery errors remain explicit rather than pretending the customer is signed out", async () => {
  const fixture = storefront({ok: false, status: 503});
  await assert.rejects(fixture.discover(), /503/);
});

test("401 refreshes EasyAuth and retries once with the new token and identical checkout payload", async () => {
  const calls = [];
  const fixture = storefront(null, async (url, options) => {
    calls.push({url, options});
    if (url === "/.auth/refresh") return {ok: true, status: 200};
    if (url === "/.auth/me") return {ok: true, status: 200, json: async () => [{provider_name: "aad", id_token: "fresh-token"}]};
    return calls.length === 1 ? {ok: false, status: 401} : {ok: true, status: 200, json: async () => ({saved: true})};
  });
  vm.runInContext("state.bootstrap.azure_profile = true; state.token = 'expired-token'", fixture.context);
  const result = await vm.runInContext("api('/api/checkout', {key: 'same-idempotency-key', items: []}, {'X-Test': 'preserve'})", fixture.context);
  assert.equal(result.saved, true);
  assert.deepEqual(calls.map(call => call.url), ["/api/checkout", "/.auth/refresh", "/.auth/me", "/api/checkout"]);
  assert.equal(calls[0].options.headers.Authorization, "Bearer expired-token");
  assert.equal(calls[3].options.headers.Authorization, "Bearer fresh-token");
  assert.equal(calls[0].options.body, calls[3].options.body);
  assert.equal(calls[3].options.headers["X-Test"], "preserve");
  assert.equal(calls[1].options.credentials, "same-origin");
  assert.equal(calls[2].options.cache, "no-store");
});

test("Failed refresh, missing token and failed retry explicitly expire the session without looping", async () => {
  for (const failure of ["refresh", "discovery", "missing-token", "retry401", "retry503", "retry-network"]) {
    const calls = [];
    const fixture = storefront(null, async (url) => {
      calls.push(url);
      if (url === "/.auth/refresh") return {ok: failure !== "refresh", status: failure === "refresh" ? 401 : 200};
      if (url === "/.auth/me") return {ok: failure !== "discovery", status: failure === "discovery" ? 503 : 200,
        json: async () => failure === "missing-token" ? [] : [{provider_name: "aad", id_token: "fresh-token"}]};
      if (calls.filter(path => path === "/api/history").length === 2) {
        if (failure === "retry-network") throw new Error("Connection interrupted");
        return {ok: false, status: failure === "retry503" ? 503 : 401};
      }
      return {ok: false, status: 401};
    });
    vm.runInContext("state.bootstrap.azure_profile = true; state.token = 'expired-token'", fixture.context);
    await assert.rejects(vm.runInContext("api('/api/history')", fixture.context), /Session expired, sign in again/);
    assert.equal(calls.filter(url => url === "/.auth/refresh").length, 1);
    assert.equal(calls.filter(url => url === "/api/history").length, failure.startsWith("retry") ? 2 : 1);
    assert.equal(vm.runInContext("state.token", fixture.context), null);
    assert.equal(fixture.elements.get("#notice").textContent, "Session expired, sign in again.");
  }
});

test("Concurrent expired requests share one refresh and each retry only once", async () => {
  let refreshes = 0, discoveries = 0;
  const fixture = storefront(null, async (url, options) => {
    if (url === "/.auth/refresh") {refreshes++; return {ok: true, status: 200};}
    if (url === "/.auth/me") {discoveries++; return {ok: true, status: 200, json: async () => [{provider_name: "aad", id_token: "fresh-token"}]};}
    return options.headers.Authorization === "Bearer expired-token" ? {ok: false, status: 401} :
      {ok: true, status: 200, json: async () => ({loaded: true})};
  });
  vm.runInContext("state.bootstrap.azure_profile = true; state.token = 'expired-token'", fixture.context);
  await vm.runInContext("Promise.all([api('/api/history'), api('/api/orders')])", fixture.context);
  assert.equal(refreshes, 1);
  assert.equal(discoveries, 1);
});

test("Non401 API errors do not refresh or retry", async () => {
  for (const status of [403, 500, "network"]) {
    const calls = [];
    const fixture = storefront(null, async url => {
      calls.push(url);
      if (status === "network") throw new Error("Connection interrupted");
      return {ok: false, status, json: async () => ({message: "API failed"})};
    });
    vm.runInContext("state.bootstrap.azure_profile = true", fixture.context);
    await assert.rejects(vm.runInContext("api('/api/history')", fixture.context), /API failed|Connection interrupted/);
    assert.deepEqual(calls, ["/api/history"]);
  }
});

test("Storefront copy removes lab wording without implying real charges", () => {
  const html = fs.readFileSync(path.join(__dirname, "../web/index.html"), "utf8");
  assert.doesNotMatch(html, /\b(mock|synthetic|demo)\b/i);
  assert.match(html, /No charge will be made/);
  assert.match(html, /No charges, shipments or emails are sent/);
});

test("Generated catalog labels are presentation-only and unrelated product names are unchanged", () => {
  const fixture = storefront({});
  vm.runInContext("state.products = [{id: 'SEED-57218778-P00000001', name: 'Synthetic Electronics item 00000001', description: 'Synthetic backup/DR catalog fixture. abc'}]", fixture.context);
  assert.equal(vm.runInContext("catalogLabel(state.products[0].id, state.products[0].name)", fixture.context), "Electronics item 00000001");
  assert.equal(vm.runInContext("catalogLabel(state.products[0].id, state.products[0].description)", fixture.context), "Catalog item. abc");
  assert.equal(vm.runInContext("state.products[0].name", fixture.context), "Synthetic Electronics item 00000001");
  assert.equal(vm.runInContext("catalogLabel('other-product', 'Synthetic leather bag')", fixture.context), "Synthetic leather bag");
});
