"""WMS sample API: stock lookup, receipts and picks backed by PostgreSQL. Configuration comes from environment variables."""
import os
from contextlib import contextmanager

import psycopg
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

app = FastAPI(title="Retail WMS")


@contextmanager
def db():
    with psycopg.connect(
        host=os.environ["WMS_DB_HOST"],
        dbname=os.environ.get("WMS_DB_NAME", "wms"),
        user=os.environ["WMS_DB_USER"],
        password=os.environ["WMS_DB_PASSWORD"],
        connect_timeout=5,
        sslmode=os.environ.get("WMS_DB_SSLMODE", "prefer"),
    ) as conn:
        yield conn


class Movement(BaseModel):
    sku: str = Field(min_length=1, max_length=64)
    location_code: str
    quantity: int = Field(gt=0)
    order_id: str | None = None


@app.get("/healthz")
def healthz():
    with db() as conn:
        conn.execute("select 1")
    return {"status": "ok"}


@app.get("/api/stock")
def stock_list():
    with db() as conn:
        rows = conn.execute(
            "select sku, location_code, quantity from stock order by sku, location_code limit 200"
        ).fetchall()
    return [{"sku": r[0], "location": r[1], "quantity": r[2]} for r in rows]


UI = """<!doctype html><html><head><meta charset="utf-8"><title>Retail WMS</title>
<style>body{font-family:system-ui;margin:2rem;max-width:760px}input,button{padding:.4rem;margin:.2rem}
table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #ddd;padding:.3rem;text-align:left}</style></head>
<body><h1>Warehouse management</h1>
<form id="f"><input id="sku" placeholder="SKU" required><input id="loc" placeholder="Location (A-01-01)" value="A-01-01" required>
<input id="qty" type="number" min="1" value="1" required><button data-a="receipts">Receive</button><button data-a="picks">Pick</button></form>
<p id="msg"></p><table><thead><tr><th>SKU</th><th>Location</th><th>Qty</th></tr></thead><tbody id="rows"></tbody></table>
<script>
async function load(){const r=await (await fetch('/api/stock')).json();
 document.getElementById('rows').innerHTML=r.map(x=>`<tr><td>${x.sku}</td><td>${x.location}</td><td>${x.quantity}</td></tr>`).join('');}
document.getElementById('f').addEventListener('click',async e=>{const a=e.target.dataset.a;if(!a)return;e.preventDefault();
 const r=await fetch('/api/'+a,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(
  {sku:sku.value,location_code:loc.value,quantity:+qty.value})});
 msg.textContent=r.ok?'OK':'Failed: '+(await r.text());load();});
load();
</script></body></html>"""


@app.get("/", response_class=HTMLResponse)
def ui():
    return UI


@app.get("/api/stock/{sku}")
def stock(sku: str):
    with db() as conn:
        rows = conn.execute(
            "select location_code, quantity from stock where sku = %s order by location_code", (sku,)
        ).fetchall()
    return {"sku": sku, "total": sum(r[1] for r in rows), "locations": [{"location": r[0], "quantity": r[1]} for r in rows]}


def _apply(conn, m: Movement, delta: int, reason: str):
    row = conn.execute(
        """insert into stock(sku, location_code, quantity) values (%s, %s, greatest(%s, 0))
           on conflict (sku, location_code) do update set quantity = stock.quantity + %s
           returning quantity""",
        (m.sku, m.location_code, delta, delta),
    ).fetchone()
    conn.execute(
        "insert into movement(sku, location_code, delta, reason, order_id) values (%s, %s, %s, %s, %s)",
        (m.sku, m.location_code, delta, reason, m.order_id),
    )
    return row[0]


@app.post("/api/receipts")
def receipt(m: Movement):
    with db() as conn:
        return {"quantity": _apply(conn, m, m.quantity, "receipt")}


@app.post("/api/picks")
def pick(m: Movement):
    try:
        with db() as conn:
            return {"quantity": _apply(conn, m, -m.quantity, "pick")}
    except psycopg.errors.CheckViolation:
        raise HTTPException(status_code=409, detail="insufficient stock")
