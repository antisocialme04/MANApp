# MANApp production activation

Web deployment is a pilot; the current free Render SQLite filesystem is ephemeral. Do not use real member details or money until durable storage, backups, access controls and an independent security review have been completed.

## Configure integrations on Render (never in public GitHub)
- DATABASE_URL: dedicated persistent PostgreSQL. Migrate existing pilot data intentionally, verify backups and restore. No unrelated database reuse.
- SECRET_KEY: stable high-entropy random key. PLATFORM_KEY: separate high-entropy operator key if subscription changes are needed.
- MANAPP_PUBLIC_URL: HTTPS base URL of this deployment.
- MANAPP_PAYNOW_CHURCHES: JSON keyed by actual church database ID; each value has id, key, and currency (USD). Confirm the merchant account is USD, belongs to the correct church, and is authorized for live payments. Do not put test credentials into a real-money setup. Paynow remains disabled unless PostgreSQL and a stable secret are configured. Initiation, webhook signature verification, amount/reference match, authenticated polling and refund/dispute status handling are implemented; perform provider sandbox and reconciliation acceptance tests before using live credentials. No card details are stored. The redirect offers only payment channels enabled by the merchant.
- VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY, VAPID_SUBJECT: web push credentials. Private key is server-only. Generate and install as documented by pywebpush. Web push requires HTTPS and browser support.
- TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM, MANAPP_SMS_CHURCHES: authorized sender and comma-separated church IDs. Members must opt in. SMS may incur fees; do not configure without approval. Verify Zimbabwe route/sender rules with provider.
- Schedule flask --app app deliver-notifications once daily in a worker/cron sharing the same database and environment. Delivery is once per opted-in user/channel/day, with an attempt status; investigate uncertain failures before retrying. In-app scripture and reminders already work without a cron job.
- Video: publish a YouTube live/sermon link for embedded viewing. Meeting rooms use Jitsi Meet, an external provider; its authentication, password, lobby, availability and limits apply. Not a self-hosted live video infrastructure. Do not use unauthenticated rooms for confidential care.
- Android: use Chrome install or GitHub Android APK workflow artifacts. Debug APK requires device acceptance testing before distribution.

Provider documentation:
https://developers.paynow.co.zw/docs/paynow/initiate_transaction/
https://developers.paynow.co.zw/docs/paynow/status_update/
https://developers.paynow.co.zw/docs/paynow/validating_hash/
https://www.twilio.com/docs/messaging/tutorials/how-to-send-sms-messages

## Tests
python -m unittest discover -v
The automated tests cover web workflows and local signature validation, not real money, SMS/push delivery or Android hardware. Configure proper privacy notices, rate limiting, recovery, audit logs, staff training and operational monitoring before production.
