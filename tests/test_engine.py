import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from dealwatch.model import Offer, Quote, Scope, Snapshot, Watch, matches
from dealwatch.providers import ProviderError
from dealwatch.store import Store
from dealwatch.swiggy import SwiggyDineoutProvider
from dealwatch.worker import Worker

NOW = 1795510000
FOOD = Scope("zomato", "branch-1", "basket-1")
DINE = Scope("swiggy-dineout", "branch-2", "area-1")
WATCH = Watch(FOOD, interval_seconds=60, max_total_paise=35000)


def offer(now=NOW, payable=35000, eligible=True):
    quote = None if payable is None else Quote(payable, {"items_and_fees": payable})
    return Offer("basket", "Biryani", now + 30, eligible, quote=quote)


class Source:
    source = "simulated"

    def fetch(self, scope):
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


class RulesTest(unittest.TestCase):
    def test_delivery_requires_fresh_eligible_complete_total(self):
        self.assertTrue(matches(WATCH, offer(), NOW))
        self.assertFalse(matches(WATCH, offer(payable=35001), NOW))
        self.assertFalse(matches(WATCH, offer(payable=None), NOW))
        self.assertFalse(matches(WATCH, offer(eligible=False), NOW))
        self.assertFalse(matches(WATCH, offer(), NOW + 30))
        with self.assertRaises(ValueError):
            Quote(35000, {"items": 32000, "gst": 2000})

    def test_dineout_checks_slot_discount_and_booking_fee(self):
        watch = Watch(DINE, min_discount_bps=4000, max_booking_fee_paise=9900,
                      slot_from=NOW + 100, slot_until=NOW + 200)
        for slot, discount, fee, expected in (
            (100, 4000, 9900, True), (200, 4000, 0, False),
            (101, 3999, 0, False), (101, 4000, None, False), (101, 4000, 9901, False),
        ):
            with self.subTest(slot=slot, discount=discount, fee=fee):
                deal = Offer("slot", "Dinner", NOW + 10, True, discount,
                             booking_fee_paise=fee, slot_at=NOW + slot)
                self.assertEqual(matches(watch, deal, NOW), expected)


class SchedulerTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "test.sqlite3"
        self.store = Store(self.path)
        self.watch_id = self.store.add(WATCH, NOW)
        self.source = Source()
        self.now = NOW
        self.worker = Worker(self.store, {"zomato": self.source}, clock=lambda: self.now)

    def check(self, elapsed, response):
        self.now += elapsed
        self.source.response = response
        self.assertTrue(self.worker.check_one())

    def snapshot(self, elapsed=0, matching=True):
        time = self.now + elapsed
        return Snapshot(FOOD, time, (offer(time),) if matching else ())

    def test_duplicate_suppression_and_reappearance_survive_a_restart(self):
        self.check(0, self.snapshot())
        self.worker.store = Store(self.path)
        self.check(60, self.snapshot(60))
        self.assertEqual(len(self.store.alerts()), 1)
        self.check(60, self.snapshot(60, matching=False))
        self.check(60, self.snapshot(60))
        alerts = self.store.alerts()
        self.assertEqual(len(alerts), 2)
        self.assertTrue(self.store.acknowledge(alerts[0]["id"], self.now))
        self.assertEqual(len(self.store.alerts()), 1)

    def test_failed_check_never_rearms_an_existing_match(self):
        self.check(0, self.snapshot())
        self.check(60, Snapshot(Scope("zomato", "branch-1", "wrong-basket"), NOW + 60, ()))
        self.assertEqual(self.store.watches()[0]["failures"], 1)
        self.check(20, self.snapshot(20))
        self.assertEqual(len(self.store.alerts()), 1)
        self.assertEqual(self.store.watches()[0]["failures"], 0)

    def test_stale_and_out_of_order_data_do_not_rearm(self):
        self.check(0, self.snapshot())
        self.check(60, Snapshot(FOOD, NOW - 400, ()))
        self.check(20, Snapshot(FOOD, NOW - 1, ()))
        self.assertEqual(self.store.watches()[0]["failures"], 2)
        self.check(40, self.snapshot(40))
        self.assertEqual(len(self.store.alerts()), 1)

    def test_replayed_snapshot_cannot_rearm_a_match(self):
        self.check(0, self.snapshot())
        self.check(60, Snapshot(FOOD, NOW, ()))
        self.check(60, self.snapshot(60))
        self.assertEqual(len(self.store.alerts()), 1)

    def test_expired_lease_cannot_commit_after_another_worker_claims(self):
        watch_id, token, _, _ = self.store.claim(NOW, 10)
        other = Store(self.path)
        self.assertIsNone(other.claim(NOW, 10))
        _, new_token, _, _ = other.claim(NOW + 10, 10)
        self.assertIsNone(self.store.succeed(watch_id, token, NOW + 11, 60, NOW, {"a": {}}))
        self.assertEqual(other.succeed(watch_id, new_token, NOW + 11, 60, NOW, {"a": {}}), 1)

    def test_pause_invalidates_inflight_check(self):
        watch_id, token, _, _ = self.store.claim(NOW, 10)
        self.assertTrue(self.store.set_active(watch_id, False, NOW))
        self.assertIsNone(self.store.succeed(watch_id, token, NOW + 1, 60, NOW, {"a": {}}))
        self.assertIsNone(self.store.claim(NOW + 10, 10))
        self.assertTrue(self.store.set_active(watch_id, True, NOW + 10))
        self.assertIsNotNone(self.store.claim(NOW + 10, 10))

    def test_provider_throttle_survives_restart_and_other_providers_run(self):
        self.store.add(Watch(Scope("zomato", "branch-3", "basket-1"), max_total_paise=100), NOW)
        other = self.store.add(Watch(DINE, min_discount_bps=4000), NOW)
        self.check(0, ProviderError("Rate limited", retry_after_seconds=120))
        restarted = Store(self.path)
        self.assertEqual(restarted.claim(NOW, 10)[0], other)
        self.assertIsNone(restarted.claim(NOW, 10))
        self.assertEqual(restarted.watches()[0]["provider_retry_at"], NOW + 120)
        self.assertIsNotNone(restarted.claim(NOW + 120, 10))


class SwiggyAdapterTest(unittest.TestCase):
    def test_slots_and_fees_use_exact_provider_fields(self):
        def call(tool, args):
            self.assertEqual(tool, "get_available_slots")
            self.assertEqual(args["restaurantId"], DINE.outlet)
            deal = {"slotId": 123, "itemId": "branch-2-ticket", "discountPercentage": 40,
                    "bookingPrice": 99, "availableInventory": 2}
            return {"success": True, "data": args | {"slots": [{
                "reservationTime": (NOW + 3600) * 1000, "availableInventory": 2,
                "deals": [deal, deal | {"soldOut": True}, deal | {"isOneExclusive": True}],
            }]}}
        adapter = SwiggyDineoutProvider(call, lambda _: (12.9, 77.6), lambda: NOW)
        snapshot = adapter.fetch(DINE)
        snapshot.validate(DINE, NOW, 300)
        self.assertEqual(len(snapshot.offers), 1)
        self.assertEqual(snapshot.offers[0].booking_fee_paise, 9900)
        self.assertEqual(snapshot.offers[0].discount_bps, 4000)
        self.assertEqual(snapshot.offers[0].slot_at, NOW + 3600)
