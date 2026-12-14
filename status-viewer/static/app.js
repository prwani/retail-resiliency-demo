"use strict";
function fatal(msg) {
  let b = document.getElementById("banner");
  if (!b) { b = document.createElement("div"); document.body.prepend(b); }
  b.className = "banner"; b.hidden = false;
  b.textContent = "The viewer hit an error: " + msg + ". Reload the page or check the browser console.";
}
window.addEventListener("error", (e) => fatal(e.message));
window.addEventListener("unhandledrejection", (e) => fatal(String((e.reason && e.reason.message) || e.reason)));
const AUTO_MS = 5000;
const COL = 290, ROW = 235, W = 5 * COL + 20, PH = 8 * ROW + 20, CARD_W = 260, CARD_H = 175, DR_HEAD = 56;
const POS = {
  users: [2, 0], frontdoor: [2, 1],
  redis: [1, 2], acr: [0, 2], web: [2, 2], history: [4, 2],
  keyvault: [0, 3], payment: [1, 3], aks: [2, 3], profile: [3, 3],
  cosmos: [0, 4], servicebus: [1, 4], sql: [2, 4], postgres: [3, 4], mysql: [4, 4],
  storage: [0, 5], functions: [1, 5], logs: [3, 5], network: [4, 5],
  foundry: [0, 6], fmodel: [1, 6], fproject: [2, 6],
  lyweb: [0, 7], lysql: [1, 7], wmsapp: [3, 7], wmsdb: [4, 7],
};
const GLYPH = { healthy: "+", degraded: "!", unavailable: "X", unknown: "?", off: "-" };


const $ = (id) => document.getElementById(id);
let deployments = [], current = null, inflight = false, timer = null, canvasH = PH + DR_HEAD;
const lastDoc = {};

function svgIcon(name) {
  const i = document.createElement("img");
  i.className = "icon"; i.alt = ""; i.src = `icons/${name}.svg`;
  return i;
}
function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}
const ICON_BY_ID = { users: "users", frontdoor: "frontdoor", web: "app", history: "app", aks: "aks", payment: "aca",
  profile: "aca", keyvault: "keyvault", acr: "acr", sql: "sql", postgres: "postgres", mysql: "mysql", cosmos: "cosmos",
  servicebus: "servicebus", functions: "functions", redis: "redis", storage: "storage", logs: "logs", network: "vnet",
  foundry: "foundry", fmodel: "foundry-models", fproject: "foundry-project", lyweb: "vm", lysql: "vm", wmsapp: "vm",
  wmsdb: "vm", hfw: "vnet", hdns: "vnet", hbastion: "vnet", hddos: "vnet", hvnet: "vnet", hsentinel: "logs" };
const SRV_LABEL = { primary: "Primary", dr: "DR", split: "Split", none: "Neither" };

function pos(id, dy) {
  const [c, r] = POS[id] || [0, 0];
  return { x: 10 + c * COL + (COL - CARD_W) / 2, y: 10 + r * ROW + (dy || 0) };
}

// Card colour = serving region (blue primary, orange DR, grey neither); the dot = health.
function renderCard(c, dy, kind) {
  const p = pos(c.id, dy);
  const srv = c.serving ? c.serving.region : "none";
  const n = el("div", `node ${c.state} srv-${srv}${kind === "ghost" ? " ghost" : ""}`);
  n.style.left = p.x + "px"; n.style.top = p.y + "px"; n.dataset.id = c.id;
  if (c.serving) n.title = `Serving region: ${SRV_LABEL[srv]}. ${c.serving.why || ""}${c.serving.determinable ? "" : " (could not be determined; defaulting to primary)"}`;
  const head = el("div", "head");
  head.appendChild(svgIcon(ICON_BY_ID[c.id]));
  const t = el("div");
  t.appendChild(el("div", "title", c.title)); t.appendChild(el("div", "sub", c.subtitle));
  head.appendChild(t); n.appendChild(head);
  const st = el("div", "state");
  st.appendChild(el("span", "dot " + c.state));
  st.appendChild(document.createTextNode(` ${GLYPH[c.state] || "?"} ${c.status}`));
  n.appendChild(st);
  if (c.tier) {
    const tl = el("div", "tier", `Tier ${c.tier.n} | RPO ${c.tier.rpo} | RTO ${c.tier.rto}`);
    n.appendChild(tl);
  }
  if (c.dr && kind === "primary") {
    const d = el("div", "drline " + (c.dr.deployed ? c.dr.state : "off"), "DR: " + (c.dr.deployed ? c.dr.text : "not deployed"));
    if (c.dr.why) d.title = c.dr.why;
    n.appendChild(d);
  }
  const zoneIdx = c.badges.findIndex((b) => /zone|\bHA\b/i.test(b.text));
  const row = el("div", "badges");
  c.badges.forEach((b, i) => {
    if (i === zoneIdx) return;
    const e = el("span", "badge " + b.level, b.text);
    if (b.tip) e.title = b.tip;
    row.appendChild(e);
  });
  n.appendChild(row);
  if (c.facts && c.facts.length) n.appendChild(el("div", "facts", c.facts.join(" | ")));
  if (zoneIdx >= 0) {
    const b = c.badges[zoneIdx];
    const tag = el("div", "tag " + b.level, b.text);
    if (b.tip) tag.title = b.tip;
    n.appendChild(tag);
  }
  return n;
}

