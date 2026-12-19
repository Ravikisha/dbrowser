"""Recipe: three agents add three different products to the cart at the same time (one task per line).

    python examples/recipes/parallel_cart.py http://127.0.0.1:8080/index.html
"""

import sys

from _client import call, wait

url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8080/index.html"
lines = "\n".join(
    f"Open {url}, type '{q}' in the search box, search, open the {name} and add it to the cart"
    for q, name in (("mouse", "Wireless Mouse"), ("keyboard", "Mechanical Keyboard"), ("hub", "USB-C Hub"))
)
team = call("POST", "/teams", {"goal": lines, "mode": "auto", "max_agents": 3})
done = wait("teams", team["id"])
print(done["status"], [m["status"] for m in done["members"]])
print("cost $%.4f" % (done.get("usage", {}).get("cost_usd") or 0))
