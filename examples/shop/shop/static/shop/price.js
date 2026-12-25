// Fills in the price of a product when one is picked.
//
// A price typed after choosing the product, or in a line that has none yet, stays.
// Otherwise changing the product changes the price, and says what it was, as it may have
// been a special one.
(() => {
  const lines = new WeakMap();
  const loading = new Map();
  // Prices that nobody has touched the product of their line since.
  const typed = new WeakSet();

  function lineOf({ form, name }) {
    const [, start] = /^(lines-\d+-)(?:product|unit_price)$/.exec(name ?? "") ?? [];
    const price = start && form?.elements[`${start}unit_price`];
    return price && { price, product: form.elements[`${start}product`] };
  }

  // Which product a line had before anything was changed.
  document.addEventListener("focusin", ({ target }) => {
    for (const product of target.closest?.("tr")?.querySelectorAll("select[name]") ?? []) {
      const line = lineOf(product);
      if (line && !lines.has(line.price)) lines.set(line.price, line.product.value);
      // Someone who is about to choose another product, rather than the first one.
      const isBox = target.matches("input") && product.parentElement.contains(target);
      if (line && isBox && target.value.trim()) {
        typed.delete(line.price);
      }
    }
  });

  function hint(price, text) {
    price.parentElement.querySelector("[data-was]")?.remove();
    if (!text) return;
    const line = document.createElement("p");
    line.className = "br-help";
    line.role = "status";
    line.dataset.was = "";
    line.textContent = text;
    price.after(line);
  }

  document.addEventListener("input", ({ target }) => {
    const line = lineOf(target);
    if (line?.price !== target) return;
    typed.add(target);
    hint(target);
    loading.get(target)?.abort();
  });

  document.addEventListener("change", async ({ target }) => {
    const line = lineOf(target);
    if (line?.product !== target || !target.value) return;
    const { price } = line;
    const before = lines.get(price) ?? "";
    if (before === target.value) return;
    lines.set(price, target.value);
    if (price.value && typed.has(price)) return;
    const old = price.value;
    loading.get(price)?.abort();
    const request = new AbortController();
    loading.set(price, request);
    // From /admin/shop/order/add/ or /admin/shop/order/41/change/.
    const [list] = window.location.pathname.match(/^.*\/order\//);
    try {
      const response = await fetch(`${list}price/${encodeURIComponent(target.value)}/`, {
        signal: request.signal,
      });
      if (!response.ok) throw new Error(response.status);
      const { price: value } = await response.json();
      price.value = value;
      if (old && Number(old) !== Number(value)) {
        // A new line on the page would move Save away from under the mouse.
        window.Backroom.afterPress(() => hint(price, `Was ${old}`));
      } else {
        hint(price);
      }
      // Someone about to type a price replaces this one, rather than adding to it.
      if (document.activeElement === price) price.select();
    } catch (error) {
      if (error.name !== "AbortError") hint(price, "The price couldn’t be looked up.");
    } finally {
      if (loading.get(price) === request) loading.delete(price);
      window.dispatchEvent(new Event("shop:price"));
    }
  });

  // Saving waits for a price that's on its way.
  let isWaiting = false;
  window.addEventListener(
    "submit",
    (event) => {
      if (!loading.size) return;
      const { target: form, submitter } = event;
      event.preventDefault();
      event.stopImmediatePropagation();
      if (isWaiting) return;
      isWaiting = true;
      const again = () => {
        if (loading.size) return;
        window.removeEventListener("shop:price", again);
        isWaiting = false;
        if (form.isConnected) form.requestSubmit(submitter);
      };
      window.addEventListener("shop:price", again);
    },
    true,
  );
})();
