import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from dealwatch.model import Offer, Quote, Scope, Snapshot, Watch
from dealwatch.store import Store
from dealwatch.worker import Worker

DAY = 86400
NOW = 1795610000
SHIRT = Scope("ajio", "shirt-101", "blue-medium:delivery-area-1")


class Feed:
    source = "fixture:test"

    def fetch(self, scope):
        return self.snapshot


class HistoryTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "history.sqlite3"
        self.store = Store(self.path)
        self.watch = Watch(SHIRT, interval_seconds=60, min_history_drop_bps=1000)
        self.watch_id = self.store.add(self.watch, NOW, owner_uid="owner")
        self.feed = Feed()
        self.time = NOW
        self.worker = Worker(self.store, {"ajio": self.feed}, clock=lambda: self.time)

    def observe(self, time, price, mrp=50000, *, key="deal-a", price_key="shirt-blue-medium",
                eligible=True):
        self.time = time
        self.feed.snapshot = Snapshot(SHIRT, time, (Offer(
            key, "Shirt", time + 1200, eligible, quote=Quote(price, {"all_in": price}),
            advertised_mrp_paise=mrp, price_key=price_key,
        ),))
        self.assertTrue(self.worker.check_one())

    def test_raised_mrp_does_not_trigger_but_genuine_lower_checkout_does(self):
        for i in range(3):
            self.observe(NOW + i * DAY, 10000, 10000)
        self.observe(NOW + 3 * DAY, 10000, 80000)
        self.assertEqual(self.store.alerts(owner_uid="owner"), [])
        self.observe(NOW + 3 * DAY + 60, 9000, 80000, key="deal-b")
        alert = self.store.alerts(owner_uid="owner")[0]["payload"]
        self.assertEqual(alert["history"]["drop_bps"], 1000)
        self.assertEqual(alert["history"]["baseline_paise"], 10000)
        self.assertEqual(alert["category"], "clothing")
        restarted = Store(self.path)
        points = restarted.history(self.watch_id, self.time, owner_uid="owner")
        self.assertEqual([point["payable_paise"] for point in points], [10000, 10000, 10000, 9000])
        self.assertEqual(restarted.history(self.watch_id, self.time, owner_uid="another"), [])

    def test_same_day_polls_and_unavailable_stock_do_not_warm_history(self):
        for i in range(4):
            self.observe(NOW + i * 60, 10000)
        self.observe(NOW + DAY, 7000, eligible=False)
        self.observe(NOW + 2 * DAY, 8000)
        self.assertEqual(self.store.alerts(owner_uid="owner"), [])
        points = self.store.history(self.watch_id, self.time, owner_uid="owner")
        self.assertEqual(len(points), 2)

    def test_sources_and_variants_do_not_share_baselines(self):
        for i in range(3):
            self.observe(NOW + i * DAY, 10000)
        self.observe(NOW + 3 * DAY, 7000, price_key="shirt-red-medium")
        self.assertEqual(self.store.alerts(owner_uid="owner"), [])
        self.feed.source = "feed:new"
        self.observe(NOW + 4 * DAY, 5000)
        self.assertEqual(self.store.alerts(owner_uid="owner"), [])
        self.assertEqual({row["source"] for row in self.store.history(
            self.watch_id, self.time, owner_uid="owner"
        )}, {"feed:new", "fixture:test"})

    def test_very_old_prices_leave_the_lookback_window(self):
        for i in range(3):
            self.observe(NOW + i * DAY, 10000)
        self.observe(NOW + 95 * DAY, 3000)
        self.assertEqual(self.store.alerts(owner_uid="owner"), [])
        points = self.store.history(self.watch_id, self.time, owner_uid="owner")
        self.assertEqual([point["payable_paise"] for point in points], [3000])

    def test_retail_rule_rejects_advertised_percent(self):
        with self.assertRaises(ValueError):
            Watch(SHIRT, min_discount_bps=5000)
