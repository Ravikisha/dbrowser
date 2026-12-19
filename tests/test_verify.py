from dbrowser.actions import Action
from dbrowser.observe import Observation
from dbrowser.verify import implies_navigation, implies_state_change, looks_confirmed, update_evidence


def obs(title="", lines=()):
    return Observation(url="http://x/", title=title, headings=[], elements=[], text_lines=list(lines))


def test_goal_classification():
    assert implies_state_change("Search for mouse and add it to the cart")
    assert implies_state_change("Submit the contact form")
    assert not implies_state_change("Find the price of the Wireless Mouse")
    assert not implies_state_change("Open the about page and read the headline")


def test_scroll_keeps_evidence_and_type_without_submit_proves_nothing():
    assert update_evidence(True, Action("scroll"), "(no visible change)") is True
    assert update_evidence(True, Action("type", text="a"), "~ [1] textbox value=a") is False
    assert update_evidence(False, Action("type", text="a", submit=True), "~ [1] x") is True


def test_click_without_change_is_no_evidence():
    assert update_evidence(True, Action("click", ref=1), "(no visible change)") is False


def test_new_page_needs_confirmation_text():
    c = Action("click", ref=1)
    assert update_evidence(False, c, "(new page)", obs("Product")) is False
    assert update_evidence(False, c, "(new page)", obs("Order", ["Thank you, your order was placed"])) is True
    assert looks_confirmed(obs("Saved")) and not looks_confirmed(obs("Home"))


def test_same_page_change_counts():
    assert update_evidence(False, Action("click", ref=1), "new text: Added to cart", obs()) is True


def test_navigation_goals_need_a_new_page():
    assert implies_navigation("Open the Laptop Stand from the home page")
    assert implies_navigation("Go to the pricing page")
    assert not implies_navigation("Add the mouse to the cart and open the cart")  # state change wins
    assert not implies_navigation("What is the price of the USB-C Hub?")
    c = Action("click", ref=1)
    # landing on a product page is the goal here, so a new page is evidence without confirmation text
    assert update_evidence(False, c, "(new page)", obs("Laptop Stand"), navigation=True) is True
    assert update_evidence(False, c, "(new page)", obs("Laptop Stand"), navigation=False) is False
    assert update_evidence(False, c, "(no visible change)", obs("Home"), navigation=True) is False
