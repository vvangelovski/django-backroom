// Hands the outcome of a pop-up form to the page that opened it.
(() => {
  const script = document.querySelector("script[data-response]");
  const outcome = JSON.parse(script.dataset.response);
  if (window.parent !== window) {
    window.parent.postMessage({ backroom: "popup", ...outcome }, window.location.origin);
    return;
  }
  // Opened as a window, by a form of Django's own.
  const { opener } = window;
  const { action, value, obj, new_value: newValue } = outcome;
  if (action === "change") {
    opener?.dismissChangeRelatedObjectPopup?.(window, value, obj, newValue);
  } else if (action === "delete") {
    opener?.dismissDeleteRelatedObjectPopup?.(window, value);
  } else {
    opener?.dismissAddRelatedObjectPopup?.(window, value, obj);
  }
})();
