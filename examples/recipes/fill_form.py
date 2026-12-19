"""Recipe: fill and submit a form (a harmless sign-up). Values come from your sentence, or are passed as slots.

python examples/recipes/fill_form.py http://127.0.0.1:8080/signup.html
"""

import sys

from _client import call, wait

url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8080/signup.html"
task = call(
    "POST",
    "/tasks",
    {
        "goal": "Fill the sign-up form and submit it",
        "start_url": url,
        "slots": {"first_name": "Ada", "email": "ada@example.com", "city": "London"},
        "mode": "auto",
    },
)
done = wait("tasks", task["id"])
print(done["status"], "-", done.get("answer") or done.get("summary") or "")
