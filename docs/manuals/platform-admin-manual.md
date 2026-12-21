# SanctumSure: guide for platform administrators

This guide is for the people who run SanctumSure: platform super administrators, support administrators and regulatory administrators. Deployment, backups and incident handling are in `docs/06-deployment-and-operations.md`.

## 1. Roles

| Role | Can do | Can't do |
|---|---|---|
| Platform super administrator | Everything in platform administration: plans and prices, customers' subscriptions and invoices, support | Approve regulatory rules (kept separate on purpose) |
| Platform support administrator | Work the support queue, view the platform overview and customer list (names, plans, counts) | Open any church's records, change plans or billing |
| Regulatory administrator | Propose and approve rule-set versions, review regulatory updates, maintain knowledge entries | Approve a rule they proposed (two different people are needed) |

All three roles must use two-step verification.

## 2. Platform administration

Go to *Platform administration*.

**Overview.** Shows:

- customers (churches, denominations, adviser practices, demo churches);
- people signed in during the last 30 days;
- subscriptions by status and plan, monthly recurring revenue, payments in the last 30 days, and trials ending soon;
- documents stored, storage and AI use this month;
- registration applications by status;
- the support queue and database size.

The overview gives totals only; it never opens a church's records. Server response times and error rates come from the monitoring service.

**Customers.** Lists each paying organisation with its plan, status and usage against its limits; "over limit" is highlighted. You can search and export to CSV. Choose *Manage* to:

- **Set the subscription** for customers paying by invoice or bank transfer: plan, monthly or yearly, status, and trial end or paid-until date. A written reason is required, and it goes in the audit log.
- **Record an invoice**, then *Mark paid* when the money arrives.

Card customers can't be changed here; changes happen in Stripe and arrive automatically.

**Plans.** Edit each plan's name, monthly and yearly price, trial length, limits (people, churches, storage in MB, AI document readings and AI answers a month; leave a limit empty for unlimited), features list, Stripe price ids, and whether it's offered. Changes apply to existing customers on that plan straight away. Changing a price here doesn't change existing Stripe subscriptions.

**When a plan lapses**, the customer keeps read and download access to everything. Adding people or churches, uploading and AI use are paused until the plan is active again.

## 3. Switching on card payments (Stripe)

1. In Stripe, create a product for each plan with a monthly and a yearly price.
2. Paste the price ids on the Plans tab.
3. Add a webhook endpoint `https://<your domain>/api/billing/webhook` for `checkout.session.completed`, `customer.subscription.*` and `invoice.*`.
4. Set `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET` on the server and restart.

Test the full cycle in Stripe test mode first: trial, checkout, renewal, failed payment and cancellation. VAT and Stripe Tax settings are a business decision to make before going live.

## 4. Support queue

Go to *Help and Support*. Requests arrive with a category and urgency, and you get a notification for each new one.

- Assign requests to a colleague and set the priority and status (*open*, *waiting for the customer*, *resolved*, *closed*).
- **Internal notes** are seen only by the support team. The database hides them from customers.
- You see the request, not the church's records. If you need to look at records, ask the church to grant time-limited access or to share what's needed.

## 5. Regulatory rules and knowledge

- **Rules** (thresholds, dates, qualifying denominations, reminder schedules) are stored as versioned, effective-dated rule sets. Go to *Regulatory rules* to propose a new version with its source and effective date. A **different** regulatory administrator must approve it before it takes effect. Old versions are kept, and each eligibility result records which version it used.
- **Regulatory updates:** SanctumSure checks monitored GOV.UK pages. A change creates an update showing what changed. Explain the change, set its effective date and the areas it affects, then mark it reviewed or dismiss it. If the change affects a rule, propose a new rule version linked to the update. To tell churches, use *Ask affected churches to check*.
- **Knowledge entries** are SanctumSure's summaries of official sources, used by *Ask about charity rules*. Corrections create a new version. Before launch, read every entry against its source and confirm it.

**AI never changes a rule or a knowledge entry.**

## 6. Security habits

- Use your own account; never share sign-ins.
- Keep the number of super administrators small.
- Review login history (*Administration* → people) for unusual sign-ins.
- Rotating secrets and handling breaches are covered in `docs/06-deployment-and-operations.md`, sections 6 and 8.
- Demonstration data is flagged "demo" everywhere. Never seed demo data in production.
