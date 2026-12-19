# Demo shop

A tiny static shop (search, results, product, cart) for trying dbrowser safely. Nothing leaves your machine.

```bash
python -m http.server 8080 --directory examples/demo-shop
python -m dbrowser.cli run "Search for laptop and add the Laptop Pro 14 to the cart" http://127.0.0.1:8080/index.html --headed
```
