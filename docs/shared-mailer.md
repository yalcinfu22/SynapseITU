# Shared SMTP adapter (WBS-1.1)

Construct `SmtpMailer(SmtpConfig(...))` at the worker boundary and inject the `Mailer` protocol. The worker calls `await mailer.send(to, subject, text)` after its database transaction commits. The recipient is one bare ASCII mailbox. The subject is a single line and the body is plain text.

| Configuration | Policy |
| --- | --- |
| `host`, `port`, `sender` | Set explicitly for the approved relay. |
| `security="tls"` | Implicit TLS with certificate and hostname verification. |
| `security="starttls"` | Mandatory verified STARTTLS before authentication or delivery. |
| `security="mailpit"` | Isolated development only. Use `mailpit:1025` on the Compose network or a loopback instance, with no credentials. |
| `username`, `password` | Supply both or omit both. Load credentials from secret management at the composition boundary. |
| `timeout` | Socket timeout in seconds, default 10, maximum 60. The async caller waits at most six times this value for an admitted send. |

Blocking SMTP work runs off the event loop with at most four concurrent operations per process. Saturation returns `MailDeliveryError`. A cancelled caller or timeout retains the slot until the underlying operation ends. SMTP failures are reported as sanitized `MailDeliveryError` messages. Invalid configuration or messages raise `ValueError`. Keep recipients, message content and credentials out of worker logs and traces.

The adapter attempts delivery once. Verification and recovery workers own durable retries, deduplication and terminal handling. Treat an uncertain acknowledgement as possible delivery. Tests can inject a fake `Mailer`. Live Mailpit execution is pending.
