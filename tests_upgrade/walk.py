"""One round of ordinary work in a browser. See journey.sh."""

import os
import sys

from playwright.sync_api import expect, sync_playwright

address, version = sys.argv[1:]
problems = []


def note(response):
    if response.status >= 500 or (
        response.status == 404 and "/static/" in response.url
    ):
        problems.append(f"{response.status} {response.url}")


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(
        executable_path=os.environ.get("E2E_CHROMIUM") or None
    )
    page = browser.new_page(base_url=address)
    page.set_default_timeout(8000)
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("response", note)

    def save(name="Save", exact=True):
        page.get_by_role("button", name=name, exact=exact).first.click()

    page.goto("/admin/")
    page.get_by_label("Username").fill("root")
    page.get_by_label("Password").fill("pw")
    page.get_by_role("button", name="Log in").click()
    expect(page.locator("aside")).to_be_visible()

    # A new product, with a related object picked from a list.
    product = f"Tea from Django {version}"
    page.goto("/admin/shop/product/add/")
    page.locator("[name=name]").fill(product)
    page.locator("[name=category]").select_option(index=1)
    page.get_by_role("tab", name="Selling").click()
    page.locator("[name=unit_price]").fill("4.50")
    save()
    expect(page).to_have_url(f"{address}/admin/shop/product/")

    # What every earlier version made is still there. Search redraws the list.
    page.get_by_role("searchbox", name="Search").fill("Tea from Django")
    page.get_by_role("button", name="Search", exact=True).click()
    row = page.locator("tbody tr", has_text=product)
    expect(row).to_have_count(1)
    print("  products so far:", page.locator("tbody tr").count())

    # A bulk action.
    row.get_by_role("checkbox").check()
    page.locator("select[name=action]").select_option("publish")
    page.get_by_role("button", name="Run").click()
    expect(page.get_by_text("1 published.")).to_be_visible()

    # An order, and the quantity of its first line.
    page.goto("/admin/shop/order/1/change/")
    quantity = page.locator("[name=lines-0-quantity]")
    before = int(quantity.input_value())
    quantity.fill(str(before + 1))
    save("Save and continue editing")
    expect(page.get_by_text("changed successfully")).to_be_visible()
    page.goto("/admin/shop/order/1/change/")
    expect(page.locator("[name=lines-0-quantity]")).to_have_value(str(before + 1))

    # Its history has a line for every version so far.
    page.goto("/admin/shop/order/1/history/")
    print("  changes in the order's history:", page.locator("main tbody tr").count())

    # Add something and delete it again.
    page.goto("/admin/shop/tag/add/")
    page.locator("[name=name]").fill("Short-lived")
    save()
    expect(page).to_have_url(f"{address}/admin/shop/tag/")
    page.locator("tbody").get_by_role("link", name="Short-lived").click()
    page.get_by_role("link", name="Delete").click()
    page.get_by_role("button", name="Yes, delete").click()
    expect(page.get_by_text("deleted successfully")).to_be_visible()
    expect(page.locator("tbody", has_text="Short-lived")).to_have_count(0)

    # Django's own admin with the same admin.py, for comparison.
    page.goto("/django-admin/shop/product/")
    expect(page.locator("#result_list")).to_be_visible()
    browser.close()

for problem in problems:
    print("  problem:", problem)
sys.exit(bool(problems))
