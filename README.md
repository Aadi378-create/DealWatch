# DealWatch

Save a restaurant branch, dine-in slot, delivery basket, or shopping item in Food, Clothing, or Grocery. DealWatch checks it on a schedule and adds an alert when a deal qualifies. A delivery budget applies to the platform's payable total for the exact basket and delivery context. A dine-in budget applies to the booking fee.

## Run the local prototype

Requires Python 3.11 or later. The prototype uses Python's standard library and SQLite. It runs on your machine with simulated responses and requires zero API spend.

```sh
python3 -m dealwatch demo
python3 -m unittest discover -s tests -v
```

The demo checks seven simulated watches. It alerts for a 40% Dineout slot with a ₹99 booking fee, a ₹349 all-in delivery checkout, a ₹899 shirt that typically costs ₹1,199, and a grocery price drop. An AJIO listing with a ₹2,999 advertised MRP and an unchanged ₹799 checkout triggers no history-based alert.

To inspect or continue using the demo database, choose a new directory.

```sh
python3 -m dealwatch demo --directory .demo
python3 -m dealwatch --db .demo/dealwatch.sqlite3 watches
python3 -m dealwatch --db .demo/dealwatch.sqlite3 alerts
python3 -m dealwatch --db .demo/dealwatch.sqlite3 worker --fixtures .demo/fixtures.json
```

The worker runs while the process is open. `--once` processes up to 100 due watches and exits. The demo fixture timestamps intentionally become stale. To simulate a fresh upstream response, update `observed_at`, relevant offer timestamps, and the price in the fixture. Use an atomic file replacement if a worker is reading it. For an offer to alert again, first give the worker a new successful snapshot in which the offer fails the rule or disappears, then a new matching snapshot. Pausing, a failed request, and replaying an observation preserve the prior match.

Other commands are `add <config.json>`, `pause <watch-id>`, `resume <watch-id>`, `delete <watch-id>`, and `ack <alert-id>`. Delete removes the watch's local alert history. `alerts --all` includes acknowledged entries. Each alert carries its observation and expiry timestamps. The command-line inbox is the only notification channel in this version.


## Run on a Windows PC

Open this project folder in the ChatGPT desktop app's local Codex workspace. To verify the app in PowerShell, run:

```powershell
py -3 -m dealwatch demo
```

For the browser version, install Python 3.11 or later and Node.js 24. Run the launcher from PowerShell. It installs the Python web dependencies, starts the pinned Firebase Auth emulator, and runs DealWatch while the terminal is open.

```powershell
.\scripts\start-dev.ps1
```

