# Remaining release work

The existing MVP includes shopping, COD checkout, stock management, fulfilment, delivery, customer
and staff accounts, customer support, published help, and authorized AI assistance. Vercel frontend
configuration, an explicit backend-free Preview mode, hosted API startup, and worker definitions are
implemented. The remaining work is deployment acceptance against real services.

| Priority | Work                                     | Completion evidence                                                                                                                                             |
| -------- | ---------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1        | Target-environment PostgreSQL acceptance | Re-run every selected integration against the intended disposable deployment target, including contention, reservations, checkout retries and lifecycle changes |
| 2        | Complete deployed-stack journeys         | Images build, services become healthy, and customer/staff workflows pass through Nginx with real application data                                               |
| 3        | Live AI and SMTP                         | Configured providers generate grounded answers and deliver verification, recovery, invitation, and email-change messages                                        |
| 4        | Worker operation                         | Email outbox, pending-order expiry, and media maintenance run under the target environment's supervisor or scheduler                                            |
| 5        | Transport and recovery                   | TLS, secure cookies, monitoring, media persistence, verified database/media restoration, and application rollback                                               |
| 6        | Usability and release review             | Broader responsive checks, keyboard and screen-reader testing, measured performance targets, and operator acceptance                                            |

Automated source, backend, build, startup, and isolated browser checks are described in
[testing](TESTING.md). Controlled browser fixtures do not replace live transaction or provider
evidence.

Online payments, coupons, delivery-route optimization, support attachments, external messaging
channels, and autonomous commerce writes remain outside the MVP scope. PostgreSQL setup and live
database acceptance are separate from source cleanup and publication.
