"""Azure Functions: outbox send-then-mark relay and idempotent fulfillment."""
import contextlib
import json
import logging
import os
from pathlib import Path

import azure.functions as func
from azure.servicebus import ServiceBusClient, ServiceBusMessage

from retail.service import Runtime


app = func.FunctionApp()
_runtime = None


def runtime():
    global _runtime
    if _runtime is None:
        if os.environ.get("RETAIL_ENV") != "azure":
            raise RuntimeError("The Functions adapter requires an explicitly configured Azure profile.")
        _runtime = Runtime("worker", Path("."), {}, azure=True)
    return _runtime


@app.timer_trigger(schedule="*/5 * * * * *", arg_name="timer", run_on_startup=False, use_monitor=False)
def publish_outbox(timer: func.TimerRequest):
    worker = runtime()
    with ServiceBusClient(os.environ["SERVICE_BUS_FQDN"], worker.cloud.identity) as client:
        loyalty_queue = os.environ.get("LOYALTY_EVENTS_QUEUE", "")
        with client.get_queue_sender(os.environ["SERVICE_BUS_QUEUE"]) as sender, (
                client.get_queue_sender(loyalty_queue) if loyalty_queue else contextlib.nullcontext()) as loyalty:
            for _ in range(10):
                delivery = worker.call("orders", "/internal/claim", {}).get("delivery")
                if not delivery:
                    break
                envelope = {"event_id": delivery["event_id"], "order_id": delivery["order_id"]}
                sender.send_messages(ServiceBusMessage(json.dumps(envelope),
                    message_id=delivery["event_id"], content_type="application/json",
                    correlation_id=delivery["order_id"]))
                if loyalty and delivery.get("customer_id") and delivery.get("total_cents") is not None:
                    # Same event_id as message id; loyalty ledger is idempotent on (customerId, orderId).
                    loyalty.send_messages(ServiceBusMessage(json.dumps({
                        "customerId": delivery["customer_id"], "orderId": delivery["order_id"],
                        "total": delivery["total_cents"] / 100}), message_id=delivery["event_id"],
                        content_type="application/json", correlation_id=delivery["order_id"]))
                # If this fails after send, lease expiry republishes; consumer receipt is the authority.
                worker.call("orders", "/internal/published", delivery)
                logging.info("Outbox event published event_id=%s", delivery["event_id"])


@app.service_bus_queue_trigger(arg_name="message", queue_name="%SERVICE_BUS_QUEUE%",
                              connection="ServiceBusConnection")
def fulfill_order(message: func.ServiceBusMessage):
    envelope = json.loads(message.get_body().decode("utf-8"))
    if not isinstance(envelope, dict) or set(envelope) != {"event_id", "order_id"}:
        raise ValueError("Unexpected fulfillment event shape")
    runtime().call("orders", "/internal/fulfill", envelope)
    # Host auto-completes only after the committed receipt/order update. Exceptions trigger redelivery.
    logging.info("Order fulfillment committed event_id=%s", envelope["event_id"])