Open [DealWatch in Edge](http://127.0.0.1:3000/), enter the fictional number `+16505550101`, and use the code from the terminal. The first run needs access to PyPI and npm. The browser also loads the Firebase SDK from Google's CDN. Pass `-SkipInstall` to reuse installed Python packages or `-Port 3001` if the web port is occupied. The Auth emulator uses port 9099 and the web app uses an isolated `.demo/emulator.sqlite3` database. Stop the launcher with Ctrl+C.

## Watch and price contract

Example delivery watch saved as a JSON file and passed to `add`:

```json
{
  "scope": {"provider": "zomato", "outlet": "branch-123", "context": "basket-ref-001"},
  "interval_seconds": 900,
  "max_total_paise": 35000
}
```

Use a stable, opaque context referring to the exact identity, delivery address, basket (including quantities and variants), and any payment or membership assumptions. Never put account credentials or a raw address in the identifier. Changing any of those details requires a new context. The local prototype lets you choose the identifier and matches it exactly.

For Dineout, use a `swiggy-dineout` scope with its branch and search-location context. Use `min_discount_bps` (4,000 equals 40%) and optionally `max_booking_fee_paise`, `slot_from`, and `slot_until`. Slot bounds are Unix seconds, with an inclusive start and exclusive end. At least a discount or booking-fee threshold is required for Dineout. Delivery supports a discount threshold, payable-total threshold, or both. All supplied conditions must pass.

A provider adapter returns a complete snapshot for one scope. Each offer has a stable key, explicit eligibility, an expiry, and the optional price or discount evidence. An empty snapshot means the upstream check succeeded and found no offers. Timeouts, malformed data, context mismatches, and unsupported responses are errors. For delivery, issue a quote only after the provider confirms eligibility and returns a complete checkout total. Include all mandatory charges and applied discounts in the breakdown. Integer paise avoids rounding drift, and the breakdown must reconcile with the payable total. The generated fixture is a complete example of the format.

## Systems and their boundaries

| System | Implemented locally | Needed for a public service |
| --- | --- | --- |
| Watch management | Create, pause, resume, delete, and inspect rules and health via CLI | User accounts, watch ownership, and a web or mobile UI |
| Scheduling | SQLite leases, persisted next checks, jittered retry, and provider cooldowns | Hosted continuously running workers, provider quotas, and traffic controls at the agreed poll cadence |
| Data feeds | Fixture adapter and Swiggy Dineout response adapter with an injectable tool client | Authorized OAuth sessions, a verified Swiggy staging run, and partner feeds for other platforms |
| Pricing and rules | Eligibility, freshness, slot bounds, booking fee, and reconciled checkout thresholds | A read-only basket quote for the user's address, plus real-data checks for coupons and fee coverage |
| Notification | Durable, deduplicated inbox with acknowledgement | User-selected push or email, delivery retries, and destination consent |
| Reliability and privacy | Atomic alert creation, stale-response rejection, lease recovery, opaque contexts, and per-watch diagnostics | Provider error metrics, worker health alerts, backups, and account data deletion |

SQLite is suitable for this local, single-machine design. A lease protects a check if workers overlap or restart. The result, current match set, and new alerts are committed together. When the provider reports an explicit retry delay, new checks for that provider pause while the other providers stay eligible.

## Connect approved providers

`SwiggyDineoutProvider` takes a read-only `call_tool(name, arguments)` function, a coordinate resolver, and a clock. The tool client supplies the authenticated session and returns Swiggy's structured success/data envelope. It should set a request deadline shorter than the worker lease and raise `ProviderError` for gateway and transport failures. Provide the upstream retry delay when available. The adapter uses `get_available_slots`, checks branch and request context, and normalizes reservations, availability, discount, and booking fee. Its tests use a response shaped like the documented API. The CLI can read fixtures and authorized exports. Live Swiggy authentication and polling have yet to be exercised.

Swiggy offers free local development and reviews production use cases. Ask Swiggy whether scheduled checks are allowed and what rate, pricing, and data-retention terms apply. Test against a staging account before enabling a user-facing worker. For Zomato or Toing, confirm that a feed includes outlet-level promotions and read-only checkout quotes before adding a production connector. Until those are available, the fixture source exercises the full workflow without assuming access.

- [Swiggy developer quickstart](https://mcp.swiggy.com/builders/docs/start/developer/)
- [Dineout slot reference](https://mcp.swiggy.com/builders/docs/reference/dineout/get_available_slots/)
- [Swiggy production access](https://mcp.swiggy.com/builders/access/)
- [Zomato POS integration](https://www.zomato.com/developer/integration/docs/overview/)

## Firebase phone verification

The optional web interface uses Firebase Authentication for phone OTP. The browser hands the signed-in user's ID token to the API. The API verifies project, signature, session status, and phone sign-in through the Firebase Admin SDK, then uses the Firebase UID to scope every watch and alert operation. SQLite stores ownership using the project ID and UID. Firebase handles the phone number and verification code. Existing CLI watches remain local and can be managed through the CLI. The worker continues to process watches in the configured database.

### Free local test

Install the web dependencies, then start the official Auth emulator.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements-web.txt
npx --yes firebase-tools@15.37.0 emulators:start --only auth --project demo-dealwatch
```

In a second terminal, start DealWatch and visit `http://127.0.0.1:8080`.

```sh
FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099 .venv/bin/python -m dealwatch serve --auth-emulator
```

Submit a fictional E.164 number such as `+16505550101`. Read the code in the emulator terminal and enter it on the sign-in page. The browser fetches the Firebase SDK from Google's CDN. The emulator makes no SMS sends and needs no Google account or Firebase project. Use the Auth emulator only in a local development environment.

```sh
FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099 .venv/bin/python -m unittest discover -s tests -v
```

GitHub Actions runs those tests and an Edge smoke test that covers sign-in, a saved watch, a simulated alert, price history, pause and resume, and sign-out. See [the launch audit](AUDIT.md) for release scope and open issues.

### Live Firebase project

1. Create a Firebase project and register a web app. In Authentication, enable the Phone provider and authorise the deployed HTTPS domain. Restrict the SMS region policy to the market you serve.
2. Set `DEALWATCH_FIREBASE_WEB_CONFIG` to the web app configuration JSON containing `apiKey`, `authDomain`, `projectId`, and `appId`. Set up server Application Default Credentials through the runtime's service identity with permission to read Firebase Auth users for revocation checks. Keep credentials outside the repository, and unset `FIREBASE_AUTH_EMULATOR_HOST` in live environments.
3. Run `dealwatch.web:create_app()` through a production WSGI server behind HTTPS. The `serve` command binds to loopback and is for development. Use Firebase fictional test numbers for a staging smoke test. Before opening live SMS, enable Blaze with the account owner's approval and confirm pricing, usage controls, and OTP delivery in the target region.
4. Use the verified Bearer ID token for `/api/session`, `/api/watches`, and `/api/alerts`. The browser page handles sign-in and session verification. The existing JSON watch format is accepted by `POST /api/watches`. The API caps accounts at 20 watches and checks at a minimum interval of 15 minutes. Before using customer-specific live feeds, bind provider credentials and scope server-side to the watch owner.

[Firebase phone sign-in](https://firebase.google.com/docs/auth/web/phone-auth) · [Verify ID tokens](https://firebase.google.com/docs/auth/admin/verify-id-tokens) · [SMS limits](https://firebase.google.com/docs/auth/limits)

See [Market analysis and pilot plan](MARKET.md) for competition, data access, pricing, and rollout decisions.


## Clothing, grocery, and price history

After OTP sign-in, choose Food, Clothing, or Grocery. The watch form filters platforms by category and offers checkout rules for delivery and retail listings. For clothing, use the product ID and an exact size, colour, and delivery-price context. For grocery, use a store ID and an exact SKU, pack size, quantity, and delivery-price context.

- **Food** supports Swiggy Dineout, Swiggy Food, Zomato, and Toing.
- **Clothing** supports the normalized feed format for Myntra, AJIO, and Meesho.
- **Grocery** supports the normalized feed format for Instamart, Blinkit, Zepto, and BigBasket.

A platform in the selector means the watch and feed format are supported. The included examples are simulated. No live clothing or grocery integrations are configured.

Set `max_total_paise` for a checkout budget, `min_history_drop_bps` for a real price-drop alert, or both. A threshold of 1,000 basis points equals 10%. The worker records the lowest confirmed, available checkout price each day even when the watch fails its rule. It compares the current checkout with the median of the previous daily lows over 90 days, using the lower middle value for an even number of days. A drop rule needs at least three distinct prior days. Insufficient history leaves a drop rule untriggered. An independent absolute budget can still qualify and is labelled with its history status.

Price history is displayed in the browser and available through `GET /api/watches/<id>/history` or `python3 -m dealwatch history <id>`. It is isolated by watch, source, and stable item or basket key. When the retailer changes its promotion ID, supply the same `price_key` to keep the exact item and quote context comparable. Never merge separate sizes, pack quantities, payment conditions, or delivery areas under one key. The optional `advertised_mrp_paise` is display metadata and is excluded from the calculation.

### Authorized feed imports

An integration you control can export normalized JSON regularly and atomically replace the local file. Use a stable source name and supply current checkout quotes using the same format as the fixtures generated by `demo --directory`.

```sh
python3 -m dealwatch worker --feed /path/to/catalog.json --source partner-catalog
```

This shared export is for public catalog contexts only. Use account-bound provider sessions and server-side scope resolution for personalized or private checkout quotes. The worker accepts current observations within five minutes. Run the exporter within that freshness window and keep the exact source label stable. Logged missing or stale snapshots retry with backoff. No prior prices are inferred from MRP or populated from third-party services.