function edgeClass(a, b) {
  const states = [a.state, b.state];
  if (states.includes("unavailable")) return "bad";
  if (states.includes("off")) return "off";
  if (states.includes("unknown")) return "unknown";
  if (states.includes("degraded")) return "warn";
  return "";
}

function renderEdges(doc, cardEls) {
  const svg = $("edges");
  svg.setAttribute("viewBox", `0 0 ${W} ${canvasH}`);
  svg.replaceChildren();
  const ns = "http://www.w3.org/2000/svg";
  const defs = document.createElementNS(ns, "defs");
  defs.innerHTML = '<marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#4f9c82"/></marker>';
  svg.appendChild(defs);
  const byId = Object.fromEntries(doc.components.map((c) => [c.id, c]));
  doc.edges.forEach((e) => {
    const a = byId[e.from], b = byId[e.to];
    if (!a || !b) return;
    const pa = pos(a.id), pb = pos(b.id);
    const ha = cardEls[a.id].offsetHeight || CARD_H, hb = cardEls[b.id].offsetHeight || CARD_H;
    const down = pb.y >= pa.y;
    const x1 = pa.x + CARD_W / 2, y1 = down ? pa.y + ha : pa.y;
    const x2 = pb.x + CARD_W / 2, y2 = down ? pb.y : pb.y + hb;
    const same = Math.abs(pa.y - pb.y) < 1;
    let d, lx, ly;
    if (same) {
      const left = pa.x < pb.x;
      const sx = left ? pa.x + CARD_W : pa.x, ex = left ? pb.x : pb.x + CARD_W;
      const sy = pa.y + ha / 2;
      d = `M${sx},${sy} L${ex},${sy}`; lx = (sx + ex) / 2; ly = sy - 6;
    } else {
      const my = (y1 + y2) / 2;
      d = `M${x1},${y1} C${x1},${my} ${x2},${my} ${x2},${y2}`; lx = (x1 + x2) / 2; ly = my;
    }
    const path = document.createElementNS(ns, "path");
    path.setAttribute("d", d);
    path.setAttribute("class", ("edge " + edgeClass(a, b)).trim());
    path.setAttribute("marker-end", "url(#arrow)");
    svg.appendChild(path);
    const tx = document.createElementNS(ns, "text");
    tx.setAttribute("x", lx); tx.setAttribute("y", ly); tx.setAttribute("class", "edge-label");
    tx.textContent = e.label; svg.appendChild(tx);
  });
}

function fit() {
  const stage = $("stage"), canvas = $("canvas");
  const avail = stage.clientWidth - 40;
  if (avail <= 0) return;  // workload module collapsed; refit when it is expanded
  const s = Math.min(1, avail / W);
  canvas.style.transform = `scale(${s})`;
  stage.style.height = (canvas.offsetHeight * s + 24) + "px";
}

// Hub and workload are independent collapsible groups (not an accordion).
const open = { hub: true, workload: true };
function applyOpen() {
  ["hub", "workload"].forEach((k) => {
    $(k + "body").hidden = !open[k];
    $(k + "head").setAttribute("aria-expanded", String(open[k]));
    $("mod-" + k).classList.toggle("collapsed", !open[k]);
  });
  fit();
}
function setOpen(hub, workload) { open.hub = hub; open.workload = workload; applyOpen(); }
function toggleModule(k) { open[k] = !open[k]; applyOpen(); }

