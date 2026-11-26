import json
from dataclasses import asdict

from .model import Scope, Watch

OUTLET = "example-indiranagar"
BASKET = "demo-user:demo-address:two-biryanis"


def setup_demo(store, path, now):
    dineout = Scope("swiggy-dineout", OUTLET, "demo-area:two-guests")
    scopes = [Scope(provider, OUTLET, BASKET) for provider in ("swiggy-food", "zomato", "toing")]
    watches = [
        Watch(dineout, min_discount_bps=4000, max_booking_fee_paise=10000),
        *(Watch(scope, max_total_paise=35000) for scope in scopes),
    ]
    myntra = Scope("myntra", "demo-shirt", "blue-medium:demo-delivery")
    ajio = Scope("ajio", "demo-shirt", "blue-medium:demo-delivery")
    grocery = Scope("swiggy-instamart", "demo-store", "milk-1l:demo-delivery")
    for watch in watches:
        store.add(watch, now)
    for scope, history in (
        (myntra, (119900, 129900, 119900)),
        (ajio, (79900, 79900, 79900)),
        (grocery, (8600, 7900, 8200)),
    ):
        seed_history(store, scope, history, now)

    def snapshot(scope, offer):
        return {"scope": asdict(scope), "observed_at": now, "offers": [offer]}

    common = {"expires_at": now + 1800, "eligible": True}
    data = [
        snapshot(dineout, common | {
            "key": "demo-prebook-slot", "title": "Example branch: 40% off",
            "discount_bps": 4000, "booking_fee_paise": 9900, "slot_at": now + 3600,
        }),
        snapshot(scopes[0], common | {
            "key": "demo-basket", "title": "Two biryanis",
            "quote": {
                "payable_paise": 34900,
                "components_paise": {
                    "items": 40000, "discount": -12000, "gst": 1500,
                    "delivery": 3900, "packing": 900, "platform": 600,
                },
            },
        }),
        snapshot(scopes[1], common | {
            "key": "demo-advertised-offer", "title": "Example outlet: advertised 50% off",
            "discount_bps": 5000,
        }),
        snapshot(scopes[2], common | {
            "key": "demo-basket", "title": "Two biryanis",
            "quote": {
                "payable_paise": 36800,
                "components_paise": {"items": 39000, "discount": -8000, "fees_and_gst": 5800},
            },
        }),
    ]
    for scope, title, price, mrp in (
        (myntra, "Blue cotton shirt, size M", 89900, 199900),
        (ajio, "Blue cotton shirt, size M", 79900, 299900),
        (grocery, "Whole milk, 1 litre", 7200, 9000),
    ):
        data.append(snapshot(scope, common | {
            "key": "demo-current-offer", "price_key": "demo-exact-item",
            "title": title, "advertised_mrp_paise": mrp,
            "quote": {"payable_paise": price, "components_paise": {"checkout_total": price}},
        }))
    with path.open("x", encoding="utf-8") as file:
        json.dump(data, file, indent=2)
        file.write("\n")


def seed_history(store, scope, prices, now):
    day = 86400
    first = now - len(prices) * day
    watch = Watch(scope, min_history_drop_bps=1000)
    watch_id = store.add(watch, first)
    for offset, payable in enumerate(prices):
        observed_at = first + offset * day
        claimed_id, token, _, _ = store.claim(observed_at, 120)
        if claimed_id != watch_id:
            raise RuntimeError("The demo database already contains due watches")
        store.succeed(
            watch_id, token, observed_at, day, observed_at, {}, source="simulated",
            prices={"demo-current-offer": ("demo-exact-item", payable)},
        )
