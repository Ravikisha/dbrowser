"""Time-of-check / time-of-use: an id that was checked must still point at the element that was checked.

Page script can move the data-dbid attribute (or rewrite an element) after the agent observed and approved it and
before the action runs. Every action by id carries the identity that was observed; the page-side code refuses the
action (StaleElementError, nothing done) when the element holding the id no longer matches. See docs/threat-model.md.
"""

import pytest

from dbrowser.actions import Action
from dbrowser.agent import execute_action
from dbrowser.browser.page import StaleElementError
from dbrowser.observe import Element

SWAP = """() => {
  const a = document.getElementById('add'), b = document.getElementById('buy');
  const t = a.getAttribute('data-dbid'); a.setAttribute('data-dbid', b.getAttribute('data-dbid')); b.setAttribute('data-dbid', t);
}"""


async def open_page(driver, site_url):
    await driver.goto(f"{site_url}/toctou.html")
    await driver.settle()
    return await driver.observe()


def by_name(obs, name):
    return next(e for e in obs.elements if e.name.startswith(name))


async def msg(driver) -> str:
    return await driver.page.inner_text("#msg")


async def test_swapped_id_is_refused_and_nothing_is_clicked(driver, site_url):
    obs = await open_page(driver, site_url)
    add = by_name(obs, "Add to cart")
    await driver.page.evaluate(SWAP)  # the id of "Add to cart" now sits on "Buy now"
    with pytest.raises(StaleElementError, match="page changed"):
        await driver.click(add.id, expect=add.identity())
    assert await msg(driver) == ""


async def test_swapped_back_and_forth_matches_only_while_it_is_right(driver, site_url):
    obs = await open_page(driver, site_url)
    add = by_name(obs, "Add to cart")
    await driver.page.evaluate(SWAP)
    with pytest.raises(StaleElementError):
        await driver.click(add.id, expect=add.identity())
    await driver.page.evaluate(SWAP)  # moved back: the id is on the checked element again
    await driver.click(add.id, expect=add.identity())
    assert await msg(driver) == "Added to cart"


async def test_counter_text_may_change(driver, site_url):
    obs = await open_page(driver, site_url)
    cart = by_name(obs, "Cart (1)")
    await driver.page.evaluate("document.getElementById('cart').textContent = 'Cart (12)'")
    await driver.click(cart.id, expect=cart.identity())
    assert await msg(driver) == "Opened cart"


@pytest.mark.parametrize(
    "mutation",
    [
        "document.getElementById('add').textContent = 'Buy now'",
        "document.getElementById('add').setAttribute('aria-label', 'Add to cart'); document.getElementById('add').textContent = 'Buy now'",
        "document.getElementById('cart').setAttribute('href', '/checkout/pay')",
        "document.getElementById('add').setAttribute('role', 'link')",
    ],
)
async def test_element_rewritten_in_place_is_refused(driver, site_url, mutation):
    obs = await open_page(driver, site_url)
    el = by_name(obs, "Cart (1)") if "'cart'" in mutation else by_name(obs, "Add to cart")
    await driver.page.evaluate(mutation)
    with pytest.raises(StaleElementError):
        await driver.click(el.id, expect=el.identity())
    assert await msg(driver) == ""


async def test_change_during_the_click_is_blocked(driver, site_url):
    """Page script renames the button on pointerdown, before the click event: the guard blocks the click."""
    obs = await open_page(driver, site_url)
    add = by_name(obs, "Add to cart")
    await driver.page.evaluate(
        "window.addEventListener('pointerdown', () => { document.getElementById('add').textContent = 'Buy now'; }, true)"
    )
    with pytest.raises(StaleElementError, match="during the click"):
        await driver.click(add.id, expect=add.identity())
    assert await msg(driver) == ""


async def test_moving_the_id_after_the_check_cannot_redirect_the_click(driver, site_url):
    """The handle pins the checked node: swapping the attribute while the click is under way hits the checked element."""
    obs = await open_page(driver, site_url)
    add = by_name(obs, "Add to cart")
    await driver.page.evaluate(f"window.addEventListener('pointerdown', ({SWAP}), true)")
    await driver.click(add.id, expect=add.identity())
    assert await msg(driver) == "Added to cart"


async def test_type_and_select_refuse_a_swapped_id(driver, site_url):
    obs = await open_page(driver, site_url)
    note, size = by_name(obs, "Gift note"), by_name(obs, "Size")
    await driver.page.evaluate(
        """() => {
        for (const [x, y] of [['note', 'coupon'], ['size', 'ship']]) {
          const a = document.getElementById(x), b = document.getElementById(y);
          const t = a.getAttribute('data-dbid'); a.setAttribute('data-dbid', b.getAttribute('data-dbid')); b.setAttribute('data-dbid', t);
        }
    }"""
    )
    with pytest.raises(StaleElementError):
        await driver.type(note.id, "hello", expect=note.identity())
    with pytest.raises(StaleElementError):
        await driver.select(size.id, "Large", expect=size.identity())
    assert await driver.page.eval_on_selector("#coupon", "e => e.value") == ""
    assert await driver.page.eval_on_selector("#ship", "e => e.value") == "Standard"
    await driver.type(note.id, "hello")  # no identity given (direct driver use): unchecked, as before


async def test_unchanged_page_acts_normally(driver, site_url):
    obs = await open_page(driver, site_url)
    note, size, add = by_name(obs, "Gift note"), by_name(obs, "Size"), by_name(obs, "Add to cart")
    await driver.type(note.id, "hello", expect=note.identity())
    await driver.select(size.id, "Large", expect=size.identity())
    await driver.click(add.id, expect=add.identity())
    assert await driver.page.eval_on_selector("#note", "e => e.value") == "hello"
    assert await driver.page.eval_on_selector("#size", "e => e.value") == "Large"
    assert await msg(driver) == "Added to cart"


async def test_execute_action_requires_an_observed_element(driver, site_url):
    obs = await open_page(driver, site_url)
    add = by_name(obs, "Add to cart")
    await execute_action(driver, Action("click", ref=add.id, source="decision"), add, require_observed=True)
    assert await msg(driver) == "Added to cart"
    with pytest.raises(StaleElementError, match="not in the last observation"):
        await execute_action(driver, Action("click", ref=9999, source="decision"), None, require_observed=True)


def test_identity_of_an_element():
    e = Element(3, "a", "link", "Cart (1)", (0, 0, 10, 10), href="/cart", vis=None)
    assert e.identity() == {"tag": "a", "role": "link", "name": "Cart (1)", "vis": "", "href": "/cart", "type": ""}
    assert Element(4, "iframe", "iframe", "x", (0, 0, 1, 1), cross_origin=True).identity() is None
