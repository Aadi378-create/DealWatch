from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    INDIA = ZoneInfo("Asia/Kolkata")
except ZoneInfoNotFoundError:
    # Windows may have no IANA database. Current India time uses a fixed offset.
    INDIA = timezone(timedelta(hours=5, minutes=30), "IST")
PROVIDERS = {
    "swiggy-dineout": "dineout",
    "swiggy-food": "delivery",
    "zomato": "delivery",
    "toing": "delivery",
    "myntra": "retail",
    "ajio": "retail",
    "meesho": "retail",
    "swiggy-instamart": "grocery",
    "blinkit": "grocery",
    "zepto": "grocery",
    "bigbasket": "grocery",
}


def category_for(kind):
    return {"dineout": "food", "delivery": "food", "retail": "clothing", "grocery": "grocery"}[kind]


def integer(value, name, minimum=0, maximum=10**9):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"{name} must be an integer from {minimum} to {maximum}")
    return value


def label(value, name):
    if not isinstance(value, str) or not value.strip() or len(value) > 200:
        raise ValueError(f"{name} must be a nonempty string of up to 200 characters")
    return value


@dataclass(frozen=True)
class Scope:
    provider: str
    outlet: str
    context: str

    @property
    def kind(self):
        return PROVIDERS[self.provider]

    @property
    def category(self):
        return category_for(self.kind)

    def __post_init__(self):
        label(self.outlet, "outlet")
        label(self.context, "context")
        if not isinstance(self.provider, str) or self.provider not in PROVIDERS:
            raise ValueError("Unknown provider")


@dataclass(frozen=True)
class Watch:
    scope: Scope
    interval_seconds: int = 900
    max_total_paise: int | None = None
    min_discount_bps: int | None = None
    max_booking_fee_paise: int | None = None
    slot_from: int | None = None
    slot_until: int | None = None
    min_history_drop_bps: int | None = None

    def __post_init__(self):
        integer(self.interval_seconds, "interval_seconds", 60, 86400)
        rules = (
            ("max_total_paise", self.max_total_paise, 10**9),
            ("min_discount_bps", self.min_discount_bps, 10000),
            ("max_booking_fee_paise", self.max_booking_fee_paise, 10**9),
            ("slot_from", self.slot_from, 4102444800),
            ("slot_until", self.slot_until, 4102444800),
            ("min_history_drop_bps", self.min_history_drop_bps, 10000),
        )
        for name, value, maximum in rules:
            if value is not None:
                integer(value, name, maximum=maximum)
        if self.scope.kind == "dineout":
            if self.max_total_paise is not None or self.min_history_drop_bps is not None:
                raise ValueError("Dineout rules support a discount or booking fee threshold")
            if self.min_discount_bps is None and self.max_booking_fee_paise is None:
                raise ValueError("Set a discount or booking fee threshold")
        else:
            if any(value is not None for value in (
                self.max_booking_fee_paise, self.slot_from, self.slot_until
            )):
                raise ValueError("Booking fee and slot rules require Dineout")
            if self.scope.category != "food" and self.min_discount_bps is not None:
                raise ValueError("Shopping discount rules must use min_history_drop_bps")
            if all(value is None for value in (
                self.max_total_paise, self.min_discount_bps, self.min_history_drop_bps
            )):
                raise ValueError("Set a payable total or discount threshold")
        if self.min_history_drop_bps == 0:
            raise ValueError("min_history_drop_bps must be positive")
        if self.slot_from is not None and self.slot_until is not None:
            if self.slot_from >= self.slot_until:
                raise ValueError("slot_from must precede slot_until")

    @classmethod
    def from_dict(cls, data):
        return cls(**(data | {"scope": Scope(**data["scope"])}))


@dataclass(frozen=True)
class Quote:
    payable_paise: int
    components_paise: dict[str, int]

    def __post_init__(self):
        integer(self.payable_paise, "payable_paise")
        for name, value in self.components_paise.items():
            label(name, "price component")
            integer(value, name, minimum=-(10**9))
        if sum(self.components_paise.values()) != self.payable_paise:
            raise ValueError("Price breakdown must reconcile with the provider total")


@dataclass(frozen=True)
class Offer:
    key: str
    title: str
    expires_at: int
    eligible: bool
    discount_bps: int | None = None
    quote: Quote | None = None
    booking_fee_paise: int | None = None
    slot_at: int | None = None
    advertised_mrp_paise: int | None = None
    price_key: str | None = None

    @property
    def history_key(self):
        return self.price_key or self.key

    def __post_init__(self):
        label(self.key, "offer key")
        label(self.title, "offer title")
        if self.price_key is not None:
            label(self.price_key, "price_key")
        integer(self.expires_at, "expires_at", maximum=4102444800)
        if type(self.eligible) is not bool:
            raise ValueError("eligible must be explicitly true or false")
        for name, value, maximum in (
            ("discount_bps", self.discount_bps, 10000),
            ("booking_fee_paise", self.booking_fee_paise, 10**9),
            ("slot_at", self.slot_at, 4102444800),
            ("advertised_mrp_paise", self.advertised_mrp_paise, 10**9),
        ):
            if value is not None:
                integer(value, name, maximum=maximum)

    @classmethod
    def from_dict(cls, data):
        quote = data.get("quote")
        return cls(**(data | {"quote": Quote(**quote) if quote is not None else None}))


@dataclass(frozen=True)
class Snapshot:
    scope: Scope
    observed_at: int
    offers: tuple[Offer, ...]

    def validate(self, scope, now, max_age):
        integer(self.observed_at, "observed_at", maximum=4102444800)
        if self.scope != scope:
            raise ValueError("Provider returned a different watch context")
        if not now - max_age <= self.observed_at <= now:
            raise ValueError("Provider snapshot is stale or future-dated")
        if len({offer.key for offer in self.offers}) != len(self.offers):
            raise ValueError("Provider snapshot contains duplicate offer keys")
        if scope.kind == "dineout":
            if any(offer.slot_at is None or offer.quote is not None for offer in self.offers):
                raise ValueError("Dineout snapshots require a slot and cannot include checkout quotes")
        elif any(offer.slot_at is not None or offer.booking_fee_paise is not None
                 for offer in self.offers):
            raise ValueError("Checkout snapshots cannot include booking slots")


def matches(watch, offer, now):
    if not offer.eligible or offer.expires_at <= now:
        return False
    if offer.slot_at is not None and offer.slot_at <= now:
        return False
    total = offer.quote.payable_paise if offer.quote is not None else None
    if watch.max_total_paise is not None and (total is None or total > watch.max_total_paise):
        return False
    discount = offer.discount_bps
    if watch.min_discount_bps is not None and (discount is None or discount < watch.min_discount_bps):
        return False
    fee = offer.booking_fee_paise
    if watch.max_booking_fee_paise is not None and (fee is None or fee > watch.max_booking_fee_paise):
        return False
    if watch.slot_from is not None and (offer.slot_at is None or offer.slot_at < watch.slot_from):
        return False
    return watch.slot_until is None or (offer.slot_at is not None and offer.slot_at < watch.slot_until)


def local_time(timestamp):
    return datetime.fromtimestamp(timestamp, INDIA).isoformat(timespec="seconds")
