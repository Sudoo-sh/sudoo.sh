# Workflow: Selling (orders, demos, subscriptions, suggestions)

[العربية](15-selling.ar.md) · [All workflows](README.md)

**Goal:** take a customer's order through its approvals before anything is installed, book demos with a free
specialist, follow each customer's subscription to its end, and collect ideas from your own people.

**Who can do it:** each part has its own permission, so people see only what they need.

| Part | Who |
| :--- | :--- |
| Orders | members of an approval layer (finance or technical) see their own layers' orders; `orders.manage` (super admins and administrators) enters orders, sets the layers and sees everything |
| Demos | `demos.manage` books demos and sets the specialists; a specialist sees the demos booked for them |
| Subscriptions | `subscriptions.manage` |
| Suggestions | everyone of the company; leads (`suggestions.manage`, or named on the Suggestions page) answer. Client accounts never see it |

> **Selling needs the panel to be linked to Sudoo.sh.** Without a valid lease from the hub, orders, bookings and
> subscriptions keep working for `SALES_LEASE_GRACE_HOURS` (72 hours by default), then become read-only until the
> panel hears from Sudoo.sh again. Running instances always keep running, and nothing is paused or uninstalled because
> the lease is missing.

## Orders and their approval chain
1. An order arrives from the store, or someone with `orders.manage` opens **Orders** and chooses **New order**: the
   customer company, the client account of its head (who gets the subscription e-mails), the Solution and its sold
   modules, the project and branch, and the payment and terms (amount, monthly, yearly, 2 years or lifetime).
2. The order waits for the first **finance** layer. Its members get an e-mail and see the order with the payment and
   terms only, not the technical part.
3. A finance member opens the order and chooses **Approve**, or **Return** with a reason. A returned order goes back to
   whoever entered it, who corrects it and chooses **Send again**: it starts again at the first layer.
4. After every finance layer approved, the order waits for the **technical** layers (team lead, tech lead). Their
   members see the modules, the project and the branch, never the payment, and only for projects they can see.
5. When the last layer approves, the panel installs the sold modules on the branch's instance, with a backup first
   (`ORDERS_INSTALL_ON_APPROVAL`; off: an administrator chooses **Install now**). The customer's subscription starts.

An order can name a **Product** instead of listing modules: its modules for the branch's Odoo version are sold, and
installing adds the Product to the branch first. Orders from the store also show the **priced options** chosen, and:

- a **Free trial** skips the finance layers (nothing to pay) and waits for the technical layer; **Trial ends** shows
  the end of its last day, when its subscription ends too;
- an **Update** moves a customer's subscription to a newer version of its Product: finance, then technical, then a
  backup and the newer code. The instance must already run that Odoo version (upgrade the database first).

The order's **Subscription** is the panel's subscription id the store uses for renewals and updates.

Nothing is installed before the last approval. Every step (who, when, which layer, the reason) is in the order's
history and in the audit log. If two people answer the same order at the same moment, the first answer counts and the
second person is told the order changed. By default one person approves one layer only
(`ORDERS_SEPARATE_APPROVERS`).

## Approval layers
Follow **Approval layers** from **Orders** to Selling settings. People with `orders.manage` set the layers: a name, finance or technical, and the accounts in it. Every
finance layer comes before every technical layer, with at least one of each and at most six. Only the panel's own
people can be members; client accounts cannot. A member needs no other permission: being in a layer is enough to see
its orders.

## Book a demo
1. A customer asks for a demo of a Solution in the client portal (**Book a demo**), or the request arrives from the
   store, or someone with `demos.manage` enters it on **Demos**. The people who book demos get an e-mail.
2. On **Demos**, choose **Book** on a waiting request. Set **Starts** and **Ends** (date and time, in the panel's time
   zone `TIMEZONE`; Ends follows Starts and keeps the length). Suggested free times under the field are shortcuts.
3. Choose one or several specialists: each shows whether they are free then, or busy (with the times of the other
   demo) or outside their working hours. Then **Book**. The customer gets a confirmation with your company's name and
   logo, the booked time and a calendar file (.ics); the specialist gets the same file. Reminders follow
   (`DEMO_REMINDER_HOURS`, 24 and 1 hours before by default).
4. Choose **Move** to book another time (the calendars are updated), **Done** after the demo, or cancel it with a
   reason (the customer is told).

