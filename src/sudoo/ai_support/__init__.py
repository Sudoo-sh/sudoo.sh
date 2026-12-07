"""AI support: an investigator for a ticket on a branch. It reads the ticket and the branch's code and reports what it
found. It has no tool that changes anything.

This package is the panel's side of the data and the rules. What runs an investigation (the loop, the AI proxy that
adds the key and counts tokens, the sandbox) comes in later parts; until then a ticket is stored and waits.

    tickets.py   storage "ai_support_tickets": asking, idempotency by external reference, cancelling, the timeline,
                 who sees what (the leads-first report)
    limits.py    the per-token, per-company, per-group and per-person limits, and the monthly cap

Everything is off by default (AI_SUPPORT_ENABLED), needs a model and a key, and sets no price: a price is not set.
The API is in web/v1/support_ai.py (docs/PANEL_API.md).
"""
