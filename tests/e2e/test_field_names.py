"""Fields called like something that a form has in the browser, where they hide it."""

from shop.models import Shipper

from .browser import BrowserTestCase

# Any single word that a form knows can be the name of a model's field.
WORDS = """() => {
  const words = new Set();
  for (let on = HTMLFormElement.prototype; on; on = Object.getPrototypeOf(on)) {
    for (const word of Object.getOwnPropertyNames(on)) words.add(word);
  }
  return [...words].filter((word) => /^[a-z]+$/.test(word));
}"""
# Turbo and Stimulus trip over these themselves. The last is a field of this form.
LEFT = {"closest", "contains", "enctype", "name"}


class FieldNameTests(BrowserTestCase):
    def open_form(self, status=None):
        shipper = Shipper.objects.create(name="Old", phone="1")
        words = set(self.page.evaluate(WORDS))
        self.assertLess({"matches", "method", "dataset", "target", "elements"}, words)
        fields = "".join(
            f'<input type="hidden" name="{word}" value="x">'
            for word in sorted(words - LEFT)
        )

        def answer(route):
            if route.request.method == "POST":
                if status:
                    route.fulfill(status=status, body="Sorry")
                else:
                    route.continue_()
                return
            if "x-backroom-check" in route.request.headers:
                route.continue_()
                return
            response = route.fetch()
            place = '<div class="br-form-buttons">'
            body = response.text()
            assert body.count(place) == 1
            route.fulfill(response=response, body=body.replace(place, fields + place))

        address = f"/admin/shop/shipper/{shipper.pk}/change/"
        self.page.route(f"**{address}", answer)
        self.page.goto(address)
        self.expect(self.page.locator("input[name=matches]")).to_have_count(1)
        self.page.get_by_label("Name").fill("New")
        return shipper

    def save(self):
        self.page.get_by_role("button", name="Save", exact=True).click()

    def test_save(self):
        shipper = self.open_form()

        def is_check(request):
            return "x-backroom-check" in request.headers

        with self.page.expect_request(is_check):
            self.save()
        self.expect(self.page).to_have_url(
            f"{self.live_server_url}/admin/shop/shipper/"
        )
        shipper.refresh_from_db()
        self.assertEqual(shipper.name, "New")

    def test_nothing_typed_is_lost(self):
        self.open_form(status=500)
        self.save()
        self.expect(self.page.locator("[data-notice=failed]")).to_be_visible()
        self.expect(self.page.get_by_label("Name")).to_have_value("New")
        asked = []
        self.page.on("dialog", lambda d: (asked.append(d.message), d.dismiss()))
        self.page.get_by_role("link", name="Products", exact=True).click()
        self.assertEqual(len(asked), 1)