Two bookings at the same moment never give one specialist two demos at once: the panel checks again when it saves.
Only the name and the e-mail are required for a request. A request without a Solution reads "Odoo" in the queue, the
e-mails, the calendar file and the audit log (or the Product's or the branch's name when it has one).
While booking, **Demo instance** chooses where the demo's Odoo comes from (`DEMO_SOURCES` turns each choice on or off;
all three by default):
- **From the Product** (when the request names one): a development instance of the Product's newest version, with its
  modules and its own starter data (else Odoo's sample data), in the project of the Product's repository.
- **From a branch**: pick a project you may see, a branch and a version (the branch's own by default). The same rules
  as for any new instance apply: you need the right to create instances there, a locked or closed branch and a
  production branch are refused, and so are the instance limits and capacity. A project shut to you (closed or
  locked by its client) is not offered, and a booking from it is refused. Sample data.
- **Plain Odoo**: a development instance of the version and edition you pick, in a new plain project called
  **Demo** and the demo's name. Sample data.
The request then shows **Demo instance** with a link to it. It is deleted after `DEMO_INSTANCE_DAYS` (7 by default). If
it cannot be made (the Product is archived, the server is at its limits), the demo is booked without it and the audit
log says why. A choice that is refused (turned off, no right, a locked branch) books nothing and says why.

**Demos** has two tabs when there are demo instances, or the panel can make them: **Demo instances** (each instance
made for a booked demo, with its Product, project and status) and **Booking requests**. When a demo instance is ready,
the customer gets one e-mail, **Your demo is ready** (in the language of their request), with its address, when it
ends, a note that outgoing e-mail is off inside the demo and an **Open my demos** button. `DEMO_READY_EMAIL` turns it
off.

## Specialists and working hours
On **Demos**, people with `demos.manage` list the specialists and their working hours, written like
`mon-fri 09:00-17:00` or `sun-thu 08:00-12:00, sun-thu 13:00-16:00`. A specialist without hours of their own uses
`DEMO_WORKING_HOURS`. Your company's name and logo for these e-mails are set on **Orders** (a PNG or JPEG of at most
40 KB).

## Subscriptions
**Subscriptions** lists until when each customer may use what it bought. A subscription starts when its order is
installed; you can also enter one for a customer who bought earlier. Its end is always the **end of its last day** in
the panel's time zone: a subscription that ends on 30 November ends at 23:59:59 that day for everyone.

Before the end, the head of the customer company gets reminders: one week and half a week before
(`SUBSCRIPTION_REMINDER_DAYS`, 7 and 3.5 by default), then one every day (`SUBSCRIPTION_DAILY_REMINDERS`). Each
reminder is sent once, even if the panel checks twice; a panel that was switched off for a while sends only the latest
one that is due. Choose **Change the last day** to move the end (reminders start again for the new day), or **Stop
following** when it ended another way (nothing is uninstalled).

### Renewing, reactivating and company heads
- **Renew** (before the end): a new term starts at the old end, with no gap. Staff choose **Renew** with a reason; a
  paid renewal arrives as an order and goes through the approval layers first.
- **Reactivate** (after the end, for `SUBSCRIPTION_RETENTION_DAYS`, 30 by default): a backup first, then the sold
  modules are installed again and the instance started. After that window, reactivation is refused and a new order is
  needed.
- **Company heads**: on **Subscriptions**, choose for each project which client accounts lead the customer company (at
  most two by default). They get the e-mails and the "subscription ended" page. Without one, the client account on the
  order leads.

## The end of a subscription
At the end of the last day the panel:
1. takes a backup of the instance, always first;
2. then uninstalls the sold modules, pauses the instance, or both (`SUBSCRIPTION_END_ACTION`);
3. e-mails the head of the customer company, with your contact details.

Each step is recorded, so a retry after a failure never backs up or uninstalls twice; after three failed attempts the
subscription waits for an administrator. In the client portal the head sees a **Your subscription ended** page with
whom to contact; the other client accounts of the project see a short notice only.

## The Suggestions board
Everyone of your company can open **Suggestions**, add an idea (a feature, a Product, starter data or anything else),
vote for the ideas they want (one vote each) and comment. Leads set the status (new, planned, done, declined) with a
reply everyone sees. The author can change or delete their idea while it is new. The board is for your own people
only: client accounts never reach it. `SUGGESTIONS_ENABLED` turns it off.

## What you see when it worked
- An order's history ends with the last layer's approval and its status is **Installed**.
- The customer has the confirmation e-mail with the calendar file, and the demo is under **Booked**.
- An ended subscription shows **Backed up · Modules removed** under its status.

## Common problems
- **"This order waits for another layer."** It is not your layer's turn yet, or you approved another layer of the
  same order already.
- **"Someone else answered this order a moment ago."** Another member answered first; the order is shown again.
- **"Nobody is free that day."** No specialist works that day, or they are all booked: choose another day.
- **"Selling ... read-only."** The panel has not heard from Sudoo.sh for longer than the grace period. Check
  **Settings, Plan**.
