"""Shared transactional order repository; SQL Server in Azure, SQLite locally."""
import contextlib
import hashlib
import json
import time
import uuid

from sqlalchemy import (CheckConstraint, Column, Integer, Float, Double, MetaData, String, Table, Text,
                        UniqueConstraint, create_engine, delete, event, func, insert, select, update)
from sqlalchemy.pool import NullPool

from retail.storage import PRODUCTS, Problem


metadata = MetaData()
dataset_loads = Table("dataset_loads", metadata, Column("key", String(160), primary_key=True),
    Column("cursor", Integer, nullable=False), Column("fingerprint", String(64), nullable=False))
products = Table("products", metadata,
                 Column("id", String(80), primary_key=True), Column("name", String(160), nullable=False),
                 Column("description", Text), Column("category", String(80)),
                 Column("price_cents", Integer, nullable=False), Column("stock", Integer, nullable=False),
                 Column("art", String(80)),
                 CheckConstraint("stock >= 0", name="ck_nonnegative_stock"))
orders = Table("orders", metadata,
               Column("id", String(80), primary_key=True), Column("session_id", String(160), nullable=False),
               Column("idem_key", String(100), nullable=False), Column("fingerprint", String(64), nullable=False),
               Column("status", String(40), nullable=False), Column("total_cents", Integer, nullable=False),
               Column("items", Text, nullable=False), Column("created", Float, nullable=False),
               Column("updated", Float, nullable=False), Column("payment_receipt", String(100)),
               UniqueConstraint("session_id", "idem_key", name="uq_customer_checkout"))
outbox = Table("outbox", metadata,
               Column("id", String(80), primary_key=True), Column("order_id", String(80), unique=True, nullable=False),
               Column("created", Float, nullable=False), Column("lease_until", Float, default=0, nullable=False),
               Column("token", String(80)), Column("attempts", Integer, default=0, nullable=False),
               Column("published", Float))
receipts = Table("receipts", metadata, Column("event_id", String(80), primary_key=True),
                 Column("order_id", String(80), nullable=False), Column("created", Float, nullable=False))
notifications = Table("notifications", metadata, Column("order_id", String(80), primary_key=True),
                      Column("message", Text), Column("created", Float, nullable=False))
runtime = Table("runtime", metadata, Column("key", String(160), primary_key=True),
                Column("value", Text, nullable=False), Column("updated", Float, nullable=False))
cache = Table("cache", metadata, Column("key", String(160), primary_key=True),
              Column("value", Text), Column("expires", Float, nullable=False))
payments = Table("payments", metadata, Column("order_id", String(80), primary_key=True),
                 Column("amount", Integer, nullable=False), Column("decline", Integer, nullable=False),
                 Column("outcome", String(20), nullable=False), Column("receipt", String(100), nullable=False))
payment_intents = Table("payment_intents", metadata, Column("order_id", String(80), primary_key=True),
                        Column("decline", Integer, nullable=False))
messages = Table("messages", metadata, Column("id", String(80), primary_key=True),
                 Column("payload", Text, nullable=False), Column("lease_until", Float, default=0),
                 Column("token", String(80)), Column("completed", Float))
profiles = Table("profiles", metadata, Column("id", String(160), primary_key=True),
                 Column("display_name", String(80)), Column("preference", String(80)))
users = Table("users", metadata, Column("id", String(32), primary_key=True),
              Column("email", String(254), unique=True, nullable=False), Column("display_name", String(80)),
              Column("pw_hash", String(300), nullable=False), Column("failed", Integer, default=0, nullable=False),
              Column("locked_until", Float, default=0, nullable=False), Column("created", Float, nullable=False),
              Column("customer", String(160), unique=True, nullable=False))
history = Table("history", metadata, Column("id", String(80), primary_key=True),
                Column("session_id", String(160), nullable=False), Column("status", String(40)),
                Column("total_cents", Integer), Column("created", Double))
support_conversations = Table("support_conversations", metadata,
    Column("customer", String(160), primary_key=True), Column("conversation", String(160), nullable=False),
    Column("expires", Float, nullable=False))


