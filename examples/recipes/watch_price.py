"""Recipe: check a price every hour and get a webhook message only when it changes.

    python examples/recipes/watch_price.py http://example.com/product https://hooks.example.com/your-webhook

The webhook gets a Slack-style {"text": "..."} body. Schedules survive restarts. Remove it with DELETE /schedules/<id>.
"""

import sys

from _client import call

url = sys.argv[1]
webhook = sys.argv[2] if len(sys.argv) > 2 else None
sched = call(
    "POST",
    "/schedules",
    {
        "name": "price watch",
        "goal": "Find the current price of the product on this page",
        "start_url": url,
        "extract": "the price",
        "every_minutes": 60,
        "notify": "on_change",
        "webhook": webhook,
    },
)
print("created schedule", sched.get("id"))
