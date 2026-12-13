// Smoke test: load app.js against a stub DOM and render the given status docs. Exits non-zero on any error.
const fs = require("fs");
const docs = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
function node(tag) {
  const n = { tag, children: [], style: {}, dataset: {}, classList: { toggle() {} }, hidden: false, className: "", textContent: "",
    attrs: {}, offsetHeight: 175, clientWidth: 1400, innerHTML: "",
    appendChild(c) { this.children.push(c); return c; }, prepend(c) { this.children.unshift(c); },
    replaceChildren(...c) { this.children = c; }, setAttribute(k, v) { this.attrs[k] = v; },
    addEventListener() {}, set title(v) {}, get title() { return ""; } };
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
  console.log("ok", nodes);
}, 300);
