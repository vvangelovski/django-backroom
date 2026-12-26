// Runs before the page is drawn, so a saved theme never flashes.
(() => {
  try {
    const theme = localStorage.getItem("backroom-theme");
    if (theme) document.documentElement.dataset.theme = theme;
  } catch {
    // Storage can be blocked. The system theme applies.
  }
})();

// The sidebar's width, also before the page is drawn. Until someone chooses, a small
// window gets only the icons, because a list needs the room more.
(() => {
  const root = document.documentElement;
  const roomy = matchMedia("(min-width: 64rem)");
  const apply = () => {
    let chosen;
    try {
      chosen = localStorage.getItem("backroom-sidebar");
    } catch {
      // Storage can be blocked. Then the window decides.
    }
    root.dataset.sidebar = chosen || (roomy.matches ? "wide" : "narrow");
    dispatchEvent(new Event("backroom:sidebar"));
  };
  roomy.addEventListener?.("change", apply);
  apply();
})();

// Lets a page refuse the browser's Back button. This has to be listening before
// Turbo is, and Turbo loads next.
addEventListener("popstate", (event) => {
  const travel = new CustomEvent("backroom:travel", {
    cancelable: true,
    detail: event.state,
  });
  if (!dispatchEvent(travel)) event.stopImmediatePropagation();
});

// A row's button comes back to the list, where other rows have moved up. Someone tapping
// on would hit one of those, so wait until they've stopped. This page may be on the
// screen long before app.js is there.
(() => {
  const pause = 1000;
  try {
    const place = JSON.parse(sessionStorage.getItem("backroom-place"));
    if (place?.address !== location.href) return;
  } catch {
    return;
  }
  let until = Infinity;
  // From when the rows can be seen, however slowly they arrive.
  addEventListener("DOMContentLoaded", () =>
    requestAnimationFrame(() => {
      until = Date.now() + pause;
    }),
  );
  const ignore = (event) => {
    if (Date.now() > until) {
      removeEventListener("click", ignore, true);
    } else if (event.detail && event.target.closest?.(".br-row-buttons")) {
      if (until < Infinity) until = Date.now() + pause;
      event.preventDefault();
      event.stopImmediatePropagation();
    }
  };
  addEventListener("click", ignore, true);
})();

// Turbo asks for the frames of a page as soon as it's there, and an answer may come before
// our other scripts and those of the project, which have to see it. So wait for them.
if (document.readyState === "loading") {
  const waiting = [];
  const hold = (event) => {
    event.preventDefault();
    waiting.push(event.detail.resume);
  };
  addEventListener("turbo:before-fetch-request", hold);
  // All of those scripts have run by then, or couldn't be loaded.
  addEventListener(
    "DOMContentLoaded",
    () => {
      removeEventListener("turbo:before-fetch-request", hold);
      for (const resume of waiting) resume();
    },
    { once: true },
  );
}

// Trix knows one level of heading, and would turn the others in a stored text into plain
// lines once someone corrects a word. There are no buttons for these, but they stay.
// Here, because an editor starts as soon as the browser has read its tag.
document.addEventListener("trix-before-initialize", () => {
  const { blockAttributes, textAttributes } = window.Trix.config;
  for (const level of [2, 3, 4, 5, 6]) {
    blockAttributes[`heading${level}`] ??= {
      ...blockAttributes.heading1,
      tagName: `h${level}`,
    };
  }
  for (const tagName of ["u", "sub", "sup"]) {
    textAttributes[tagName] ??= { tagName, inheritable: true };
  }
});
