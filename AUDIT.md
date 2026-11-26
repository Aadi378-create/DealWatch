# DealWatch launch audit

Reviewed November 26, 2026. Scope includes the Windows startup flow, Firebase authentication and account isolation, watch scheduling, and alert and price-history rules. Verdict **local prototype and emulator testing**. Public launch remains blocked.

| Priority | Finding | Impact and release requirement |
| --- | --- | --- |
| High | Live provider access is unverified | The browser can save rules for listed platforms. Existing fixtures simulate checks, and the Swiggy Dineout adapter has unit coverage. Confirm permission, quotas, and representative live responses for each first-release provider. |
| High | Personalized feed ownership needs an integration | Watch and alert queries use a verified Firebase UID. The shared file adapter matches provider, outlet, and context. Use it for public catalog data. Bind private checkout observations to the authenticated owner server-side before enabling personalized feeds. |
| High | Live phone sign-in lacks a staging run | Validate the deployed HTTPS origin, Firebase phone settings, region restrictions, app verification, SMS quotas, and revocation in a real project before using customer numbers. |
| Medium | Worker and inbox need production operations | The web process saves watches. A separate worker performs checks, and alerts appear in the inbox. Add worker health monitoring, backup and restore tests, and a delivery channel before promising time-sensitive notifications. |
| Medium | Public abuse controls are incomplete | The API caps watches per user and enforces a minimum check interval. Public operation also needs request rate limits, observability, and alert/history pagination. |
| Medium | Account-level retention and deletion are undefined | Deleting a watch removes its related alert and price history. Define account-wide deletion, alert retention, backup expiry, and access controls for the SQLite data directory. Windows permissions derive from the directory ACL. |
| Low | Dependency vulnerability scan is pending | The top-level Python dependencies, browser SDK, and Firebase CLI have specific versions. Run a dependency advisory scan against the resolved packages before a production release. |

## Changes made during this audit

- The Windows launcher installs web dependencies and starts DealWatch under the official Firebase Auth emulator. The default emulator database lives under `.demo`.
- The production factory rejects emulator configuration unless the local emulator is explicitly enabled. Firebase documents that emulator ID tokens are unsigned, so keep the emulator on loopback.
- The emulator page tells users to enter a fictional phone number. The sign-in page displays an error if the Firebase SDK fails to load, and pause and resume controls recover from request failures.
- Tests cover emulator configuration, account isolation, stale snapshots, retry behavior, and price baselines. The GitHub Actions workflow also exercises the browser login and watch flow in Edge.

## Verification scope

The local Windows sandbox blocked package downloads and loopback client connections. Run the GitHub Actions workflow for network-enabled API and Edge verification. Live SMS, provider contracts, deployment infrastructure, and penetration testing were outside this audit.

[Firebase Auth emulator documentation](https://firebase.google.com/docs/emulator-suite/connect_auth)  
[Firebase ID token verification](https://firebase.google.com/docs/auth/admin/verify-id-tokens)
