from datetime import datetime

from .model import INDIA, Offer, Snapshot, integer
from .providers import ProviderError


class SwiggyDineoutProvider:
    """Normalize Dineout slots from an authorized, read-only MCP session.

    The caller owns authentication, session reuse, timeout, and conversion of
    gateway rate limits into ProviderError with a retry_after_seconds value.
    """

    source = "swiggy-mcp"

    def __init__(self, call_tool, coordinates_for, clock):
        self.call_tool = call_tool
        self.coordinates_for = coordinates_for
        self.clock = clock

    def fetch(self, scope):
        if scope.provider != "swiggy-dineout":
            raise ProviderError("This integration supports only Swiggy Dineout")
        started_at = self.clock()
        date = datetime.fromtimestamp(started_at, INDIA).date().isoformat()
        latitude, longitude = self.coordinates_for(scope.context)
        result = self.call_tool("get_available_slots", {
            "restaurantId": scope.outlet,
            "date": date,
            "latitude": latitude,
            "longitude": longitude,
        })
        if result.get("success") is not True:
            raise ProviderError("Swiggy could not check availability")
        data = result["data"]
        if data["restaurantId"] != scope.outlet:
            raise ProviderError("Swiggy returned a different outlet")
        if data["date"] != date or (data["latitude"], data["longitude"]) != (latitude, longitude):
            raise ProviderError("Swiggy returned a different search context")

        offers = []
        for slot in data["slots"]:
            slot_at = slot["reservationTime"]
            if type(slot_at) is int and slot_at >= 10**12:
                slot_at //= 1000
            slot_at = integer(slot_at, "reservationTime", maximum=4102444800)
            inventory = integer(slot["availableInventory"], "slot inventory")
            for deal in slot["deals"]:
                if deal.get("soldOut") is True or deal.get("isOneExclusive") is True:
                    continue
                if min(inventory, integer(deal.get("availableInventory", inventory), "deal inventory")) == 0:
                    continue
                percent = deal.get("discountPercentage")
                fee_rupees = deal.get("bookingPrice")
                fee_paise = None
                if fee_rupees is not None:
                    fee_paise = integer(fee_rupees, "bookingPrice", maximum=10**7) * 100
                elif deal.get("isFree") is True:
                    fee_paise = 0
                offers.append(Offer(
                    key=f'{deal["slotId"]}:{deal["itemId"]}:{slot_at}',
                    title=deal.get("title") or "Dineout offer",
                    expires_at=min(slot_at, started_at + 300),
                    eligible=True,
                    discount_bps=integer(percent, "discountPercentage", maximum=100) * 100
                    if percent is not None else None,
                    booking_fee_paise=fee_paise,
                    slot_at=slot_at,
                ))
        return Snapshot(scope, started_at, tuple(offers))
