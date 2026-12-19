"""Recipe: pull product names and prices from a page into a CSV.

    python -m http.server 8080 --directory examples/demo-shop &
    python -m dbrowser.cli serve &
    python examples/recipes/extract_prices.py http://127.0.0.1:8080/index.html
"""

import sys

from _client import call

url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8080/index.html"
res = call("POST", "/extract", {"url": url, "instruction": "every product with its name and price", "columns": ["name", "price"]})
sys.stdout.write((res.get("csv") or str(res)).replace("\r\n", "\n"))
