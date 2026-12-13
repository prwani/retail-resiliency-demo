"use strict";
const $ = (selector) => document.querySelector(selector);
const state = {products: [], knownProducts: new Map(), cart: [], filter: "All", bootstrap: {}, checkout: null, order: null, token: null, nextAfter: null, catalogRequest: 0};
const money = (cents) => new Intl.NumberFormat("en-US", {style: "currency", currency: "USD"}).format(cents / 100);
function catalogLabel(id, text) {
  if (!/^SEED-[0-9a-f]{8}-P\d{8}$/.test(id)) return text;
  return text.replace(/^Synthetic /, "").replace(/^backup\/DR catalog fixture\. /, "Catalog item. ");
}
const node = (tag, text, className) => {const e = document.createElement(tag); if (text !== undefined) e.textContent = text; if (className) e.className = className; return e;};
function notice(text) {$("#notice").textContent = text; $("#notice").hidden = !text;}
function step(name, text, status) {const e = $(`#step-${name}`); e.textContent = text; e.className = status || "";}
let sessionRefresh = null;
function sessionExpired() {
  state.token = null;
  notice("Session expired, sign in again.");
  return new Error("Session expired, sign in again.");
}
async function refreshSession(expiredToken) {
  if (state.token && state.token !== expiredToken) return;
  if (!sessionRefresh) {
    sessionRefresh = (async () => {
      const response = await fetch("/.auth/refresh", {credentials: "same-origin", cache: "no-store"});
      if (!response.ok) throw sessionExpired();
      await discoverSignIn();
      if (!state.token) throw sessionExpired();
    })().catch(() => {throw sessionExpired();}).finally(() => {sessionRefresh = null;});
  }
  await sessionRefresh;
}
async function api(path, body, extraHeaders = {}) {
  const payload = body === undefined ? undefined : JSON.stringify(body);
  const request = () => {
    const headers = {...extraHeaders};
    if (state.token) headers.Authorization = `Bearer ${state.token}`;
    if (state.csrf) headers["X-CSRF-Token"] = state.csrf;
    if (body !== undefined) headers["Content-Type"] = "application/json";
    return fetch(path, {method: body === undefined ? "GET" : "POST", headers, body: payload});
  };
  const expiredToken = state.token;
  let response = await request();
  if (response.status === 401 && state.bootstrap.auth_mode === "local") {
    state.csrf = null;
    showLogin();
    throw new Error("Sign in to continue.");
  }
  if (response.status === 401 && state.bootstrap.azure_profile) {
    await refreshSession(expiredToken);
    try {response = await request();} catch {throw sessionExpired();}
    if (!response.ok) throw sessionExpired();
  }
  const value = await response.json();
  if (!response.ok) throw new Error(value.message || `Request failed (${response.status})`);
  return value;
}
const paths = {
  headphones: '<path d="M30 70V53a34 34 0 0 1 68 0v17M39 62V51a25 25 0 0 1 50 0v11"/><rect x="22" y="58" width="22" height="43" rx="9"/><rect x="84" y="58" width="22" height="43" rx="9"/>',
  backpack: '<path d="M49 29V21h30v8"/><rect x="30" y="28" width="68" height="82" rx="18"/><path d="M34 61h60M42 37v11M86 37v11"/><rect x="42" y="73" width="44" height="24" rx="6"/><path d="M58 54h12"/>',
  speaker: '<rect x="32" y="20" width="64" height="91" rx="20"/><circle cx="64" cy="73" r="23"/><circle cx="64" cy="73" r="14"/><circle cx="64" cy="35" r="4"/><path d="M50 110v5m28-5v5"/>',
  bottle: '<path d="M49 25V14h30v11M46 34h36l4 14v56q0 11-11 11H53q-11 0-11-11V48z"/><path d="M46 34v-9h36v9M43 69h42"/>',
  lamp: '<path d="M31 108h67M65 108V62l24-27M50 63h30L67 30z"/><path d="M61 29l8-6 28 24-7 9M65 108V83"/><ellipse cx="64" cy="112" rx="35" ry="5"/>',
  keyboard: '<rect x="9" y="36" width="110" height="64" rx="8"/><path d="M19 48h90M19 61h90M19 74h90M37 87h54M26 44v34M40 44v34M54 44v34M68 44v34M82 44v34M96 44v34"/><path d="M65 35V17h20"/>'
};
function art(sku) {const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"); svg.setAttribute("viewBox", "0 0 128 128"); svg.setAttribute("aria-hidden", "true"); svg.innerHTML = paths[sku] || paths.bottle; return svg;}
function renderProducts() {
  const items = state.products.filter(p => state.filter === "All" || p.category === state.filter);
  const root = $("#products"); root.replaceChildren();
  $("#product-count").textContent = `(${items.length}${state.nextAfter ? "+" : ""})`;
  $("#products-more").hidden = !state.nextAfter;
  for (const p of items) {
    const card = node("article", undefined, "product");
    const image = node("div", undefined, "product-art"); image.append(art(p.art), node("span", `${p.stock} available`, "stock"));
    const bottom = node("div", undefined, "product-bottom");
    const add = node("button", "+", "add-button"); add.setAttribute("aria-label", `Add ${catalogLabel(p.id, p.name)} to bag`); add.disabled = !p.stock;
    add.addEventListener("click", () => changeCart(p.id, 1));
    bottom.append(node("span", money(p.price_cents), "price"), add);
    card.append(image, node("div", p.category, "product-category"), node("h3", catalogLabel(p.id, p.name)), node("p", catalogLabel(p.id, p.description)), bottom); root.append(card);
  }
}
async function loadProducts(append = false) {
  const requestId = ++state.catalogRequest;
  $("#products-more").disabled = true;
  try {
    const parameters = new URLSearchParams();
    if (append && state.nextAfter) parameters.set("after", state.nextAfter);
    if (state.filter !== "All") parameters.set("category", state.filter);
    const result = await api("/api/products?" + parameters);
    if (requestId !== state.catalogRequest) return;
    state.products = append ? [...state.products, ...result.products] : result.products;
    for (const product of result.products) state.knownProducts.set(product.id, product);
    state.nextAfter = result.next_after; renderProducts(); step("catalog", "Loaded", "done");
  }
  catch (error) {if (requestId === state.catalogRequest) {$("#products").replaceChildren(node("p", error.message, "empty")); step("catalog", "Unavailable", "failed");}}
  finally {if (requestId === state.catalogRequest) $("#products-more").disabled = false;}
}
let cartQueue = Promise.resolve();
function changeCart(id, delta) {cartQueue = cartQueue.then(() => updateCart(id, delta)); return cartQueue;}
async function updateCart(id, delta) {
  if (state.checkout) {notice("Retry the saved checkout before changing your bag; its payment outcome may be pending."); return;}
  const items = state.cart.map(item => ({...item}));
  const existing = items.find(item => item.id === id);
  if (existing) existing.quantity += delta; else if (delta > 0) items.push({id, quantity: delta});
  const next = items.filter(item => item.quantity > 0);
  if (next.some(item => item.quantity > 10)) {notice("Choose at most 10 of each product."); return;}
  try {state.cart = (await api("/api/cart", {items: next})).items; state.checkout = null; renderCart(); notice(""); step("cart", "Saved / 30m TTL", "done");}
  catch (error) {notice(error.message); step("cart", "Not saved", "failed");}
}
function renderCart() {
  const count = state.cart.reduce((n, item) => n + item.quantity, 0);
  $("#cart-count").textContent = count; $("#bag-items-count").textContent = `(${count})`;
  const root = $("#cart-items"); root.replaceChildren(); let total = 0, unpriced = false;
  if (!count) root.append(node("p", "Your bag is waiting for something good.", "empty"));
  for (const item of state.cart) {
    const p = state.knownProducts.get(item.id);
    if (!p) unpriced = true;
    const row = node("div", undefined, "cart-row"); const detail = node("div", undefined, "row-details");
    const name = p ? catalogLabel(p.id, p.name) : item.id;
    detail.append(node("h3", name), node("span", p ? money(p.price_cents) : "Price revalidated at checkout"));
    const qty = node("div", undefined, "quantity");
    const minus = node("button", "-"), plus = node("button", "+");
    minus.setAttribute("aria-label", `Remove one ${name}`); plus.setAttribute("aria-label", `Add one ${name}`);
    minus.addEventListener("click", () => changeCart(item.id, -1)); plus.addEventListener("click", () => changeCart(item.id, 1));
    qty.append(minus, node("span", item.quantity), plus); row.append(art(p?.art), detail, qty); root.append(row);
    total += (p?.price_cents || 0) * item.quantity;
  }
  $("#cart-total").textContent = unpriced ? "Revalidated at checkout" : money(total);
  $("#checkout").disabled = !count && !state.checkout;
  $("#checkout").textContent = state.checkout ? "Retry saved checkout" : "Place order \u2192";
}
async function checkout(orderId = null) {
  const button = $("#checkout"); button.disabled = true;
  if (!orderId) {
    state.checkout ||= {key: crypto.randomUUID(), items: state.cart.map(x => ({...x})), decline: $("#decline").checked};
    // Persist the exact request before sending, so refresh/network loss can safely retry.
    sessionStorage.setItem("northstar-checkout", JSON.stringify(state.checkout));
  }
  $("#decline").disabled = true;
  try {
    const result = await api(orderId ? `/api/orders/${orderId}/retry` : "/api/checkout", orderId ? {} : state.checkout); state.order = result.order;
    $("#checkout-message").textContent = result.warning || `Order ${result.order.id}: ${result.order.status.replaceAll("_", " ")}.`;
    if (result.retryable) {step("payment", "Pending / retry", "failed"); notice(result.message);}
    else {
      step("payment", result.order.status === "payment_declined" ? "Declined" : "Approved", result.order.status === "payment_declined" ? "failed" : "done");
      notice(`Order ${result.order.id}: ${result.order.status.replaceAll("_", " ")}. No real payment was made.`);
      if (!state.checkout || state.checkout.key === result.order.idem_key) {
        state.checkout = null; sessionStorage.removeItem("northstar-checkout");
      }
      // Cart cleanup is optional; a cache outage cannot turn a committed order into checkout failure.
      try {state.cart = (await api("/api/cart", {items: []})).items;} catch (error) {notice(`Order saved. Bag cleanup failed: ${error.message}`);}
      $("#decline").disabled = false;
      if (result.order.status !== "payment_declined") {$("#bag").close(); showTab("orders");}
      await loadProducts(); await loadOrders();
    }
  } catch (error) {$("#checkout-message").textContent = error.message; notice("Checkout result uncertain. Retry the same saved checkout key; do not start a second payment.");}
  finally {button.disabled = false; renderCart(); refreshOperator();}
}
function showTab(tab) {
  for (const e of document.querySelectorAll(".view")) e.hidden = e.id !== `${tab}-view`;
  for (const e of document.querySelectorAll(".nav")) e.classList.toggle("active", e.dataset.tab === tab);
  if (tab === "orders") loadOrders();
  if (tab === "profile") loadProfile();
}
function orderCard(order, historical = false) {
  const card = node("article", undefined, "order-card"), top = node("div", undefined, "order-top");
  top.append(node("h3", order.id, "order-id"), node("span", order.status.replaceAll("_", " "), "status"));
  card.append(top, node("p", `${new Date(order.created * 1000).toLocaleString()} \u00b7 ${money(order.total_cents)}`));
  if (order.items) card.append(node("p", order.items.map(item => `${item.quantity} \u00d7 ${catalogLabel(item.id, item.name)}`).join(" / ")));
  if (order.status === "fulfilled") {card.append(node("p", "Fulfillment recorded. No shipment or email is sent.")); step("fulfillment", "Fulfilled", "done");}
  if (order.status === "paid") step("fulfillment", "Queued / retry-safe");
  if (order.status === "payment_pending") {
    const retry = node("button", "Retry this pending checkout", "primary");
    retry.addEventListener("click", () => checkout(order.id));
    card.append(retry, node("p", "The server reuses the original payment intent and checkout key, including after a browser restart."));
  }
  if (historical) card.append(node("p", "Separate historical store. No archival workflow is active."));
  return card;
}
async function loadOrders() {
  try {const result = await api("/api/orders"); $("#orders").replaceChildren(...result.orders.map(o => orderCard(o))); if (!result.orders.length) $("#orders").append(node("p", "Your first good find is still ahead of you.", "empty"));}
  catch (error) {$("#orders").replaceChildren(node("p", error.message, "notice"));}
}
async function loadProfile() {
  try {const {profile} = await api("/api/profile"); $("#display-name").value = profile.display_name; $("#preference").value = profile.preference;}
  catch (error) {$("#profile-message").textContent = error.message;}
}
const dependencyNames = {orders: ["AKS", "Catalog / SQL orders"], payment: ["Container Apps", "Payment / SQL"], profile: ["Container Apps", "Profiles / PostgreSQL"], history: ["App Service", "History / MySQL"], platform: ["Local platform", "SQLite substitutes"], worker: ["Functions mapping", "Durable async worker"], dns: ["DNS / Private DNS", "10s local discovery TTL"], identity: ["Entra ID mapping", "20s local token TTL"], vault: ["Key Vault mapping", "15s signing-key TTL"], cache: ["Managed Redis map", "30m cart TTL"], messaging: ["Service Bus mapping", "At-least-once delivery"], support: ["Foundry agent mapping", "Read-only assistance"]};
let refreshing = false;
async function refreshOperator() {
  if (refreshing) return; refreshing = true;
  try {
    const result = await api("/api/operator"), root = $("#dependency-map"); root.replaceChildren();
    for (const [name, signal] of Object.entries(result.nodes)) {
      const label = dependencyNames[name] || [name, "Probe"];
      const card = node("div", undefined, `dependency ${signal.status}`); card.title = signal.detail || label[1];
      const heading = node("b"); heading.append(node("i", undefined, "dot"), document.createTextNode(label[0]));
      card.append(heading, node("span", `${signal.status}${signal.latency_ms !== undefined ? ` / ${signal.latency_ms}ms` : ""}`), node("div", label[1], "small")); root.append(card);
    }
    $("#simulation-controls").hidden = !result.simulations_enabled;
    $("#ops-mode").textContent = result.mode;
    const active = result.fault.until > Date.now() / 1000 ? result.fault.name : "none";
    $("#fault-state").textContent = active === "none" ? "No active simulation" : `Active: ${active}. Automatic restore in ${Math.max(0, Math.ceil(result.fault.until - Date.now() / 1000))}s.`;
    for (const b of document.querySelectorAll("[data-scenario]")) b.classList.toggle("selected", b.dataset.scenario === active);
    $("#updated-at").textContent = `Checked ${new Date(result.timestamp * 1000).toLocaleTimeString()}`;
  } catch (error) {$("#updated-at").textContent = error.message;}
  finally {refreshing = false;}
}
async function simulate(name) {
  try {await api("/api/simulation", {name, seconds: 90}, {"X-Simulation-Token": state.bootstrap.simulation_token}); await refreshOperator();}
  catch (error) {notice(error.message);}
}
function message(text, role) {$("#chat").append(node("p", text, role)); $("#chat").scrollTop = $("#chat").scrollHeight;}
function showLogin() {
  const dialog = $("#auth");
  if (dialog && !dialog.open) dialog.showModal();
}
function applyLocalSession(session) {
  state.csrf = session.signed_in ? session.csrf : null;
  $("#local-signout").hidden = !session.signed_in;
  const user = $("#signed-in-user");
  user.hidden = !session.signed_in;
  user.textContent = session.signed_in ? session.name || session.email : "";
}
async function authenticate(action, form) {
  const data = Object.fromEntries(new FormData(form));
  try {
    applyLocalSession(await api(`/api/auth/${action}`, data));
    form.reset(); $("#auth").close(); $("#auth-error").textContent = "";
    await start();
  } catch (error) {$("#auth-error").textContent = error.message;}
}
async function discoverSignIn() {
  const response = await fetch("/.auth/me", {credentials: "same-origin", cache: "no-store"});
  if (!response.ok && response.status !== 401) throw new Error(`Sign-in discovery failed (${response.status})`);
  const identities = response.status === 401 ? [] : await response.json();
  if (!Array.isArray(identities)) throw new Error("Invalid sign-in discovery response");
  const identity = identities.find(value => value.provider_name === "aad");
  state.token = identity?.id_token || null;
  $("#signin").hidden = Boolean(identity);
  $("#signout").hidden = !identity;
  const user = $("#signed-in-user");
  user.hidden = !identity;
  user.textContent = identity ? identity.user_claims?.find(claim =>
    claim.typ === "name" || claim.typ === "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/name")?.val || "Signed in" : "";
}
async function start() {
  try {
    state.bootstrap = await api("/api/bootstrap"); $("#environment").textContent = state.bootstrap.mode;
    if (state.bootstrap.auth_mode === "local") {
      const session = await api("/api/auth/session");
      applyLocalSession(session);
      if (!session.signed_in) {showLogin(); return;}
    } else if (state.bootstrap.azure_profile) {
      $("#support-mode").textContent = "FOUNDRY COPILOT HARNESS PREVIEW / when configured";
      try {await discoverSignIn();} catch (error) {notice(`Sign-in discovery failed: ${error.message}`);}
    }
    const pending = sessionStorage.getItem("northstar-checkout");
    if (pending) {state.checkout = JSON.parse(pending); $("#decline").checked = state.checkout.decline; $("#decline").disabled = true; notice("An unfinished checkout is saved in this tab. Retry it using the same key.");}
    await loadProducts();
    try {state.cart = (await api("/api/cart")).items; renderCart();} catch (error) {notice(error.message);}
    refreshOperator();
  } catch (error) {notice(error.message);}
}
document.querySelectorAll("[data-tab]").forEach(b => b.addEventListener("click", () => showTab(b.dataset.tab)));
document.querySelectorAll("[data-filter]").forEach(b => b.addEventListener("click", () => {state.filter = b.dataset.filter; document.querySelectorAll("[data-filter]").forEach(x => x.classList.toggle("selected", x === b)); loadProducts();}));
$("#products-more").addEventListener("click", () => loadProducts(true));
$("#cart-open").addEventListener("click", () => {renderCart(); $("#bag").showModal();});
$("#cart-close").addEventListener("click", () => $("#bag").close());
$("#checkout").addEventListener("click", () => checkout());
$("#orders-refresh").addEventListener("click", loadOrders);
$("#operator-refresh").addEventListener("click", refreshOperator);
$("#simulation-stop").addEventListener("click", () => simulate("none"));
for (const [name, label] of Object.entries({catalog: "Catalog unavailable", payment: "Payment unavailable", messaging: "Messaging paused", cache: "Cart cache outage", vault: "Signing-key outage", dns: "DNS unavailable", identity: "Identity unavailable", profile: "Profile unavailable", history: "History unavailable", support: "Support unavailable"})) {
  const button = node("button", label); button.dataset.scenario = name; button.addEventListener("click", () => simulate(name)); $("#scenarios").append(button);
}
$("#history-load").addEventListener("click", async () => {try {const result = await api("/api/history"); $("#history").replaceChildren(...result.orders.map(o => orderCard(o, true))); if (!result.orders.length) $("#history").append(node("p", "No historical orders for this customer.", "empty"));} catch (error) {$("#history").replaceChildren(node("p", error.message, "notice"));}});
$("#profile-form").addEventListener("submit", async event => {event.preventDefault(); try {await api("/api/profile", {display_name: $("#display-name").value, preference: $("#preference").value}); $("#profile-message").textContent = "Preference saved."; } catch (error) {$("#profile-message").textContent = error.message;}});
$("#support-open").addEventListener("click", () => $("#support").showModal());
$("#support-close").addEventListener("click", () => $("#support").close());
$("#support-forget").addEventListener("click", async () => {try {await api("/api/support/forget", {}); $("#chat").replaceChildren(node("p", "Support conversation deleted. A new chat starts fresh.", "assistant"));} catch (error) {message(error.message, "assistant");}});
$("#support-form").addEventListener("submit", async event => {event.preventDefault(); const text = $("#support-input").value; $("#support-input").value = ""; message(text, "customer"); const button = $("#support-form button"); button.disabled = true; try {const result = await api("/api/support", {message: text}); message(result.answer, "assistant"); $("#support-mode").textContent = result.mode;} catch (error) {message(error.message, "assistant");} finally {button.disabled = false;}});
for (const action of ["login", "register"]) {
  $(`#auth-${action}`)?.addEventListener("click", () => {const form = $("#auth-form"); if (form.reportValidity()) authenticate(action, form);});
}
$("#auth-form")?.addEventListener("submit", event => {event.preventDefault(); authenticate("login", event.target);});
$("#local-signout")?.addEventListener("click", async () => {
  try {await api("/api/auth/logout", {});} catch {}
  state.csrf = null; location.reload();
});
setInterval(() => {refreshOperator(); if (!$("#orders-view").hidden) loadOrders();}, 5000);
start();
