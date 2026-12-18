# The Gateway (Reverse Proxy)

**In one sentence:** the gateway is a small program that stands in front of every instance, passes each visit on to
Odoo, and because it sees every visit, it can notice when an instance is unused and wake it when someone comes back.

---

## Contents

1. [An everyday comparison](#1-an-everyday-comparison)
2. [What a reverse proxy is](#2-what-a-reverse-proxy-is)
3. [What the gateway does](#3-what-the-gateway-does)
4. [Example: a visit to a paused instance](#4-example-a-visit-to-a-paused-instance)
5. [Where it runs: its own container](#5-where-it-runs-its-own-container)
6. [Why Odoo needs proxy_mode](#6-why-odoo-needs-proxy_mode)
7. [Why the panel has its own](#7-why-the-panel-has-its-own)
8. [Seamless updates: switching to new code](#8-seamless-updates-switching-to-new-code)
9. [Upgrades: holding visitors for a moment](#9-upgrades-holding-visitors-for-a-moment)

---

## 1. An everyday comparison

A hotel receptionist stands between guests and rooms. Guests never walk into a room directly: they ask at the desk,
and the receptionist sends them up. Because every guest passes the desk, the receptionist knows which rooms are in
use, can say "one moment, the room is being prepared", and can refuse a room that is closed.

The gateway is that receptionist; each instance's Odoo is a room.

---

## 2. What a reverse proxy is

A **reverse proxy** receives requests meant for another program and forwards them to it, then passes the answer
back. The visitor only ever talks to the proxy.

![A reverse proxy](../images/reverse-proxy.svg)

Well-known reverse proxies are nginx, Apache and Caddy. Ours is a few hundred lines of Python (`gateway.py`, built
on aiohttp), because it needs to do things those do not do on their own.

---

## 3. What the gateway does

There is one gateway port per instance. With `EXPOSURE=direct` (the default of new installations) it listens on every
interface and speaks https with the panel's own certificate, for an instance that has no name yet; named visits
arrive on ports 80 and 443. With `proxy` it listens on `PROXY_LISTEN` for your proxy, with `tunnel` on `127.0.0.1` for
the instance's connector ([Public addresses](PUBLIC_ADDRESSES.md)). For every request:

| Step | Why |
| :--- | :--- |
| Records the time of the visit | Instances without visits for 6 hours are paused. |
| Removes the panel's cookie, if the browser sent one (in any of its `Cookie` headers), and stops Odoo from setting a cookie with that name | The panel's session must never reach an instance. |
| Removes hop-by-hop headers (`Connection`, `Upgrade`, `Transfer-Encoding`, ... and any header named in `Connection`), both ways | They describe one connection, not the request; passed on, they can confuse Odoo about where a request ends. |
| Appends the visitor's address to `X-Forwarded-For` and sets `X-Forwarded-Proto` and `X-Forwarded-Host` itself | Odoo believes the last address of `X-Forwarded-For`. That is the address the connection comes from (`direct`, `host-ports`), or the one reported by what is in front (the proxy's `PROXY_CLIENT_IP_HEADER`, the tunnel's `CF-Connecting-IP`): never one the visitor typed, so Odoo's sign-in limits per address cannot be dodged. |
| Forwards the request to the instance's Odoo, passing the body on piece by piece as it arrives, and the answer the same way | Large uploads and downloads never sit whole in memory. Bodies larger than `GATEWAY_MAX_UPLOAD_MB` are refused (`413`), and one that stops arriving for `GATEWAY_IDLE_TIMEOUT_SECONDS` is given up (`408`). |
| Closes a connection that has not sent its request headers within `GATEWAY_HEADER_TIMEOUT_SECONDS`, and answers `503` to new connections beyond `GATEWAY_MAX_CONNECTIONS` (this instance) or `GATEWAY_MAX_CONNECTIONS_TOTAL` (all instances) | Slow or idle connections cannot use up the gateway's open files. |
| Keeps WebSocket connections open both ways, each message up to `GATEWAY_WEBSOCKET_MAX_MESSAGE_MB` | Odoo's live updates (chat, notifications) work; one visitor cannot make the gateway hold a huge message. |
| Reuses its connections to Odoo (keep-alive) | No new connection per request. |
| On a production instance with access rules (beta): refuses visitors outside the allowed countries or addresses with a `403` page, unless the path is an exception or the browser has the panel's pass | Only the right people reach the back office ([Administrator Guide](../ADMIN_GUIDE.md#31-production-access-rules-beta)). |
| If Odoo does not answer: asks the panel to start the instance (once), answers "Starting up" (`503`, `Retry-After: 4`); "Starting soon" while the panel cannot be reached, asking again every few seconds. The page shows the job's current step and progress, from `/__sudoo/status` | A paused instance wakes on the first visit. |
| If an update is running: answers "Update in progress" | Visitors see a clear message instead of an error. |
| If the instance is switched off: answers "Switched off" | Nothing is started. |
| With `EXPOSURE=direct`: answers the panel's own name on ports 80 and 443 with its certificate (and the server's own addresses, and the name until its certificate is issued, with the panel's own certificate) and forwards those visits to the web service on `127.0.0.1:PANEL_PORT`, cookies included, with the visitor's address in `X-Sudoo-Client-IP` (any copy the visitor sent is removed) | The server answers on 80 and 443 for the panel too; the panel counts sign-in limits by the visitor's real address. |
| With managed names and custom domains (`CUSTOM_DOMAINS=acme`): answers them on ports 80 and 443, picks the certificate by the name the browser asks for, serves the instance only when `Host` is that same name, redirects http to https and answers the ACME checks on port 80 | An instance can live at `https://erp.client.com` ([Administrator Guide](../ADMIN_GUIDE.md#19-custom-domains-and-certificates)); a renewed certificate is used at the next connection, without a restart. |

---

## 4. Example: a visit to a paused instance

```
 09:00:00  Visitor opens https://river-stone-apple.example.com/odoo
 09:00:00  Gateway: Odoo is not answering, instance is paused → start it (once), answer "Starting up"
 09:00:02  The page asks /__sudoo/status every 3 seconds, in place → step and progress update, nothing reloads
 09:00:05  ...
 09:00:31  /__sudoo/status: Odoo answers HTTP → "ready" → the page reloads once → the visitor sees Odoo
```

"Ready" means Odoo answered an HTTP request, not merely that its port accepted a connection (Docker accepts one
before Odoo listens). Browsers without JavaScript reload the page every 4 seconds instead. An API client gets the same
`503` with `Retry-After: 4` as plain text, and tries again.

---

## 5. Where it runs: its own container

The gateways run in their own container, `sudoo-gateway` (`GATEWAY_MODE=service`, the default), apart from the
panel's backend (`sudoo-panel`). Restarting or updating the panel then no longer takes the instances offline:

| While the panel is down | |
| :--- | :--- |
| A running instance | Answers as usual. Visits are recorded in `visits.json`; the panel takes them when it is back. |
| A paused instance | Answers "Starting soon"; the page asks again every 4 seconds, and the instance starts as soon as the panel is back. |
| A switched-off instance | Answers "Switched off". |
| Creating, deleting, settings | Wait for the panel. A change of a gateway setting reaches the gateway within 2 seconds of the panel being back. |

The gateway has no Docker access, no `.env` and none of the panel's data. It shares one folder with the panel,
`/opt/odoo/gateway`: the panel writes `routes.json` there (the instances, their ports, the gateway settings), the
gateway writes `visits.json`, and each serves a Unix socket for the other (the panel asks the gateway to reload its
routes and collects the request counts for the metrics; the gateway asks the panel to start a paused instance).
The [Architecture](../ARCHITECTURE.md#2-how-a-visit-reaches-odoo) page has the details.

**Why the gateway asks the panel to start an instance.** Starting needs Docker, and the Docker socket is root on the
server. Giving it to the one process that every visitor talks to would undo the point of separating it. Letting the
gateway start only the two containers of an instance would still be a way to Docker from the internet-facing
process, and would skip what the panel does first (apply the instance's current configuration and limits). So
waking waits for the panel; only paused instances are affected, and production instances never pause.

**When the gateway service is not running**, the panel serves the instances itself, exactly as it did before: at
once when the gateway stopped normally, after `GATEWAY_TAKEOVER_SECONDS` (10) when it stopped answering. Both open
the ports with `SO_REUSEPORT`, so a port changes hands without a moment where nobody listens, and visitors (or the
connectors, with `tunnel`) never notice. `GATEWAY_MODE=embedded` keeps the gateways in the panel for good.

---

## 6. Why Odoo needs proxy_mode

Without a proxy, Odoo sees the visitor directly. Behind the gateway, every request seems to come from `127.0.0.1`
over plain http. With `proxy_mode = True` in `odoo.conf`, Odoo reads the forwarded headers instead:

| Without `proxy_mode` | With `proxy_mode` |
| :--- | :--- |
| Every visitor's address is `127.0.0.1` (logs and security rules are useless) | The visitor's real address |
| Odoo thinks the visit is `http`, builds `http://` links and insecure cookies | `https://` links and secure cookies |

---

## 7. Why the panel has its own

| Option | Why not |
| :--- | :--- |
| nginx or Caddy | Cannot start a stopped Docker container by themselves, and do not report when an instance was last visited. |
| Keep every instance running | Not enough memory: about 1 to 1.5 GB per instance on a 3 GB server. |
| Odoo directly behind the public link | Same problem: a stopped Odoo cannot wake itself. |

Writing it with aiohttp keeps it small, streaming and able to hold many open WebSocket connections at once.

---

## 8. Seamless updates: switching to new code

Because every visit passes through the gateway, the panel can change where visits go without anyone noticing. A
[seamless update](../manual/16-seamless-updates.md) uses this to put new code live without a restart page:

1. The panel starts the new code as a second Odoo (the **candidate**) beside the running one, on two ports of its
   own (`ODOO_NEXT_PORT`, `ODOO_NEXT_GEVENT_PORT`), and checks it.
2. It moves the instance's **pointer**: from then on the gateway sends new visits to the candidate. The pointer has
   a **generation**, a number raised at every move. The panel writes it into `routes.json`, and the gateway service
   reports the generation it read. The panel waits for that confirmation before it goes on; a gateway service of an
   earlier version never confirms, so the panel moves the pointer back and restarts Odoo the usual way instead.
3. Requests already running on the old Odoo finish there (the gateway counts them, and the panel waits up to
   `SEAMLESS_DRAIN_SECONDS`). Open browser tabs keep a WebSocket to Odoo for live updates; the gateway closes the
   ones to the old Odoo with code 1012 ("the server restarts"), and the browser reconnects at once, to the candidate.
4. The instance's own Odoo restarts on the new code while the candidate serves, then the pointer moves back to it
   and the candidate is removed.

| What a visitor sees | |
| :--- | :--- |
| A page loading during the switch | It loads; from the old or the new code, whichever it reached. |
| An open tab | Its live connection drops and comes back within a second; the tab keeps working. Its JavaScript stays the old version until the page is reloaded. |
| Signing in | Sessions live in the shared files folder: nobody is signed out. |

When the panel serves the instances itself (embedded mode, or while the gateway service is down) it reads the
pointer at every visit, so the switch takes effect at once.

When the new code's `requirements.txt` files ask for other Python libraries, the panel installs them before it
starts the candidate, beside the libraries the running Odoo uses. Only the candidate uses the new ones until the
switch; the instance's own Odoo uses them from its restart in step 4. If pip fails, the update fails before the
switch and visitors stay on the old code.

---

## 9. Upgrades: holding visitors for a moment

An update that upgrades modules changes the database, so Odoo must stop while the upgrade runs on it. With the
upgrade mode `rehearse_then_hold` ([Seamless updates, Part 4](../manual/16-seamless-updates.md#part-4-updates-that-upgrade-modules))
the panel first rehearses the upgrade on a copy, and then asks the gateway to **hold** the instance while it applies
it for real:

1. The panel puts a **hold** on the instance's pointer (`"hold": {"since", "seconds", "minutes"}` in `routes.json`,
   with a new generation the gateway service confirms, as for a switch). Open WebSockets are closed with code 1012;
   the browser reconnects and waits like any visit.
2. A new visit does not go to Odoo: the gateway keeps it waiting and checks the pointer several times a second.
3. As soon as the panel releases the hold (the upgraded Odoo answers and passed its checks), every waiting visit goes
   on to Odoo as if nothing happened.
4. The hold lasts `SEAMLESS_HOLD_SECONDS` (20 by default), counted from its start. After that, the gateway answers at
   once with the **Updating, back in about N minutes** page (N is the rehearsal's time), in English or Arabic as the
   browser prefers, with HTTP status **503** and a `Retry-After` header (the time the upgrade is expected to take
   still, 5 seconds to an hour). API clients get the same as plain text. The page asks the status address every few
   seconds and opens Odoo by itself when it answers again.

| What a visitor sees | |
| :--- | :--- |
| A short upgrade (within the hold) | A page that takes a few seconds longer to load. |
| A longer upgrade | The **Updating** page, never a 502 or a connection error; then Odoo, by itself. |
| A page that was loading when the hold started | It finishes on the old Odoo before it stops (`SEAMLESS_DRAIN_SECONDS`). |

A gateway service of an earlier version does not know holds: visitors then get the usual "Update in progress" page
while Odoo is stopped, and the build notes that the hold was not confirmed.

