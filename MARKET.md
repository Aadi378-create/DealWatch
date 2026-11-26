# DealWatch market analysis and pilot plan

**24 November 2026 · India**

Start with one neighbourhood and reservations people already want to make. The first promise to test is an alert for a specific restaurant branch, time window, and maximum booking fee. Add delivery alerts when an approved feed can price the exact basket for the user's address. If Swiggy cannot approve background checks on viable terms, run the same test with offers published directly by participating restaurants.

## Market and competitors

Swiggy reported about ₹4,600 crore of FY26 Dineout gross order value, up 51% year over year, and more than 52,000 monthly active restaurant partners across 75 cities at the time of its August update. Eternal reported ₹37,993 crore of FY26 Zomato food-delivery net order value, up 16%. These measure different businesses and use different definitions. They show transaction volume in the underlying categories. The revenue opportunity for an alert product still depends on how many users set rules and act on them. [Swiggy company update](https://www.swiggy.com/corporate/press-release/swiggy-eyes-%E2%82%B910000-cr.-adj-ebitda-by-fy31-backed-by-affordability-in-food-and-differentiated-instamart-strategy/) · [Eternal annual report](https://www.msei.in/SX-Content/Listing/Annual-Reports/2026/ETERNAL-2026.pdf)

| Competitor | What it offers | What DealWatch should test |
| --- | --- | --- |
| GetDirect | Advertises all-in delivery price comparison, coupon application, and price-drop alerts. [GetDirect](https://getdirect.in/) | Whether an explicit rupee cap on a saved basket and traceable checkout evidence improve trust or conversion. |
| Comparify | Advertises free comparisons across Swiggy, Zomato, and Toing where coverage allows, with supported cart transfer. [Comparify](https://comparify.pro/food-delivery-price-comparison) | Whether people prefer a saved watch to opening a comparison app when they are ready to order. |
| Swiggy Dineout and District | Offer restaurant discovery, reservations, and dining discounts. District also describes cover charges and venue-specific deal terms. [Swiggy Dineout](https://mcp.swiggy.com/builders/docs/reference/dineout/) · [District dining](https://www.district.in/dining) · [District deal terms](https://www.district.in/policies/dining/deals-and-experiences/) | Whether people value an alert tied to an exact branch, date, time, and booking fee. |
| Magicpin | Markets local offers, food delivery on ONDC, and daily deal alerts. [Magicpin listing](https://play.google.com/store/apps/details?hl=en-IN&id=com.magicpin.local) | Whether a smaller watchlist produces more relevant alerts than a general deal feed. |

Competitor websites establish advertised features. Test actual coverage and workflow with the same neighbourhood, restaurant branches, and baskets before claiming a feature gap. Start recruiting diners who already save specific venues and have flexibility on when to book. Budget-conscious repeat delivery customers are a second cohort once checkout quotes are available.

## Constraints and practical alternatives

| Constraint | Mitigation or alternative |
| --- | --- |
| **Scheduled platform access** | Ask Swiggy to confirm approved polling, display, retention, and production pricing. Swiggy documents gateway caps and restrictions on scraping beyond the API. Start from restaurant-funded offers with an expiry if access stalls, or work with an ONDC participant for participating supply. [Swiggy access](https://mcp.swiggy.com/builders/access/) · [Rate limits](https://mcp.swiggy.com/builders/docs/operate/rate-limits/) · [ONDC food and beverages](https://www.ondc.org/pages/food-and-beverages.html) |
| **Zomato and Toing coverage** | Zomato's public developer documentation describes restaurant operations. The public Toing materials describe the consumer app. Treat both integrations as partner discussions until the companies confirm feeds for consumer deals and quotes. Use merchant-published offers under the merchant's name in the meantime. [Zomato developer docs](https://www.zomato.com/developer/integration/docs/overview/) · [Toing terms](https://www.toingit.com/terms-and-conditions) |
| **Checkout eligibility and fees** | Match outlet, basket, address reference, membership, and payment method. Use a read-only payable quote. Keep advertised offers eligible for discount-only watches where the source confirms eligibility. Require an all-in quote before triggering a budget rule. [Swiggy cart fields](https://mcp.swiggy.com/builders/docs/reference/food/get_food_cart/) |
| **Short-lived offers, capacity, and missed changes** | Label alerts with check time, expiry, and eligibility conditions. Recheck before opening a handoff when the provider supports it. Group requests only where provider terms and offer scope allow it. Use slower polling outside watch windows, back off on errors, and measure stale-click rate and the time between observation and alert. |
| **Restaurant and item matching** | Use provider branch IDs and merchant-confirmed cross-platform links. Match quantities and variants explicitly. Let ambiguous menu items stay unmatched until reviewed. |
| **OTP cost and delivery** | Develop with the emulator or fictional test numbers. Real Firebase verification SMS requires Blaze. Restrict SMS regions to the pilot, keep reCAPTCHA enabled, and set budget notifications. A resend cooldown helps the user experience. Firebase-side controls handle abuse even when clients skip the UI. Add Google sign-in or email-link sign-in as a separately designed pilot option if SMS spend must stay at ₹0. [Firebase limits](https://firebase.google.com/docs/auth/limits) · [Firebase phone auth](https://firebase.google.com/docs/auth/web/phone-auth) · [Cloud budget alerts](https://docs.cloud.google.com/billing/docs/how-to/budgets) |
| **Phone-only proof and privacy** | Treat OTP as proof of phone possession. Minimise address data, keep credentials separate, use recent verification for sensitive account changes, and define operator workflows for account recovery and deletion. Before launch, review notices, deletion, and retention against the applicable Indian privacy rules. [Firebase phone auth](https://firebase.google.com/docs/auth/web/phone-auth) · [India DPDP Rules](https://www.meity.gov.in/documents/act-and-policies/digital-personal-data-protection-rules-2025-gDOxUjMtQWa?pageTitle=Digit) |
| **Noisy alerts and uncertain unit economics** | Limit alerts to meaningful changes, offer quiet hours, and measure confirmations rather than clicks alone. Track checks per retained watcher, SMS sends per verified user, and cost per confirmed booking or order. Test a disclosed referral or merchant-funded model only with permitted partners. |

### Pilot decision

Proposed four-week pilot in one Bengaluru neighbourhood, starting with 10–15 venues and 30–50 users. These numbers are planning assumptions. Recruit diners with a venue already in mind and run weekly checks against published terms and availability. Track watch creation, alert-to-availability accuracy, clicked alerts, confirmed bookings, and whether users return to maintain their watches in week four. Review every incorrect alert during the pilot. A proposed accuracy target is at least 90% across at least 30 independently checked alerts, with early repeat usage and enough confirmed bookings to estimate cost per booking.

As an illustration, 600 Indian verification SMS at 1.2 sends per completed verification covers 500 verifications. At the published Identity Platform rate of US$0.07 per SMS, the gross estimate is US$42 before any applicable allowances, taxes, or currency adjustments. Track paid sends and OTP completion separately. Confirm the billing SKU in the selected Firebase project before enabling live SMS. [Identity Platform pricing](https://cloud.google.com/identity-platform/pricing)


## Clothing and grocery expansion

Buyhatke already advertises Myntra and AJIO coverage, historical charts, and target-price alerts. Store coverage alone is unlikely to distinguish DealWatch. Test whether shoppers trust a single watchlist that explains its evidence for an exact apparel variant or grocery pack, including whether the price is a verified checkout total. Display advertised MRP separately and explain the number of days behind the historical comparison. [Buyhatke product page](https://buyhatke.com/) · [Buyhatke app listing](https://play.google.com/store/apps/details?hl=en-IN&id=com.buyhatke.assistant)

| Limitation | Approach |
| --- | --- |
| Retailer access and historical retention | Use authorized partner or merchant exports with explicit price-retention permission. Myntra restricts automated monitoring and AJIO has restrictions on data extraction. Confirm data availability and rights before promising a live integration. [Myntra terms](https://www.myntra.com/termsofuse) · [AJIO terms](https://gcprep-ajio.jio.com/static-cms/termsAndCondition) |
| Variant and packaging mismatches | Compare size, colour, seller, pack size, quantity, delivery area, and checkout conditions in like-for-like groups. For apples-to-apples comparisons between different packs, add separate unit pricing rather than feeding unequal packs into the same history. |
| Inflated percentage claims and incomplete history | Compare real, in-stock checkout prices over distinct days. Show the baseline and uncertainty. Historical backfill requires a licensed series whose price basis, variant, region, and timestamps can be verified. |
| Scale and data spend | Start with a small set of opted-in watches, observe price volatility, and request merchant/export updates at the cadence required to keep alerts useful. Measure confirmed savings against feed, storage, and notification costs before broadening coverage. |
