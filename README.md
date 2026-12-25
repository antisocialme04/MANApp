# MANApp — Chinenguo Creative Hub

Multi-church church management pilot. No seeded accounts or data. The first administrator creates a church and shares its invite code. Members and pastors join with approval; administrators assign finance/HOD roles. Install on Android through Chrome's Add to Home Screen if offered. No native APK is included.

## Run locally
Python 3.11+; `pip install -r requirements.txt`; `python app.py`; open http://localhost:8000. SQLite persists locally in manapp.sqlite3. For production, configure DATABASE_URL to a dedicated PostgreSQL instance and set a strong random SECRET_KEY, PLATFORM_KEY (used only by the operator to set subscription expiry via POST /subscription with valid CSRF, code and expires), TLS and backups. Never commit credentials.

## Pilot limitations
Render free filesystem is ephemeral; do not enter real or sensitive information until durable production storage is configured. Giving is manual reconciliation only: no money is moved. Receipts are printable acknowledgements. Weekly statements are manually generated; push notifications, automated billing, receipt email, media upload, gateway certification, and native APK remain to be implemented. Security and privacy review, rate limiting, audit logs, recovery, and full acceptance testing are required before production.

## Church hub update
Open Church hub & QR ID from the signed-in dashboard. Includes family/baptism records, searchable directory CSV, printable QR photo IDs, duplicate-safe attendance, church website publishing, event/group registration, media posts, external HTTPS broadcast links, private Knock for Help and giving CSV. Android: open the HTTPS deployment in Chrome and use Install app / Add to Home screen. Camera scanning requires BarcodeDetector support; printed code works as a fallback. No native APK, embedded live video rooms, SMS/push delivery, automated scripture scheduling or payment gateway in this release. Public site content is intentionally public when enabled; use test data only until production hardening. Run `python -m unittest -v test_hub` for automated smoke tests.

## Connected church services
The signed-in dashboard now links to Giving, alerts & live rooms. Automatic in-app scripture, event notices, personal celebrations and read receipts work without external services. Optional Paynow checkout, web push and SMS require production configuration and provider testing. Video uses embedded YouTube and external Jitsi rooms. See [production activation](PRODUCTION.md).
