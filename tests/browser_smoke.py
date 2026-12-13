"""Optional UI journey: run against an already-running local profile."""
import argparse
import re
from pathlib import Path

from playwright.sync_api import sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:4173")
    parser.add_argument("--output", type=Path, default=Path(".local") / "screenshots")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1560, "height": 1060}, device_scale_factor=1)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(args.url + "/?scoutTheme=light")
        page.locator(".product").first.wait_for()
        assert page.locator(".product").count() == 6
        page.screenshot(path=str(args.output / "retail-desktop.png"), full_page=True)
        page.get_by_role("button", name="Add Thermal bottle to bag", exact=True).click()
        page.get_by_role("button", name="Bag 1", exact=True).wait_for()
        page.get_by_role("button", name="Bag 1", exact=True).click()
        page.locator("#checkout").click()
        page.locator("#orders .order-card").first.wait_for()
        page.wait_for_function("() => document.querySelector('#orders').textContent.includes('fulfilled')", timeout=25000)
        order = page.locator("#orders .order-id").first.inner_text()
        assert re.fullmatch(r"ORD-[A-F0-9]{16}", order)
        page.screenshot(path=str(args.output / "retail-fulfillment.png"), full_page=True)
        page.get_by_role("button", name="Need a hand?", exact=True).click()
        page.locator("#support-input").fill("Where is " + order + "?")
        page.locator("#support-form button").click()
        page.wait_for_function("() => document.querySelector('#chat').textContent.includes('is fulfilled')")
        page.get_by_role("button", name="Delete my support conversation", exact=True).click()
        page.wait_for_function("() => document.querySelector('#chat').textContent.includes('deleted')")
        page.locator("#support-close").click()
        page.get_by_role("button", name="Your profile", exact=True).click()
        page.locator("#display-name").fill("Synthetic Shopper")
        page.locator("#preference").select_option("Home")
        page.locator("#profile-form button").click()
        page.wait_for_function("() => document.querySelector('#profile-message').textContent.includes('saved')")
        page.get_by_role("button", name="Your orders", exact=True).click()
        page.locator("#history-load").click()
        page.locator("#history .order-card").first.wait_for()
        assert "HIST-" in page.locator("#history").inner_text()
        page.get_by_role("button", name="The collection", exact=True).click()
        page.get_by_role("button", name="Add Thermal bottle to bag", exact=True).click()
        page.get_by_role("button", name="Bag 1", exact=True).wait_for()
        page.get_by_role("button", name="Bag 1", exact=True).click()
        page.locator("#decline").check()
        page.locator("#checkout").click()
        page.wait_for_function("() => document.querySelector('#checkout-message').textContent.includes('payment declined')")
        page.locator("#cart-close").click()
        page.get_by_role("button", name="Payment unavailable", exact=True).click()
        page.wait_for_function("() => document.querySelector('#fault-state').textContent.includes('payment')")
        page.get_by_role("button", name="Add Thermal bottle to bag", exact=True).click()
        page.get_by_role("button", name="Bag 1", exact=True).wait_for()
        page.get_by_role("button", name="Bag 1", exact=True).click()
        page.locator("#decline").uncheck()
        page.locator("#checkout").click()
        page.wait_for_function("() => document.querySelector('#step-payment').textContent.includes('Pending')")
        saved = page.evaluate("JSON.parse(sessionStorage.getItem('northstar-checkout')).key")
        page.reload()
        page.locator(".product").first.wait_for()
        assert page.evaluate("JSON.parse(sessionStorage.getItem('northstar-checkout')).key") == saved
        page.get_by_role("button", name="Stop simulation / restore dependencies", exact=True).click()
        page.wait_for_function("() => document.querySelector('#fault-state').textContent === 'No active simulation'")
        page.get_by_role("button", name="Bag 1", exact=True).click()
        page.locator("#checkout").click()
        page.wait_for_function("() => sessionStorage.getItem('northstar-checkout') === null")
        page.get_by_role("button", name="The collection", exact=True).click()
        page.set_viewport_size({"width": 390, "height": 844})
        page.screenshot(path=str(args.output / "retail-mobile.png"), full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Mobile horizontal overflow"
        assert not errors, errors
        browser.close()
    print("Browser journeys passed: fulfillment, support, profile, history, decline, outage/reload/retry, mobile.")


if __name__ == "__main__":
    main()
