-- WMS sample schema: locations, stock and inbound/outbound movements. Idempotent.
CREATE TABLE IF NOT EXISTS location (
  code text PRIMARY KEY,
  zone text NOT NULL
);
CREATE TABLE IF NOT EXISTS stock (
  sku text NOT NULL,
  location_code text NOT NULL REFERENCES location(code),
  quantity integer NOT NULL CHECK (quantity >= 0),
  PRIMARY KEY (sku, location_code)
);
CREATE TABLE IF NOT EXISTS movement (
  id bigserial PRIMARY KEY,
  sku text NOT NULL,
  location_code text NOT NULL REFERENCES location(code),
  delta integer NOT NULL,
  reason text NOT NULL CHECK (reason IN ('receipt', 'pick', 'adjustment')),
  order_id text,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS movement_sku_idx ON movement (sku, created_at);
INSERT INTO location(code, zone) VALUES ('A-01-01', 'ambient'), ('A-01-02', 'ambient'), ('C-01-01', 'chilled')
  ON CONFLICT DO NOTHING;
