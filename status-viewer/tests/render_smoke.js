// Smoke test: load app.js against a stub DOM and render the given status docs. Exits non-zero on any error.
const fs = require("fs");
const docs = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
function node(tag) {
  const n = { tag, children: [], style: {}, dataset: {}, classList: { toggle() {} }, hidden: false, className: "", textContent: "",
    attrs: {}, offsetHeight: 175, clientWidth: 1400, innerHTML: "",
    appendChild(c) { this.children.push(c); return c; }, prepend(c) { this.children.unshift(c); },
    replaceChildren(...c) { this.children = c; }, setAttribute(k, v) { this.attrs[k] = v; },
    addEventListener(ev, fn) { (this.handlers ||= {})[ev] = fn; }, set title(v) {}, get title() { return ""; } };
  return n;
}
const byId = {};
global.document = { getElementById: (i) => (byId[i] ||= node("#" + i)), createElement: node, createElementNS: (_, t) => node(t),
  createTextNode: (t) => ({ text: t }), querySelectorAll: () => [], body: node("body") };
global.window = { addEventListener() {} };
global.location = { hash: "" }; global.history = { replaceState() {} };
let i = 0;
global.fetch = async (u) => ({ ok: true, json: async () => (u.includes("/api/deployments") ? [{ id: "d", label: "D" }] : docs) });
global.setInterval = () => 0; global.clearInterval = () => {};
require(process.argv[2]);
setTimeout(() => {
  const nodes = byId["nodes"].children.length;
  const b = byId["banner"];
  if (nodes < 10 || (b && !b.hidden && /error/i.test(b.textContent))) { console.error("render failed", nodes, b && b.textContent); process.exit(1); }
  // Hub and workload toggle independently; expand/collapse-all move both.
  const hid = () => [byId["hubbody"].hidden, byId["workloadbody"].hidden];
  const click = (id) => byId[id].handlers.click();
  const want = (a, b, msg) => { if (hid()[0] !== a || hid()[1] !== b) { console.error("toggle failed: " + msg, hid()); process.exit(1); } };
  want(false, false, "initial");
  click("hubhead"); want(true, false, "hub alone");
  click("workloadhead"); want(true, true, "both collapsed");
  click("hubhead"); want(false, true, "hub reopened, workload stays");
  click("expand-all"); want(false, false, "expand all");
  click("collapse-all"); want(true, true, "collapse all");
  click("expand-all");
  if (docs.hub && byId["hubgrid"].children.length !== docs.hub.components.length) { console.error("hub cards missing"); process.exit(1); }
  console.log("ok", nodes);
}, 300);
