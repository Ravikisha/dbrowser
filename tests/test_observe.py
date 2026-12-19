import json
import sys

from dbrowser.cli import main
from dbrowser.observe import diff
from dbrowser.rank import top_k


def test_observe_json(site_url, monkeypatch, capsys):
    monkeypatch.setenv("DB_PROFILE_DIR", "")
    monkeypatch.setattr(sys, "argv", ["dbrowser", "observe", f"{site_url}/index.html", "--json"])
    main()
    captured = capsys.readouterr()
    elements = json.loads(captured.out)
    assert "elements" in captured.err
    # the estimate is for the text the model would get, not for the JSON that was printed
    est = int(captured.err.split("~")[1].split(" tokens")[0])
    assert est > 0
    assert all(set(e) == {"ref", "role", "name", "href", "context"} for e in elements)
    home = next(e for e in elements if e["name"] == "Home")
    assert isinstance(home["ref"], int)
    assert home["role"] == "link" and home["href"] == "index.html"
    assert not any(e["name"] == "Hidden button" for e in elements)


def test_observe_json_keeps_goal_filter(site_url, monkeypatch, capsys):
    monkeypatch.setenv("DB_PROFILE_DIR", "")
    monkeypatch.setenv("DB_TOP_K", "1")
    monkeypatch.setattr(sys, "argv", ["dbrowser", "observe", f"{site_url}/index.html", "--goal", "Cart", "--json"])
    main()
    elements = json.loads(capsys.readouterr().out)
    assert [e["name"] for e in elements] == ["Cart"]


async def test_extractor_filters_and_ids(driver, site_url):
    await driver.goto(f"{site_url}/index.html")
    await driver.settle()
    obs = await driver.observe()
    names = [e.name for e in obs.elements]
    assert "Search" in names
    assert "Search products" in names
    assert "Shadow newsletter" in names  # open shadow DOM
    assert "Hidden button" not in names  # display:none
    assert "Invisible button" not in names  # visibility:hidden
    assert "Covered button" not in names  # occluded
    footer = next(e for e in obs.elements if e.name == "Footer about link")
    assert not footer.in_viewport
    assert "(offscreen)" in footer.line()

    # ids stable on the same document
    again = await driver.observe()
    assert [(e.id, e.name) for e in again.elements] == [(e.id, e.name) for e in obs.elements]


async def test_diff_and_compactness(driver, site_url):
    await driver.goto(f"{site_url}/index.html")
    await driver.settle()
    a = await driver.observe()
    box = next(e for e in a.elements if e.role == "searchbox")
    await driver.type(box.id, "laptop")
    b = await driver.observe()
    d = diff(a, b)
    assert d.startswith("~ ") and 'value="laptop"' in d
    assert diff(b, b) == "(no visible change)"
    assert a.fingerprint() != b.fingerprint()  # value is part of state
    text = b.serialize()
    assert len(text) // 4 < 300  # whole page well under 300 tokens


async def test_settle_waits_for_late_render(driver, site_url):
    await driver.goto(f"{site_url}/results.html?q=laptop")
    await driver.settle()
    obs = await driver.observe()
    names = [e.name for e in obs.elements]
    assert "Laptop Pro 14" in names and "Laptop Air 13" in names
    assert "Phone X" not in names


async def test_rank_prefers_goal_terms(driver, site_url):
    await driver.goto(f"{site_url}/results.html?q=laptop")
    await driver.settle()
    obs = await driver.observe()
    top = top_k(obs.elements, "open the Laptop Pro 14 product", 1)
    assert top[0].name == "Laptop Pro 14"


async def test_screenshot_is_downscaled_jpeg(driver, site_url, cfg):
    await driver.goto(f"{site_url}/index.html")
    jpg = await driver.screenshot()
    assert jpg[:2] == b"\xff\xd8"
    import io

    from PIL import Image

    assert Image.open(io.BytesIO(jpg)).width <= cfg.screenshot_max_width


async def test_diff_reports_new_text(driver, site_url):
    await driver.goto(f"{site_url}/product.html?name=Laptop%20Pro%2014")
    await driver.settle()
    a = await driver.observe()
    btn = next(e for e in a.elements if e.name == "Add to cart")
    await driver.click(btn.id)
    await driver.settle()
    b = await driver.observe()
    assert "new text: Added to cart: Laptop Pro 14" in diff(a, b)