function renderHub(hub) {
  const sec = $("mod-hub");
  sec.hidden = !hub;
  if (!hub) return;
  const grid = $("hubgrid"), note = $("hubnote");
  grid.replaceChildren();
  const pill = $("hubpill");
  pill.textContent = hub.status; pill.className = "pill " + hub.state;
  const ok = hub.components.filter((c) => c.state === "healthy").length;
  $("hubsum").textContent = hub.deployed
    ? `${hub.resourceGroup} | ${hub.region} | ${ok}/${hub.components.length} healthy`
    : `${hub.resourceGroup} | ${hub.region} | resource group not found`;
  note.hidden = hub.deployed && !hub.lookupFailed;
  note.textContent = hub.lookupFailed
    ? "Could not read the hub resource group (check az login and Reader on the hub subscription)."
    : "Hub module not deployed: its resource group does not exist. Deploy the Bicep hub module to see live status here.";
  note.className = "banner hubnote" + (hub.lookupFailed ? "" : " info");
  hub.components.forEach((c) => {
    const n = renderCard(c, 0, hub.deployed ? "hub" : "ghost");
    n.className = `node ${c.state} srv-hub${hub.deployed ? "" : " ghost"}`;
    n.style.left = ""; n.style.top = "";
    grid.appendChild(n);
  });
}

function render(doc, stale) {
  renderHub(doc.hub);
  applyOpen();
  const nodes = $("nodes");
  const canvas = $("canvas");
  const sec = (label, y, cls) => { const s = el("div", "section " + (cls || ""), label); s.style.top = y + "px"; return s; };
  nodes.replaceChildren();
  const els = {};
  const d = doc.deployment;
  const real = doc.components.filter((c) => c.tier);
  // DR section sits below with identical column/row positions so counterparts line up.
  const drCards = real.filter((c) => c.dr && c.dr.deployed);
  const drOpen = !!(doc.dr && doc.dr.deployed);
  canvasH = PH + DR_HEAD;
  const minRow = Math.min(...real.map((c) => (POS[c.id] || [0, 0])[1]));
  const maxRow = Math.max(...real.map((c) => (POS[c.id] || [0, 0])[1]));
  const dy = PH + DR_HEAD - minRow * ROW - 10 + 10;
  if (drOpen) canvasH = dy + (maxRow + 1) * ROW + 20;
  canvas.style.width = W + "px"; canvas.style.height = canvasH + "px";
  canvas.classList.toggle("stale", !!stale);
  nodes.appendChild(sec(`PRIMARY | ${d.region.toUpperCase()}`, 0));
  doc.components.forEach((c) => { const e = renderCard(c, 0, "primary"); els[c.id] = e; nodes.appendChild(e); });
  const drRegion = ((doc.dr && doc.dr.region) || "norwayeast").toUpperCase();
  if (!drOpen) {
    nodes.appendChild(sec(`DR | ${drRegion} | DR not deployed`, PH, "collapsed"));
  } else {
    nodes.appendChild(sec(`DR | ${drRegion}`, PH));
    real.forEach((c) => {
      const v = c.dr;
      const have = v && v.deployed;
      const card = { id: c.id, title: c.title, subtitle: have && v.region ? v.region.toUpperCase() + " / DR" : drRegion + " / DR",
        state: have ? (v.state === "off" ? "off" : v.state) : "off", status: have ? v.text : "Not deployed",
        badges: [], facts: [], tier: null,
        serving: { region: have && v.serving ? "dr" : "none", why: have ? (v.why || (v.serving ? "DR is serving" : "DR standby; primary serves")) : "Not deployed", determinable: true } };
      nodes.appendChild(renderCard(card, dy, have ? "dr" : "ghost"));
    });
  }
  renderEdges(doc, els);
  renderHeader(doc);
  fit();
}

