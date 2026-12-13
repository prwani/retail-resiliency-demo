import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import function_app


class FunctionTests(unittest.TestCase):
    def worker(self):
        worker = MagicMock()
        worker.call.side_effect = [{"delivery": {"event_id": "event", "order_id": "order", "token": "lease"}},
                                   {"published": True}, {"delivery": None}]
        return worker

    def test_relay_marks_published_only_after_successful_send(self):
        worker, sender = self.worker(), MagicMock()
        client = MagicMock()
        client.__enter__.return_value.get_queue_sender.return_value.__enter__.return_value = sender
        with patch.object(function_app, "runtime", return_value=worker), \
             patch.object(function_app, "ServiceBusClient", return_value=client), \
             patch.dict("os.environ", {"SERVICE_BUS_FQDN": "lab.servicebus.windows.net", "SERVICE_BUS_QUEUE": "fulfillment"}):
            def verify_send(_):
                self.assertEqual(worker.call.call_count, 1)
            sender.send_messages.side_effect = verify_send
            function_app.publish_outbox(None)
        self.assertEqual(worker.call.call_args_list[1].args[1], "/internal/published")

    def test_relay_send_failure_never_acknowledges_outbox(self):
        worker, client = self.worker(), MagicMock()
        sender = client.__enter__.return_value.get_queue_sender.return_value.__enter__.return_value
        sender.send_messages.side_effect = ConnectionError("broker unavailable")
        with patch.object(function_app, "runtime", return_value=worker), \
             patch.object(function_app, "ServiceBusClient", return_value=client), \
             patch.dict("os.environ", {"SERVICE_BUS_FQDN": "lab.servicebus.windows.net", "SERVICE_BUS_QUEUE": "fulfillment"}):
            with self.assertRaises(ConnectionError):
                function_app.publish_outbox(None)
        self.assertEqual(worker.call.call_count, 1)

    def test_loyalty_event_published_only_when_configured(self):
        for queue, expected in (("loyalty-events", 1), ("", 0)):
            worker = MagicMock()
            worker.call.side_effect = [{"delivery": {"event_id": "event", "order_id": "order", "token": "lease",
                                                     "customer_id": "cust", "total_cents": 4290}},
                                       {"published": True}, {"delivery": None}]
            client, loyalty = MagicMock(), MagicMock()
            senders = client.__enter__.return_value.get_queue_sender
            senders.return_value.__enter__.return_value = loyalty
            with patch.object(function_app, "runtime", return_value=worker), \
                 patch.object(function_app, "ServiceBusClient", return_value=client), \
                 patch.dict("os.environ", {"SERVICE_BUS_FQDN": "lab.servicebus.windows.net",
                                           "SERVICE_BUS_QUEUE": "fulfillment", "LOYALTY_EVENTS_QUEUE": queue}):
                function_app.publish_outbox(None)
            # The fulfillment sender and (when configured) the loyalty sender are the same mock here.
            sends = loyalty.send_messages.call_args_list
            self.assertEqual(len(sends), 1 + expected)
            if expected:
                body = json.loads(b"".join(sends[1].args[0].body))
                self.assertEqual(body.get("total"), 42.9)

    def test_failed_fulfillment_propagates_for_service_bus_redelivery(self):
        worker = MagicMock()
        worker.call.side_effect = ConnectionError("SQL unavailable")
        message = SimpleNamespace(get_body=lambda: json.dumps({"event_id": "event", "order_id": "order"}).encode())
        with patch.object(function_app, "runtime", return_value=worker), self.assertRaises(ConnectionError):
            function_app.fulfill_order(message)


if __name__ == "__main__":
    unittest.main()