class Store:
    def __init__(self, path=None, engine=None, initialize=True):
        if engine is None:
            path.parent.mkdir(parents=True, exist_ok=True)
            engine = create_engine("sqlite:///" + str(path), connect_args={"timeout": 20}, poolclass=NullPool)
            @event.listens_for(engine, "connect")
            def sqlite_pragmas(db, _):
                db.execute("PRAGMA journal_mode=WAL")
                db.execute("PRAGMA busy_timeout=20000")
        self.engine = engine
        if initialize:
            self.initialize()

    def initialize(self):
        metadata.create_all(self.engine)
        with self.transaction() as db:
            if not db.scalar(select(func.count()).select_from(products)):
                names = ["id", "name", "description", "category", "price_cents", "stock", "art"]
                db.execute(insert(products), [dict(zip(names, row)) for row in PRODUCTS])

    @contextlib.contextmanager
    def transaction(self):
        """Serialize business mutations, including cross-process check-and-write paths."""
        with self.engine.connect() as db:
            try:
                if self.engine.dialect.name == "sqlite":
                    db.exec_driver_sql("BEGIN IMMEDIATE")
                elif self.engine.dialect.name == "mssql":
                    db.exec_driver_sql(
                        "IF @@TRANCOUNT = 0 BEGIN TRANSACTION; "
                        "DECLARE @r int; EXEC @r = sp_getapplock @Resource='retail-transactions', "
                        "@LockMode='Exclusive', @LockOwner='Transaction', @LockTimeout=10000; "
                        "IF @r < 0 THROW 51000, 'Retail transaction lock unavailable', 1;")
                elif self.engine.dialect.name in {"postgresql", "mysql"}:
                    # These stores have only single-row profile/history writes, not stock transactions.
                    pass
                else:
                    raise RuntimeError("Unsupported database dialect")
                yield db
                db.commit()
            except Exception:
                db.rollback()
                raise

    def ping(self):
        with self.engine.connect() as db:
            db.exec_driver_sql("SELECT 1")

    def products(self, after=None, limit=None, category=None):
        query = select(products).order_by(products.c.id)
        if after:
            query = query.where(products.c.id > after)
        if category:
            query = query.where(products.c.category == category)
        if limit:
            query = query.limit(limit)
        with self.engine.connect() as db:
            return [dict(row) for row in db.execute(query).mappings()]

    @staticmethod
    def validate_cart(cart):
        from retail.storage import validate_cart
        return validate_cart(cart)

    @staticmethod
    def serialize(row):
        result = dict(row)
        result["items"] = json.loads(result["items"])
        for key in ("fingerprint", "session_id"):
            result.pop(key, None)
        return result

    def reserve(self, customer, key, cart, decline=False):
        cart = self.validate_cart(cart)
        if not isinstance(customer, str) or not customer:
            raise Problem(401, "customer_required", "Customer context is required.")
        if not isinstance(key, str) or not 8 <= len(key) <= 100:
            raise Problem(400, "invalid_key", "An idempotency key of 8 to 100 characters is required.")
        if type(decline) is not bool:
            raise Problem(400, "invalid_payment", "Mock payment decline must be true or false.")
        fingerprint = hashlib.sha256(json.dumps([cart, decline], sort_keys=True).encode()).hexdigest()
        with self.transaction() as db:
            row = db.execute(select(orders).where(
                orders.c.session_id == customer, orders.c.idem_key == key)).mappings().first()
            if row:
                if row["fingerprint"] != fingerprint:
                    raise Problem(409, "idempotency_conflict", "This checkout key belongs to a different request.")
                return self.serialize(row)
            items, total = [], 0
            for item in cart:
                product = db.execute(select(products).where(products.c.id == item["id"])).mappings().first()
                if not product:
                    raise Problem(400, "unknown_product", "One product is no longer available.")
                changed = db.execute(update(products).where(
                    products.c.id == item["id"], products.c.stock >= item["quantity"]
                ).values(stock=products.c.stock - item["quantity"]))
                if changed.rowcount != 1:
                    raise Problem(409, "out_of_stock", f'{product["name"]} does not have enough stock.')
                items.append({**item, "name": product["name"], "price_cents": product["price_cents"]})
                total += product["price_cents"] * item["quantity"]
            now = time.time()
            row = dict(id="ORD-" + uuid.uuid4().hex[:16].upper(), session_id=customer, idem_key=key,
                       fingerprint=fingerprint, status="payment_pending", total_cents=total,
                       items=json.dumps(items), created=now, updated=now, payment_receipt=None)
            db.execute(insert(orders).values(**row))
            db.execute(insert(payment_intents).values(order_id=row["id"], decline=int(decline)))
            return self.serialize(row)

    def retry_request(self, oid, customer):
        order = self.order(oid, customer)
        with self.engine.connect() as db:
            decline = db.scalar(select(payment_intents.c.decline).where(payment_intents.c.order_id == oid))
        if decline is None:
            raise Problem(409, "legacy_payment_intent", "This older order has no recorded mock payment intent. Use its original request.")
        return {"key": order["idem_key"], "items": [
            {"id": item["id"], "quantity": item["quantity"]} for item in order["items"]], "decline": bool(decline)}

    def finalize(self, oid, outcome, receipt):
        if outcome not in {"approved", "declined"} or not isinstance(receipt, str) or not receipt:
            raise Problem(502, "invalid_payment_response", "Payment returned an invalid outcome.")
        with self.transaction() as db:
            row = db.execute(select(orders).where(orders.c.id == oid)).mappings().first()
            if not row:
                raise Problem(404, "not_found", "Order not found.")
            if row["status"] != "payment_pending":
                return
            now = time.time()
            status = "payment_declined" if outcome == "declined" else "paid"
            if outcome == "declined":
                for item in json.loads(row["items"]):
                    db.execute(update(products).where(products.c.id == item["id"]).values(
                        stock=products.c.stock + item["quantity"]))
            else:
                db.execute(insert(outbox).values(id=uuid.uuid4().hex, order_id=oid, created=now,
                                                lease_until=0, attempts=0))
            db.execute(update(orders).where(orders.c.id == oid).values(
                status=status, payment_receipt=receipt, updated=now))

    def order(self, oid, customer):
        with self.engine.connect() as db:
            row = db.execute(select(orders).where(
                orders.c.id == oid, orders.c.session_id == customer)).mappings().first()
            if not row:
                raise Problem(404, "not_found", "Order not found for this customer.")
            result = self.serialize(row)
            result["notifications"] = [dict(x) for x in db.execute(select(
                notifications.c.message, notifications.c.created).where(
                    notifications.c.order_id == oid)).mappings()]
            return result

    def list_orders(self, customer):
        with self.engine.connect() as db:
            return [self.serialize(x) for x in db.execute(select(orders).where(
                orders.c.session_id == customer).order_by(orders.c.created.desc()).limit(30)).mappings()]

    def claim(self, lease_seconds=15):
        with self.transaction() as db:
            now = time.time()
            row = db.execute(select(outbox).where(outbox.c.published.is_(None),
                outbox.c.lease_until < now).order_by(outbox.c.created).limit(1)).mappings().first()
            if not row:
                return None
            token = uuid.uuid4().hex
            db.execute(update(outbox).where(outbox.c.id == row["id"]).values(
                lease_until=now + lease_seconds, token=token, attempts=outbox.c.attempts + 1))
            order = db.execute(select(orders.c.session_id, orders.c.total_cents).where(
                orders.c.id == row["order_id"])).mappings().first()
            return {"event_id": row["id"], "order_id": row["order_id"], "token": token,
                    "customer_id": order["session_id"] if order else None,
                    "total_cents": order["total_cents"] if order else None}

    def published(self, delivery):
        with self.transaction() as db:
            row = db.execute(select(outbox).where(outbox.c.id == delivery["event_id"])).mappings().first()
            if not row or row["token"] != delivery["token"] or row["lease_until"] < time.time():
                raise Problem(409, "expired_lease", "Outbox lease expired; safe redelivery will follow.")
            db.execute(update(outbox).where(outbox.c.id == row["id"]).values(published=time.time()))

    def fulfill(self, delivery):
        event_id, oid = delivery.get("event_id"), delivery.get("order_id")
        if not isinstance(event_id, str) or not isinstance(oid, str):
            raise Problem(400, "invalid_event", "A fulfillment event requires event_id and order_id.")
        with self.transaction() as db:
            if db.execute(select(receipts.c.event_id).where(receipts.c.event_id == event_id)).first():
                return
            row = db.execute(select(orders).where(orders.c.id == oid)).mappings().first()
            source = db.execute(select(outbox).where(outbox.c.id == event_id,
                                                     outbox.c.order_id == oid)).first()
            if not row or not source or row["status"] not in {"paid", "fulfilled"}:
                raise Problem(409, "unpaid_order", "Only a committed paid order event can be fulfilled.")
            now = time.time()
            db.execute(update(orders).where(orders.c.id == oid).values(status="fulfilled", updated=now))
            if not db.execute(select(notifications.c.order_id).where(notifications.c.order_id == oid)).first():
                db.execute(insert(notifications).values(order_id=oid,
                    message="Your demo order is packed. No real shipment, email or payment was made.", created=now))
            db.execute(insert(receipts).values(event_id=event_id, order_id=oid, created=now))

    def enqueue(self, delivery):
        with self.transaction() as db:
            if not db.execute(select(messages.c.id).where(messages.c.id == delivery["event_id"])).first():
                db.execute(insert(messages).values(id=delivery["event_id"],
                    payload=json.dumps({"event_id": delivery["event_id"], "order_id": delivery["order_id"]}),
                    lease_until=0))

    def receive(self, lease_seconds=15):
        with self.transaction() as db:
            now = time.time()
            row = db.execute(select(messages).where(messages.c.completed.is_(None),
                messages.c.lease_until < now).limit(1)).mappings().first()
            if not row:
                return None
            token = uuid.uuid4().hex
            db.execute(update(messages).where(messages.c.id == row["id"]).values(
                token=token, lease_until=now + lease_seconds))
            return {**json.loads(row["payload"]), "lock_token": token}

    def complete(self, delivery):
        with self.transaction() as db:
            changed = db.execute(update(messages).where(messages.c.id == delivery.get("event_id"),
                messages.c.token == delivery.get("lock_token"),
                messages.c.lease_until >= time.time()).values(completed=time.time()))
            if changed.rowcount != 1:
                raise Problem(409, "expired_lease", "Message lock expired; receipt prevents duplicate effects.")

    def payment(self, oid, amount, decline, merchant_secret):
        with self.transaction() as db:
            row = db.execute(select(payments).where(payments.c.order_id == oid)).mappings().first()
            if row:
                if row["amount"] != amount or bool(row["decline"]) != decline:
                    raise Problem(409, "payment_conflict", "Payment request differs from the original.")
                return dict(row)
            receipt = "MOCK-" + hashlib.sha256(f"{merchant_secret}:{oid}:{amount}".encode()).hexdigest()[:20]
            row = dict(order_id=oid, amount=amount, decline=int(decline),
                       outcome="declined" if decline else "approved", receipt=receipt)
            db.execute(insert(payments).values(**row))
            return row

    def set_runtime(self, key, value):
        with self.transaction() as db:
            db.execute(delete(runtime).where(runtime.c.key == key))
            db.execute(insert(runtime).values(key=key, value=json.dumps(value), updated=time.time()))

    def runtime(self, key, default=None):
        with self.engine.connect() as db:
            value = db.scalar(select(runtime.c.value).where(runtime.c.key == key))
            return json.loads(value) if value else default

    def fault(self, name):
        value = self.runtime("fault", {})
        return value.get("name") == name and value.get("until", 0) > time.time()

    def cache_get(self, key):
        with self.engine.connect() as db:
            value = db.scalar(select(cache.c.value).where(cache.c.key == key, cache.c.expires > time.time()))
            return json.loads(value) if value else []

    def cache_put(self, key, value, ttl=1800):
        with self.transaction() as db:
            db.execute(delete(cache).where(cache.c.key == key))
            db.execute(insert(cache).values(key=key, value=json.dumps(value), expires=time.time() + ttl))

    def create_user(self, email, display_name, pw_hash, customer=None):
        """customer adopts an existing customer key so already-seeded profile/orders/history rows stay attached."""
        from sqlalchemy.exc import IntegrityError
        from retail.accounts import customer_key
        user_id = uuid.uuid4().hex
        try:
            with self.transaction() as db:
                db.execute(insert(users).values(id=user_id, email=email, display_name=display_name,
                                                pw_hash=pw_hash, failed=0, locked_until=0, created=time.time(),
                                                customer=customer or customer_key(user_id)))
        except IntegrityError:
            raise Problem(409, "account_exists", "An account with this email or customer already exists.") from None
        return user_id

    def unclaimed_profiles(self, limit):
        """Existing profile keys that no local account owns yet, in stable order."""
        with self.engine.connect() as db:
            query = select(profiles.c.id, profiles.c.display_name).where(
                ~profiles.c.id.in_(select(users.c.customer))).order_by(profiles.c.id).limit(limit)
            return [dict(row) for row in db.execute(query).mappings()]

    def user_by_email(self, email):
        with self.engine.connect() as db:
            row = db.execute(select(users).where(users.c.email == email)).mappings().first()
            return dict(row) if row else None

    def login_result(self, user_id, ok, max_failures, lock_seconds):
        """Record a login outcome; returns True when the account just became locked."""
        with self.transaction() as db:
            failed = db.scalar(select(users.c.failed).where(users.c.id == user_id)) or 0
            if ok:
                db.execute(update(users).where(users.c.id == user_id).values(failed=0, locked_until=0))
                return False
            failed += 1
            locked = failed >= max_failures
            db.execute(update(users).where(users.c.id == user_id).values(
                failed=0 if locked else failed, locked_until=time.time() + lock_seconds if locked else 0))
            return locked

    def profile(self, customer, values=None):
        if values is not None:
            name, preference = values.get("display_name", ""), values.get("preference", "Everyday")
            if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60 or preference not in {
                    "Everyday", "Home", "Electronics"}:
                raise Problem(400, "invalid_profile", "Use a name up to 60 characters and a listed preference.")
            # One atomic upsert per dialect, safe for concurrent browser updates.
            data = dict(id=customer, display_name=name.strip(), preference=preference)
            if self.engine.dialect.name == "postgresql":
                with self.engine.begin() as db:
                    from sqlalchemy.dialects.postgresql import insert as pg_insert
                    db.execute(pg_insert(profiles).values(**data).on_conflict_do_update(
                        index_elements=["id"], set_=data))
            else:
                with self.transaction() as db:
                    db.execute(delete(profiles).where(profiles.c.id == customer))
                    db.execute(insert(profiles).values(**data))
        with self.engine.connect() as db:
            row = db.execute(select(profiles).where(profiles.c.id == customer)).mappings().first()
            return dict(row) if row else {"display_name": "Demo shopper", "preference": "Everyday"}

    def history(self, customer):
        with self.engine.connect() as db:
            return [dict(x) for x in db.execute(select(history.c.id, history.c.status,
                history.c.total_cents, history.c.created).where(history.c.session_id == customer)
                .order_by(history.c.created.desc()).limit(30)).mappings()]

    def seed_history(self, customer):
        with self.transaction() as db:
            oid = "HIST-" + hashlib.sha256(customer.encode()).hexdigest()[:12].upper()
            if not db.execute(select(history.c.id).where(history.c.id == oid)).first():
                db.execute(insert(history).values(id=oid, session_id=customer, status="fulfilled",
                    total_cents=7900, created=time.time() - 210 * 86400))

    def metrics(self):
        with self.engine.connect() as db:
            counts = dict(db.execute(select(orders.c.status, func.count()).group_by(orders.c.status)).all())
            backlog, oldest = db.execute(select(func.count(), func.min(outbox.c.created)).where(
                outbox.c.published.is_(None))).one()
            return {"orders": counts, "backlog": backlog,
                    "oldest_seconds": round(time.time() - oldest, 1) if oldest else 0,
                    "notifications": db.scalar(select(func.count()).select_from(notifications))}

    def support_state(self, customer, values=None):
        if values is not None:
            conversation = values.get("conversation")
            if not isinstance(conversation, str) or not 1 <= len(conversation) <= 160:
                raise Problem(400, "invalid_conversation", "A valid owned conversation ID is required.")
            with self.transaction() as db:
                existing = db.scalar(select(support_conversations.c.conversation).where(
                    support_conversations.c.customer == customer))
                if values.get("delete") is True:
                    if existing and existing != conversation:
                        raise Problem(409, "conversation_conflict", "A newer conversation must not be deleted.")
                    db.execute(delete(support_conversations).where(support_conversations.c.customer == customer))
                elif not existing:
                    db.execute(insert(support_conversations).values(
                        customer=customer, conversation=conversation, expires=time.time() + 86400))
                elif existing != conversation:
                    raise Problem(409, "conversation_conflict", "A conversation already exists for this customer.")
        with self.engine.connect() as db:
            row = db.execute(select(support_conversations.c.conversation, support_conversations.c.expires).where(
                support_conversations.c.customer == customer)).mappings().first()
            return dict(row) if row else None

    def expired_support(self):
        with self.engine.connect() as db:
            return list(db.scalars(select(support_conversations.c.customer).where(
                support_conversations.c.expires <= time.time()).limit(10)))