function renderHeader(doc) {
  const order = ["unavailable", "degraded", "unknown", "healthy"];
  const live = doc.components.filter((c) => c.id !== "users" && c.state !== "off");
  const worst = order.find((s) => live.some((c) => c.state === s)) || "healthy";
  const o = $("overall");
  o.textContent = { healthy: "All healthy", degraded: "Resilience gaps", unavailable: "Unavailable", unknown: "Partly unknown" }[worst];
  o.className = "pill " + worst;
  const d = doc.deployment;
  $("depinfo").textContent = `Subscription ${d.subscription.slice(0, 8)} | ${d.resourceGroup} | ${d.region}` + (doc.mock ? " | DEMO DATA (fixture: " + doc.mock + ")" : "");
  const s = doc.serving;
  const sv = $("serving");
  sv.textContent = "Serving: " + SRV_LABEL[s.overall];
  sv.className = "pill srv-" + s.overall;
  sv.title = "Overall serving region derived from live read-only state; Tier 1 and Tier 2 can flip separately.";
  const tiers = $("tiers"); tiers.replaceChildren();
  ["1", "2", "3"].forEach((n) => {
    const p = el("span", "pill srv-" + s.tiers[n], `Tier ${n}: ${SRV_LABEL[s.tiers[n]]}`);
    tiers.appendChild(p);
  });
  const b = $("drbanner");
  b.hidden = !s.banner; b.textContent = s.banner || "";
  $("demo").hidden = !doc.mock;
  const wp = $("wlpill");
  wp.textContent = o.textContent; wp.className = "pill " + worst;
  $("wlsum").textContent = `${d.resourceGroup} | ${d.region} | ${live.length} components | Serving: ${SRV_LABEL[s.overall]}`;
}

function setBanner(msg) {
  const b = $("banner");
  b.hidden = !msg; b.textContent = msg || "";
}

async function load(force) {
  if (inflight || !current) return;
  inflight = true; $("refresh").disabled = true;
  const id = current;
  try {
    const r = await fetch(`/api/status?deployment=${encodeURIComponent(id)}${force ? "&force=1" : ""}`, { cache: "no-store" });
    if (!r.ok) throw new Error(`backend returned HTTP ${r.status}`);
    const doc = await r.json();
    lastDoc[id] = doc;
    if (id === current) {
      setBanner(null);
      try { render(doc, false); } catch (e) { fatal("render failed: " + e.message); }
      $("updated").textContent = "Updated " + new Date().toLocaleTimeString();
    }
  } catch (e) {
    if (id === current) {
      setBanner(`Could not reach the status backend: ${e.message}. Showing last known data (dimmed).`);
      if (lastDoc[id]) render(lastDoc[id], true);
    }
  } finally {
    inflight = false; $("refresh").disabled = false;
  }
}

function selectTab(id) {
  current = id;
  document.querySelectorAll(".tab").forEach((t) => t.setAttribute("aria-selected", String(t.dataset.id === id)));
  history.replaceState(null, "", "#" + id);
  if (lastDoc[id]) render(lastDoc[id], true);
  else { $("nodes").replaceChildren(); $("edges").replaceChildren(); $("overall").textContent = "loading"; $("overall").className = "pill"; }
  load(true);
}

function setAuto(on) {
  clearInterval(timer); timer = null;
  if (on) timer = setInterval(() => load(false), AUTO_MS);
}

async function init() {
  $("refresh").addEventListener("click", () => load(true));
  $("hubhead").addEventListener("click", () => toggleModule("hub"));
  $("workloadhead").addEventListener("click", () => toggleModule("workload"));
  $("expand-all").addEventListener("click", () => setOpen(true, true));
  $("collapse-all").addEventListener("click", () => setOpen(false, false));
  $("auto").addEventListener("change", (e) => setAuto(e.target.checked));
  window.addEventListener("resize", fit);
  try {
    deployments = await (await fetch("/api/deployments", { cache: "no-store" })).json();
  } catch (e) {
    setBanner("Could not reach the status backend: " + e.message); return;
  }
  const tabs = $("tabs");
  deployments.forEach((d) => {
    const b = el("button", "tab", d.label);
    b.type = "button"; b.dataset.id = d.id; b.setAttribute("role", "tab");
    b.addEventListener("click", () => selectTab(d.id));
    tabs.appendChild(b);
  });
  const want = location.hash.slice(1);
  selectTab(deployments.some((d) => d.id === want) ? want : deployments[0].id);
}
init();
