import logging
import random
import time
from dataclasses import asdict

from .model import local_time, matches
from .providers import ProviderError

logger = logging.getLogger(__name__)


def unix_now():
    return int(time.time())


class Worker:
    def __init__(self, store, providers, clock=unix_now, max_age=300, lease_seconds=120):
        self.store = store
        self.providers = providers
        self.clock = clock
        self.max_age = max_age
        self.lease_seconds = lease_seconds

    def check_one(self):
        claim = self.store.claim(self.clock(), self.lease_seconds)
        if claim is None:
            return False
        watch_id, token, watch, failures = claim
        retry_after = 0
        try:
            provider = self.providers.get(watch.scope.provider)
            if provider is None:
                raise ProviderError("Provider is unavailable")
            snapshot = provider.fetch(watch.scope)
            now = self.clock()
            snapshot.validate(watch.scope, now, self.max_age)
            offers = {
                offer.key: {
                    "scope": asdict(watch.scope),
                    "kind": watch.scope.kind,
                    "category": watch.scope.category,
                    "source": provider.source,
                    "observed_at": local_time(snapshot.observed_at),
                    "slot_time": local_time(offer.slot_at) if offer.slot_at is not None else None,
                    "expires_at": local_time(offer.expires_at),
                    "price_basis": "checkout_total" if offer.quote else (
                        "booking_fee" if watch.scope.kind == "dineout" else "offer_only"
                    ),
                    "offer": asdict(offer),
                }
                for offer in snapshot.offers if matches(watch, offer, now)
            }
            prices = {
                offer.key: (offer.history_key, offer.quote.payable_paise)
                for offer in snapshot.offers
                if offer.eligible and offer.expires_at > now and offer.expires_at > snapshot.observed_at
                and offer.quote is not None
            }
            alerts = self.store.succeed(
                watch_id, token, now, watch.interval_seconds, snapshot.observed_at, offers,
                source=provider.source, prices=prices, min_history_drop_bps=watch.min_history_drop_bps,
            )
            if alerts is not None:
                logger.info("Watch %s checked, %s new alerts", watch_id, alerts)
                return True
            reason = "Snapshot was superseded or the watch lease expired"
        except ProviderError as error:
            reason = str(error)
            retry_after = error.retry_after_seconds
        except (ValueError, TypeError, KeyError, AttributeError):
            reason = "Provider data failed validation"
        delay = min(15 * 2 ** min(failures, 8), 3600)
        delay = max(retry_after, min(3600, delay + random.randint(0, delay // 5)))
        if self.store.fail(watch_id, token, self.clock(), delay, reason, retry_after):
            logger.warning("Watch %s will retry in %ss. %s", watch_id, delay, reason)
        return True
