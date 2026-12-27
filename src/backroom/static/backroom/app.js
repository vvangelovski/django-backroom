(() => {
  const { Application, Controller } = window.Stimulus;

  // A field hides what its form has by the same name: with one called "method", form.method
  // is that box. This gives access to what the form has itself.
  function own(form) {
    const { prototype } = HTMLFormElement;
    if (!(form instanceof HTMLFormElement)) return form;
    return new Proxy(form, {
      get(_, name) {
        const value = Reflect.get(prototype, name, form);
        return typeof value === "function" ? value.bind(form) : value;
      },
    });
  }

  // A message about something only the browser knows. Its words and markup are in
  // a template at the end of base.html, so they can be translated.
  function say(name, linkName, { value, url } = {}) {
    const template = document.getElementById("br-notice");
    if (!template) return;
    const { dataset } = template;
    // An older one may not be true any more, such as that there's no connection.
    for (const old of document.querySelectorAll("[data-notice]:not([data-notice=tree])")) {
      old.remove();
    }
    const message = template.content.firstElementChild.cloneNode(true);
    message.dataset.notice = name;
    const text = message.querySelector("span");
    text.textContent = dataset[name].replace("%s", value);
    if (linkName) text.append(" ", newTab(dataset[linkName], url ?? dataset[`${linkName}Url`]));
    document.getElementById("main").prepend(message);
  }

  function newTab(label, url) {
    const link = document.createElement("a");
    link.href = url;
    link.target = "_blank";
    link.textContent = label;
    return link;
  }

  // A remark right below the box it's about. Without a name, takes it away.
  function remark(input, name, value) {
    const next = input.nextElementSibling;
    if (next && "remark" in next.dataset) next.remove();
    const text = name && document.getElementById("br-notice")?.dataset[name];
    if (!text) return;
    const line = document.createElement("p");
    line.className = "br-problem";
    line.role = "alert";
    line.dataset.remark = "";
    line.textContent = text.replace("%s", value);
    input.after(line);
  }

  // Before a form is sent, check that there's a connection and that the user is
  // still logged in. Otherwise a browser error or the login page would replace
  // everything they typed.
  let isChecking = false;
  // Forms whose answer is still to come, or has come and is being shown.
  let sending = new WeakSet();
  const answered = new Set();
  // The browser can keep a page as it was left, and show it again on Back.
  window.addEventListener("pageshow", ({ persisted }) => {
    if (persisted) sending = new WeakSet();
  });
  let checkedForm = null;

  async function check(form, submitter, release) {
    const { sessionUrl, user } = document.getElementById("br-notice").dataset;
    const address = addressOf(form, submitter);
    const ask = (url) =>
      fetch(url, {
        cache: "no-store",
        redirect: "manual",
        headers: { "X-Backroom-Check": "1" },
        signal: AbortSignal.timeout(20000),
      });
    let response;
    let isTurnedAway = false;
    try {
      // The project may have a step of its own before this page.
      if ("checkable" in own(form).dataset && !submitter?.hasAttribute("formaction")) {
        response = await ask(address);
        isTurnedAway = response.type === "opaqueredirect";
      }
      if (!response?.headers.has("X-Backroom-Check")) response = await ask(sessionUrl);
    } catch {
      say("offline");
      return;
    }
    // A redirect is a login page of the project's own.
    if (response.status === 401 || response.type === "opaqueredirect") {
      say("loggedOut", "logIn");
      return;
    }
    if (isTurnedAway) {
      say("elsewhere", "openElsewhere", { url: address });
      return;
    }
    if (response.ok) {
      const { token, user: current, name } = await response.json();
      if (user && current !== user) {
        say("otherUser", null, { value: name });
        return;
      }
      for (const input of document.getElementsByName("csrfmiddlewaretoken")) {
        input.value = token;
      }
    }
    for (const old of document.querySelectorAll("[data-notice]")) old.remove();
    if (!form.isConnected) return;
    // They agreed to lose these.
    if (isOneAction(form)) unsavedForm()?.setAttribute("data-br-unsaved-dirty-value", "false");
    release();
    checkedForm = form;
    form.requestSubmit(submitter?.isConnected ? submitter : null);
    checkedForm = null;
  }

  // A button that does something with one object, rather than saving a form.
  function isOneAction(form) {
    return own(form).matches("[data-controller~=br-confirm]");
  }

  // Something to do with the ticked rows of a list, whose boxes may have been edited.
  function isBulkAction(form, submitter) {
    return form.querySelector(".br-selection-bar") && submitter?.name !== "_save";
  }

  function unsavedForm() {
    return document.querySelector("form[data-br-unsaved-dirty-value=true]");
  }

  document.addEventListener(
    "submit",
    async (event) => {
      const { target: form, submitter } = event;
      if (sending.has(form)) {
        event.preventDefault();
        event.stopImmediatePropagation();
        return;
      }
      if (own(form).dataset.turboFrame === "list") mayRedraw(event);
      if (form === checkedForm || !document.getElementById("br-notice")) return;
      if (own(form).method !== "post" || "unchecked" in own(form).dataset) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      if (isChecking) return;
      const questions = [submitter?.dataset.confirm];
      const isLosing = isOneAction(form) || isBulkAction(form, submitter);
      if (isLosing && unsavedForm()) {
        questions.unshift(document.getElementById("br-notice").dataset.unsaved);
      }
      const question = questions.filter(Boolean).join("\n\n");
      if (question && !window.confirm(question)) return;
      isChecking = true;
      submitter?.setAttribute("aria-busy", "true");
      // One at a time, so show that the others have to wait.
      const others = [...own(form).elements].filter(
        (el) => el.type === "submit" && el !== submitter && !el.disabled,
      );
      for (const button of others) button.disabled = true;
      const release = () => {
        for (const button of others.splice(0)) button.disabled = false;
      };
      try {
        await check(form, submitter, release);
      } finally {
        isChecking = false;
        release();
        submitter?.removeAttribute("aria-busy");
      }
    },
    true,
  );

  // The connection can still fail after that check, or for anything else. The server
  // may have saved the form before its answer got lost.
  document.addEventListener("turbo:fetch-request-error", ({ target }) => {
    if (own(target).matches("form[method=post]")) {
      if ("brUnsavedDirtyValue" in own(target).dataset) {
        own(target).dataset.brUnsavedDirtyValue = true;
      }
      say("unsure");
    } else if (own(target).matches("turbo-frame:not(#list)")) {
      say("part");
    } else if (own(target).matches("turbo-frame, form")) {
      say("stale");
    }
  });

  // Anything on this domain that isn't a page of the admin, such as an uploaded
  // file, is for the browser to load. Turbo would run its scripts right here.
  document.addEventListener("turbo:before-fetch-response", (event) => {
    const { response, isHTML } = event.detail.fetchResponse;
    const isAnswer = own(event.target).matches("form[method=post]") && !response.redirected;
    if (!isHTML || isAnswer || response.headers.has("X-Backroom")) return;
    event.preventDefault();
    // A small part of a page that fails shouldn't take the rest with it.
    if (own(event.target).matches("turbo-frame") && response.status >= 500) {
      say("part");
      return;
    }
    window.location.href = response.url;
  });

  // An error page would replace what was typed, and Back wouldn't return to it. A form
  // with mistakes in it comes back with 422.
  document.addEventListener("turbo:before-fetch-response", (event) => {
    const { target: form } = event;
    const { response } = event.detail.fetchResponse;
    const { status } = response;
    if (!own(form).matches("form[method=post][data-controller~=br-unsaved]")) return;
    // It was saved, and it's the next page that can't be shown.
    if (response.redirected) return;
    if (status === 422 && response.headers.has("X-Backroom-Outdated")) {
      // Turbo would load the page again for its new files, without what was typed.
      event.preventDefault();
      sendPlainly(form, event.detail.formSubmission?.submitter ?? sentBy.get(form));
      return;
    }
    if (status < 400 || status === 422) return;
    if (!document.getElementById("br-notice")) return;
    event.preventDefault();
    own(form).dataset.brUnsavedDirtyValue = true;
    tellFailure(response.clone());
  });

  // Which button each form was sent with.
  const sentBy = new WeakMap();

  async function tellFailure(response) {
    const { status } = response;
    let url;
    try {
      url = URL.createObjectURL(await response.blob());
    } catch {
      // The number has to do.
    }
    say(status < 500 ? "refused" : "failed", url && "answer", { value: status, url });
  }

  // Turbo can't send every form: pop-ups answer with a script, and actions with a file
  // or a page of their own. If the browser sent these itself, a failure would replace
  // the page. The server answers a redirect with its address in a header.
  function isOurs(form, submitter) {
    if (own(form).dataset.turbo !== "false" || own(form).method !== "post") return false;
    if (!document.getElementById("br-notice") || own(form).target) return false;
    if (isOneAction(form)) return true;
    if (!own(form).matches("[data-controller~=br-unsaved]") || isBulkAction(form, submitter)) {
      return false;
    }
    // A button of the project's own, which may answer with anything.
    if (submitter?.dataset.turbo === "false") return false;
    // In a window that a form of Django's opened, the answer talks to that window.
    return !("popup" in document.body.dataset) || window.parent !== window;
  }

  // Not form.action, which can be a field by that name.
  function addressOf(form, submitter) {
    const source = submitter?.hasAttribute("formaction") ? "formaction" : "action";
    const holder = source === "action" ? form : submitter;
    return new URL(holder.getAttribute(source) || window.location.href, document.baseURI);
  }

  async function send(form, submitter) {
    const isDirty = "brUnsavedDirtyValue" in own(form).dataset;
    sending.add(form);
    submitter?.setAttribute("aria-busy", "true");
    let response, content;
    try {
      response = await fetch(addressOf(form, submitter), {
        method: "POST",
        body: new FormData(form, submitter),
        headers: { "X-Backroom-Form": "1" },
      });
      content = await response.clone().blob();
    } catch {
      if (isDirty) own(form).dataset.brUnsavedDirtyValue = true;
      say(isOneAction(form) ? "unsureAction" : "unsure");
      return finish(form, submitter);
    }
    const { headers, status } = response;
    const next = headers.get("X-Backroom-Location");
    if (next) {
      follow(new URL(next, response.url));
      return;
    }
    if (status === 422) {
      // The form with its mistakes marked. Nothing was saved, so the browser can ask
      // for it again, and then shows it as an ordinary page.
      sendPlainly(form, submitter);
      return;
    }
    if (status >= 400) {
      if (isDirty) own(form).dataset.brUnsavedDirtyValue = true;
      await tellFailure(response);
    } else if (content.size) {
      const disposition = headers.get("Content-Disposition") ?? "";
      const isFile = disposition.startsWith("attachment") || isSandboxed(headers);
      if (!isFile && /^text\/html\s*(;|$)/.test(content.type)) {
        show(await content.text(), response);
        return;
      }
      // Its address will belong to this site, so nothing that can hold a script.
      if (!isFile && /^(text\/plain|application\/(json|pdf)|image\/(?!svg))/.test(content.type)) {
        window.location.assign(URL.createObjectURL(content));
      } else {
        download(content, disposition);
      }
    }
    finish(form, submitter);
  }

  function isSandboxed(headers) {
    return /\bsandbox\b/.test(headers.get("Content-Security-Policy") ?? "");
  }

  function finish(form, submitter) {
    sending.delete(form);
    submitter?.removeAttribute("aria-busy");
    form.dispatchEvent(new CustomEvent("backroom:answered"));
  }

  function follow(url) {
    const { href } = window.location;
    // To the same page, that would only scroll.
    if (url.hash && url.href.split("#")[0] === href.split("#")[0]) {
      window.history.replaceState(window.history.state, "", url);
      window.location.reload();
    } else {
      window.location.assign(url);
    }
  }

  function sendPlainly(form, submitter) {
    const hidden = document.createElement("input");
    if (submitter?.name) {
      Object.assign(hidden, { type: "hidden", name: submitter.name, value: submitter.value });
      own(form).append(hidden);
    }
    form.setAttribute("action", addressOf(form, submitter));
    HTMLFormElement.prototype.submit.call(form);
  }

  function download(content, disposition) {
    const [, encoded] = /filename\*=utf-8''([^;]+)/i.exec(disposition) ?? [];
    const [, quoted, bare] = /filename=(?:"((?:\\.|[^"\\])*)"|([^;]+))/i.exec(disposition) ?? [];
    const plain = quoted?.replace(/\\(.)/g, "$1") ?? bare;
    const link = document.createElement("a");
    link.href = URL.createObjectURL(content);
    link.download = encoded ? decodeURIComponent(encoded) : (plain ?? "");
    link.click();
  }

  // A page that came in answer to a form.
  function show(html, response) {
    const page = new DOMParser().parseFromString(html, "text/html");
    const outcome = page.querySelector("script[data-response]")?.dataset.response;
    if (outcome && window.parent !== window) {
      window.parent.postMessage(
        { backroom: "popup", ...JSON.parse(outcome) },
        window.location.origin,
      );
      return;
    }
    // The rules of the page that's open still apply, and so does its nonce.
    const nonceOf = (root) => root.querySelector("meta[name=csp-nonce]")?.content;
    const [mine, theirs] = [nonceOf(document), nonceOf(page)];
    if (mine && theirs) html = html.replaceAll(theirs, mine);
    window.history.pushState(null, "", response.url);
    document.open();
    document.write(html);
    document.close();
  }

  // After everything else has seen the form, and may have refused it.
  document.addEventListener("submit", (event) => {
    const { target: form, submitter } = event;
    if (event.defaultPrevented || !isOurs(form, submitter)) return;
    event.preventDefault();
    send(form, submitter);
  });

  // Turbo sends the others. Pressing Enter twice would save a new object twice.
  document.addEventListener("turbo:submit-start", ({ target, detail }) => {
    const { submitter } = detail.formSubmission;
    sentBy.set(target, submitter);
    if (own(target).method === "post") sending.add(target);
    // A search may be sent again while the last one is still running.
    else if (submitter) submitter.disabled = false;
  });
  document.addEventListener("turbo:submit-end", ({ target, detail }) => {
    const type = detail.fetchResponse?.contentType ?? "";
    // A stream changes parts of the page, and leaves the form for the next time.
    if (!detail.success || type.startsWith("text/vnd.turbo-stream")) {
      sending.delete(target);
    } else {
      answered.add(target);
    }
  });
  // Until the answer is drawn, a second press would send the form again. Afterwards the
  // form is gone, unless the page was morphed or the answer went into another frame.
  function sendAgain(isDrawn) {
    for (const form of [...answered].filter(isDrawn)) {
      answered.delete(form);
      sending.delete(form);
    }
  }
  document.addEventListener("turbo:render", () => sendAgain(() => true));
  document.addEventListener("turbo:frame-render", () =>
    sendAgain((form) => own(form).dataset.turboFrame || own(form).closest("turbo-frame")),
  );

  // So that the server can tell when the page is of an older version. See turbo.py.
  document.addEventListener("turbo:before-fetch-request", ({ detail }) => {
    const version = document.querySelector("meta[name=backroom-version]")?.content;
    if (version) detail.fetchOptions.headers["X-Backroom-Version"] = version;
  });

  // Sorting, filtering and turning the page draw the list again, without what was typed
  // into it.
  function mayRedraw(event) {
    const form = unsavedForm();
    if (!form) return;
    if (window.confirm(own(form).dataset.brUnsavedMessageValue)) {
      own(form).dataset.brUnsavedDirtyValue = false;
      return;
    }
    event.preventDefault();
    event.stopImmediatePropagation();
  }

  document.addEventListener(
    "click",
    (event) => {
      if (event.ctrlKey || event.metaKey || event.shiftKey) return;
      if (event.target.closest?.("a[data-turbo-frame=list]")) mayRedraw(event);
    },
    true,
  );

  // In a pop-up, only our own pages can be shown. Links in columns may lead anywhere.
  document.addEventListener(
    "click",
    ({ target }) => {
      const link = target.closest?.("body[data-popup] a[href]:not([target])");
      if (!link || link.dataset.controller) return;
      const url = new URL(link.href, window.location.href);
      const isHere = url.pathname === window.location.pathname;
      if (!isHere && !url.searchParams.has("_popup")) link.target = "_blank";
    },
    true,
  );

  // A frame that gets some other page, such as the login page, shows all of it.
  document.addEventListener("turbo:frame-missing", (event) => {
    event.preventDefault();
    const { response, visit } = event.detail;
    // The rows of an inline. The rest of the form may hold something they typed.
    if (event.target.matches(".br-later")) {
      if (response.redirected) say("loggedOut", "logIn");
      else say("part");
      return;
    }
    visit(response);
  });

  class MessageController extends Controller {
    dismiss() {
      this.element.remove();
    }
  }

  // Something to read before saving again. Zoomed in, it may be out of sight.
  class NoticeController extends Controller {
    connect() {
      // Once Turbo has finished its own focus handling.
      requestAnimationFrame(() => {
        this.element.scrollIntoView({ block: "nearest" });
        this.element.focus({ preventScroll: true });
      });
    }
  }

  // Warns before losing edits, on both Turbo visits and full page loads.
  class UnsavedController extends Controller {
    static values = { message: String, dirty: Boolean };

    // On the element, so the page around a pop-up can see it too.
    get dirty() {
      return this.dirtyValue;
    }

    set dirty(value) {
      this.dirtyValue = value;
    }

    connect() {
      // A form shown again with errors still holds unsaved edits.
      this.dirty = this.dirtyValue || this.element.querySelector(".errorlist") !== null;
      this.position = window.history.state?.turbo?.restorationIndex ?? 0;
      this.travel = (event) => this.travelling(event);
      window.addEventListener("backroom:travel", this.travel);
    }

    // The browser's Back and Forward buttons. See early.js.
    travelling(event) {
      if (this.isReturning) {
        this.isReturning = false;
        event.preventDefault();
        return;
      }
      const target = event.detail?.turbo?.restorationIndex;
      if (!this.dirty || target === undefined) return;
      if (window.confirm(this.messageValue)) {
        this.dirty = false;
        return;
      }
      // The address has already changed, so change it back.
      event.preventDefault();
      const distance = this.position - target;
      if (!distance) return;
      this.isReturning = true;
      window.history.go(distance);
    }

    disconnect() {
      window.removeEventListener("backroom:travel", this.travel);
    }

    changed(event) {
      if (event.target.closest("[data-unsaved-ignore], .br-selection-bar, trix-toolbar")) return;
      this.dirty = true;
    }

    submitted() {
      this.dirty = false;
    }

    leaving(event) {
      if (this.dirty) event.preventDefault();
    }

    visiting(event) {
      if (!this.dirty) return;
      if (window.confirm(this.messageValue)) {
        this.dirty = false;
      } else {
        event.preventDefault();
      }
    }
  }

  class ThemeController extends Controller {
    static targets = ["select"];

    connect() {
      this.selectTarget.value = document.documentElement.dataset.theme || "";
    }

    change() {
      const theme = this.selectTarget.value;
      if (theme) {
        document.documentElement.dataset.theme = theme;
      } else {
        delete document.documentElement.dataset.theme;
      }
      try {
        localStorage.setItem("backroom-theme", theme);
      } catch {
        // The choice lasts until the next full page load.
      }
    }
  }

  let sidebarScroll = 0;

  class SidebarController extends Controller {
    static targets = ["body", "toggle", "fold", "search", "nav", "section", "link", "empty"];

    connect() {
      this.describe();
      if (!this.hasNavTarget) return;
      const nav = this.navTarget;
      nav.scrollTop = sidebarScroll;
      const current = nav.querySelector("[aria-current]");
      if (!current) return;
      const [box, link] = [nav, current].map((element) => element.getBoundingClientRect());
      if (link.top < box.top || link.bottom > box.bottom) {
        nav.scrollTop += link.top - box.top - (box.height - link.height) / 2;
      }
    }

    disconnect() {
      if (this.hasNavTarget) sidebarScroll = this.navTarget.scrollTop;
    }

    toggle() {
      const open = this.toggleTarget.getAttribute("aria-expanded") !== "true";
      // Not "hidden", which some packages have a rule of their own for.
      this.bodyTarget.classList.toggle("max-md:hidden", !open);
      this.toggleTarget.setAttribute("aria-expanded", open);
    }

    // Down to a strip of icons, and back.
    fold() {
      const root = document.documentElement;
      const width = root.dataset.sidebar === "narrow" ? "wide" : "narrow";
      root.dataset.sidebar = width;
      try {
        localStorage.setItem("backroom-sidebar", width);
      } catch {
        // The choice lasts until the next full page load.
      }
      // Its box is out of sight now, and nobody could tell why links are missing.
      if (width === "narrow" && this.hasSearchTarget && this.searchTarget.value) {
        this.searchTarget.value = "";
        this.filter();
      }
      this.describe();
    }

    describe() {
      if (!this.hasFoldTarget) return;
      const isWide = document.documentElement.dataset.sidebar !== "narrow";
      this.foldTarget.setAttribute("aria-expanded", isWide);
    }

    // On a wide screen it's always there, without this button.
    escape(event) {
      if (event.defaultPrevented || !this.hasToggleTarget) return;
      // It closes the search that's open over the menu, and nothing else.
      if (event.target.closest("dialog")) return;
      if (!this.toggleTarget.offsetParent) return;
      if (this.toggleTarget.getAttribute("aria-expanded") !== "true") return;
      event.preventDefault();
      this.toggle();
      this.toggleTarget.focus();
    }

    search() {
      document.querySelector(".br-palette").dispatchEvent(new Event("palette:open"));
    }

    filter() {
      const term = this.searchTarget.value.trim().toLowerCase();
      let found = false;
      for (const section of this.sectionTargets) {
        let any = false;
        for (const link of section.querySelectorAll("a")) {
          const match = link.textContent.toLowerCase().includes(term);
          link.parentElement.hidden = !match;
          any ||= match;
        }
        section.hidden = !any;
        found ||= any;
      }
      this.emptyTarget.hidden = found;
    }

    open() {
      if (!this.searchTarget.value.trim()) return;
      this.linkTargets.find((link) => link.offsetParent !== null)?.click();
    }
  }

  // Keeps keyboard focus in place when a link redraws the list.
  class ListController extends Controller {
    static targets = ["total"];

    connect() {
      this.remember = () => {
        const active = document.activeElement;
        if (!this.element.contains(active)) return;
        const summary = active.closest(".br-filter")?.querySelector("summary");
        this.focusId = summary?.id || active.id;
      };
      // Sorting by a column off to the side would hide it again.
      this.leave = () => {
        this.aside = this.element.querySelector(".br-table-wrap")?.scrollLeft;
      };
      this.restore = () => {
        const target = document.getElementById(this.focusId || "");
        target?.focus({ preventScroll: true });
        this.focusId = null;
        const wrap = this.element.querySelector(".br-table-wrap");
        if (wrap && this.aside) wrap.scrollLeft = this.aside;
        // The next page of a long list starts at its top.
        if (this.element.getBoundingClientRect().top < 0) {
          this.element.scrollIntoView();
        }
        document.getElementById("list-status").textContent = this.totalTarget.textContent;
      };
      this.element.addEventListener("turbo:before-frame-render", this.remember);
      this.element.addEventListener("turbo:before-frame-render", this.leave);
      this.element.addEventListener("turbo:frame-load", this.restore);
    }

    disconnect() {
      this.element.removeEventListener("turbo:before-frame-render", this.remember);
      this.element.removeEventListener("turbo:before-frame-render", this.leave);
      this.element.removeEventListener("turbo:frame-load", this.restore);
    }
  }

  // Leaves empty inputs out of the address.
  class QueryController extends Controller {
    static targets = ["joined", "choice"];

    clean() {
      // Several choices are sent as one value. See MultipleChoiceFilter.
      if (this.hasJoinedTarget) {
        const chosen = this.choiceTargets.filter((choice) => choice.checked);
        this.joinedTarget.value = chosen.map((choice) => choice.value).join(",");
      }
      const empty = [...own(this.element).elements].filter((el) => el.name && !el.value);
      for (const input of empty) input.disabled = true;
      // The browser has read the form by the next tick.
      setTimeout(() => {
        for (const input of empty) input.disabled = false;
      });
    }

    send() {
      this.element.requestSubmit();
    }
  }

  class PopoverController extends Controller {
    opened() {
      if (!this.element.open) return;
      const panel = this.element.querySelector(".br-filter-panel");
      // Keep it inside the window.
      panel.style.translate = "";
      const { left, right } = panel.getBoundingClientRect();
      const over = Math.max(0, right - document.documentElement.clientWidth + 8);
      const shift = left < 8 ? 8 - left : -Math.min(over, left - 8);
      if (shift) panel.style.translate = `${shift}px`;
      // This comes a little after the click, and they may be typing already.
      if (panel.contains(document.activeElement)) return;
      panel.querySelector("input:not([type=hidden])")?.focus();
    }

    close(event) {
      if (!this.element.open) return;
      event?.preventDefault();
      this.element.open = false;
      this.element.querySelector("summary").focus();
    }

    left(event) {
      const { relatedTarget } = event;
      if (relatedTarget && !this.element.contains(relatedTarget)) {
        this.element.open = false;
      }
    }

    closeOutside(event) {
      if (!this.element.contains(event.target)) this.element.open = false;
    }
  }

  // Opens a row of a list, with what details.py has about it.
  class ExpandController extends Controller {
    static values = { url: String, key: String };

    get row() {
      return this.element.closest("tr");
    }

    toggle() {
      const below = this.row.nextElementSibling;
      const isOpen = below?.matches(".br-details-row");
      this.element.setAttribute("aria-expanded", String(!isOpen));
      if (isOpen) {
        below.remove();
        return;
      }
      const cell = document.createElement("td");
      cell.colSpan = this.row.cells.length;
      const frame = document.createElement("turbo-frame");
      frame.id = `details-${this.keyValue}`;
      frame.setAttribute("target", "_top");
      frame.src = this.urlValue;
      cell.append(frame);
      const row = document.createElement("tr");
      row.className = "br-details-row";
      row.append(cell);
      this.row.after(row);
    }
  }

  class NarrowController extends Controller {
    static targets = ["choice"];

    filter(event) {
      const term = event.target.value.trim().toLowerCase();
      for (const choice of this.choiceTargets) {
        choice.hidden = !choice.textContent.toLowerCase().includes(term);
      }
    }
  }

  class SelectionController extends Controller {
    static targets = ["all", "row", "bar", "count", "across", "acrossInput", "clear", "run"];
    static values = { total: Number, label: String, acrossLabel: String };

    connect() {
      this.isAcross = false;
      if (!this.hasBarTarget) return;
      this.update();
      this.ready();
    }

    // Branches of a tree come and go.
    rowTargetConnected() {
      if (this.hasBarTarget && this.isAcross === false) this.update();
    }

    rowTargetDisconnected() {
      this.rowTargetConnected();
    }

    ready() {
      const action = this.barTarget.querySelector("[name=action]");
      this.runTarget.disabled = Boolean(action) && !action.value;
    }

    toggleAll() {
      for (const row of this.rowTargets) row.checked = this.allTarget.checked;
      this.isAcross = false;
      this.update();
    }

    toggle(event) {
      const rows = this.rowTargets;
      const index = rows.indexOf(event.target);
      // Shift-click selects everything between two rows.
      if (event.shiftKey && this.last !== undefined) {
        const [from, to] = [this.last, index].sort((a, b) => a - b);
        for (let i = from; i <= to; i++) rows[i].checked = event.target.checked;
      }
      this.last = index;
      this.isAcross = false;
      this.update();
    }

    selectAcross() {
      this.isAcross = true;
      this.update();
    }

    clear() {
      for (const row of this.rowTargets) row.checked = false;
      this.isAcross = false;
      this.update();
      this.allTarget.focus();
    }

    update() {
      const count = this.rowTargets.filter((row) => row.checked).length;
      const full = count > 0 && count === this.rowTargets.length;
      this.allTarget.checked = full;
      this.allTarget.indeterminate = count > 0 && !full;
      this.barTarget.hidden = count === 0;
      this.clearTarget.hidden = false;
      this.acrossInputTarget.value = this.isAcross ? "1" : "0";
      const shown = this.isAcross ? this.totalValue : count;
      this.countTarget.textContent = (
        this.isAcross ? this.acrossLabelValue : this.labelValue
      ).replace("%s", shown);
      if (this.hasAcrossTarget) this.acrossTarget.hidden = !full || this.isAcross;
      const { activeElement: row } = document;
      if (count && row?.matches(".br-check input:focus-visible")) {
        row.scrollIntoView({ block: "nearest" });
      }
    }
  }

  // Any button but the main one. On a Mac, Control and a click is a right-click, though most
  // browsers report the main button.
  function isSecondary(event) {
    return event.button !== 0 || (event.ctrlKey && /^Mac/.test(navigator.platform));
  }

  // A text box that searches the server. Follows the ARIA combobox pattern.
  class ComboboxController extends Controller {
    static targets = ["input", "value", "list", "status"];
    static values = { url: String, none: String, failed: String, denied: String };
    active = -1;
    // Keys pressed while the list was still the one for earlier letters.
    waiting = [];
    isSearching = false;

    disconnect() {
      this.stop();
    }

    stop() {
      clearTimeout(this.timer);
      this.request?.abort();
      this.waiting = [];
      this.isSearching = false;
    }

    type() {
      clearTimeout(this.timer);
      // Its results would be for fewer letters.
      this.request?.abort();
      this.waiting = [];
      this.isSearching = true;
      this.timer = setTimeout(() => this.search(), 200);
    }

    get term() {
      return this.inputTarget.value;
    }

    async search() {
      clearTimeout(this.timer);
      this.isSearching = true;
      if (!(await this.load(1))) return;
      this.isSearching = false;
      for (const key of this.waiting.splice(0)) this.press(key);
      this.settled();
    }

    // Called when a search is done, and the keys that waited for it.
    settled() {}

    address(page) {
      return `${this.urlValue}&term=${encodeURIComponent(this.term)}&page=${page}`;
    }

    // Answers false if a later search took over.
    async load(page) {
      this.request?.abort();
      const request = (this.request = new AbortController());
      try {
        const response = await fetch(this.address(page), { signal: request.signal });
        if (response.status === 403 && this.deniedValue) {
          this.show([]);
          this.statusTarget.textContent = this.deniedValue;
          return true;
        }
        if (response.redirected) {
          this.show([]);
          const { searchLoggedOut, logIn, logInUrl } = document.getElementById("br-notice").dataset;
          const link = newTab(logIn, logInUrl);
          // Leaving the box would take this away before the click.
          link.addEventListener("mousedown", (event) => event.preventDefault());
          this.statusTarget.replaceChildren(searchLoggedOut, " ", link);
          return true;
        }
        if (!response.ok) throw new Error(response.status);
        const { results, pagination } = await response.json();
        this.nextPage = pagination?.more ? page + 1 : null;
        this.show(results, page > 1);
      } catch (error) {
        if (error.name === "AbortError") return false;
        this.show([]);
        this.statusTarget.textContent = this.failedValue;
      }
      return true;
    }

    more() {
      const { scrollTop, clientHeight, scrollHeight } = this.listTarget;
      if (!this.nextPage || scrollTop + clientHeight < scrollHeight - 40) return;
      const page = this.nextPage;
      this.nextPage = null;
      this.load(page);
    }

    show(results, append = false) {
      const start = append ? this.listTarget.children.length : 0;
      const options = results.map(({ id, text, label, isNew }, index) => {
        const option = document.createElement("li");
        option.id = `${this.listTarget.id}-${start + index}`;
        option.role = "option";
        option.dataset.value = id;
        if (label !== undefined) option.dataset.label = label;
        if (isNew) option.dataset.isNew = "";
        option.textContent = text;
        // Mousedown, because a click would blur the input first.
        option.addEventListener("mousedown", (event) => {
          event.preventDefault();
          if (!isSecondary(event)) this.choose(option);
        });
        // On Linux, letting go of the middle button pastes into the input, which has the focus.
        option.addEventListener("mouseup", (event) => event.preventDefault());
        return option;
      });
      if (append) {
        this.listTarget.append(...options);
        return;
      }
      this.active = -1;
      this.listTarget.replaceChildren(...options);
      this.listTarget.hidden = results.length === 0;
      this.statusTarget.hidden = results.length > 0;
      this.statusTarget.textContent = this.noneValue;
      this.inputTarget.setAttribute("aria-expanded", results.length > 0);
      this.inputTarget.removeAttribute("aria-activedescendant");
    }

    key(event) {
      // They gave up, so an answer that's still on its way mustn't choose anything.
      if (event.key === "Escape") this.stop();
      if (!["ArrowDown", "ArrowUp", "Enter"].includes(event.key)) return;
      event.preventDefault();
      if (!this.isSearching) this.press(event.key);
      // Holding a key down isn't meant as that many choices.
      else if (!event.repeat) this.waiting.push(event.key);
    }

    press(key) {
      const options = [...this.listTarget.children];
      if (key !== "Enter") {
        if (!options.length) return;
        const step = key === "ArrowDown" ? 1 : -1;
        const start = this.active < 0 && step < 0 ? 0 : this.active;
        this.active = (start + step + options.length) % options.length;
        options.forEach((option, index) =>
          option.setAttribute("aria-selected", index === this.active),
        );
        const current = options[this.active];
        current.scrollIntoView({ block: "nearest" });
        this.inputTarget.setAttribute("aria-activedescendant", current.id);
      } else {
        const option = options[this.active] ?? this.obvious();
        if (option) this.choose(option);
      }
    }

    // What Enter picks when nothing is marked: the only one that was found.
    obvious() {
      const options = this.listTarget.children;
      return this.term.trim() && options.length === 1 ? options[0] : null;
    }

    choose(option) {
      this.stop();
      this.valueTarget.value = option.dataset.value;
      this.inputTarget.value = option.textContent;
      this.show([]);
      this.statusTarget.hidden = true;
      this.dispatch("chosen");
    }
  }

  // Finds pages and records from anywhere.
  class PaletteController extends ComboboxController {
    connect() {
      this.opened = () => this.open();
      this.closed = () => this.stop();
      this.element.addEventListener("palette:open", this.opened);
      this.element.addEventListener("close", this.closed);
    }

    disconnect() {
      super.disconnect();
      this.element.removeEventListener("palette:open", this.opened);
      this.element.removeEventListener("close", this.closed);
      if (this.element.open) this.element.close();
    }

    open(event) {
      // There, the same keys add a link.
      if (event?.target.closest?.("trix-editor, .trix-dialog")) return;
      event?.preventDefault();
      if (this.element.open || document.querySelector("dialog:modal")) return;
      this.element.showModal();
      this.inputTarget.select();
      this.search();
    }

    // Enter opens the first result.
    obvious() {
      return this.term.trim() ? this.listTarget.children[0] : null;
    }

    outside(event) {
      if (event.target === this.element) this.element.close();
    }

    show(results, append) {
      super.show(results, append);
      let previous;
      [...this.listTarget.children].forEach((option, index) => {
        const { group } = results[index];
        if (group !== previous) option.dataset.group = group;
        previous = group;
      });
    }

    choose(option) {
      this.stop();
      this.element.close();
      const { url, outside } = JSON.parse(option.dataset.value);
      if (outside) window.location.assign(url);
      else window.Turbo.visit(url);
    }
  }

  const DONE = "backroom_done";

  class ConfirmController extends Controller {
    ask(event) {
      if (this.isSent) {
        event.preventDefault();
        return;
      }
      rememberPlace();
      this.wait(event.submitter);
    }

    // One action at a time: a second one would cancel the first. An action may
    // answer with a file, which leaves this page open, so the server says when
    // it's done.
    wait(submitter) {
      this.isSent = true;
      document.cookie = `${DONE}=; max-age=0; path=/`;
      const started = Date.now();
      const buttons = [...own(this.element).elements].filter((el) => el.type === "submit");
      submitter?.setAttribute("aria-busy", "true");
      // Once the browser has read which button was pressed.
      setTimeout(() => {
        for (const button of buttons) button.disabled = true;
      });
      let isAnswered = false;
      const answered = () => (isAnswered = true);
      this.element.addEventListener("backroom:answered", answered, { once: true });
      const timer = setInterval(() => {
        const isDone = isAnswered || document.cookie.includes(`${DONE}=1`);
        if (!isDone && Date.now() - started < 60000) return;
        clearInterval(timer);
        this.isSent = false;
        submitter?.removeAttribute("aria-busy");
        for (const button of buttons) button.disabled = false;
      }, 250);
    }
  }

  // A row's button comes back to the same list. Show the same part of it.
  const PLACE = "backroom-place";

  function rememberPlace() {
    const place = { address: window.location.href, top: window.scrollY };
    try {
      sessionStorage.setItem(PLACE, JSON.stringify(place));
    } catch {
      // The page opens at its top.
    }
  }

  function returnToPlace() {
    try {
      const place = JSON.parse(sessionStorage.getItem(PLACE));
      sessionStorage.removeItem(PLACE);
      if (place?.address === window.location.href) goTo(place.top);
    } catch {
      // Nothing was stored.
    }
  }

  function goTo(top) {
    if (!top) return;
    window.scrollTo(0, top);
    // The outcome is told at the top, so bring that along.
    for (const message of document.querySelectorAll("main > .br-message")) {
      message.classList.add("br-message-floating");
    }
  }

  // Someone who goes through a list opens a row, saves it, and goes on with the next.
  const LIST = "backroom-list";
  let list = null;
  let isLeaving = false;
  let here = document.referrer.startsWith(`${window.location.origin}/`)
    ? new URL(document.referrer).pathname
    : "";
  try {
    list = JSON.parse(sessionStorage.getItem(LIST));
  } catch {
    // The list opens at its top.
  }
  window.addEventListener(
    "scroll",
    () => {
      if (isLeaving || !document.getElementById("list")) return;
      list = { address: window.location.href, top: window.scrollY };
    },
    { passive: true },
  );
  // The address becomes the next page's while the list is still there, and can still move.
  // A click can also be faster than the news that the page was scrolled.
  document.addEventListener("turbo:visit", ({ detail: { action } }) => {
    if (action !== "restore" && document.getElementById("list")) {
      list = { address: window.location.href, top: window.scrollY };
    }
    isLeaving = true;
  });
  window.addEventListener("pagehide", () => {
    try {
      sessionStorage.setItem(LIST, JSON.stringify(list));
    } catch {
      // The same.
    }
  });
  document.addEventListener("turbo:load", () => {
    const { href, pathname } = window.location;
    isLeaving = false;
    const isBack = here !== pathname && here.startsWith(pathname);
    here = pathname;
    if (isBack && document.getElementById("list") && list?.address === href) goTo(list.top);
  });

  // With the keyboard, what's reached in a table may be under a column or a bar that stays
  // in view. Those count for this, and not when the browser moves by itself.
  document.addEventListener("focusin", ({ target }) => {
    if (!target.matches(":focus-visible") || !target.closest(".br-table-wrap, .br-dates")) return;
    if (target.matches(".br-table-wrap, textarea, trix-editor")) return;
    target.scrollIntoView({ block: "nearest", inline: "nearest" });
  });

  // Escape closes the pop-up this page is in, once nothing on the page wants it.
  window.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || event.defaultPrevented) return;
    if (window.parent === window || !("popup" in document.body.dataset)) return;
    window.parent.postMessage({ backroom: "leave" }, window.location.origin);
  });

  // Pages Turbo kept from earlier can hold edits that were abandoned, or a list
  // that was still loading. Fresh pages aren't changed by this.
  document.addEventListener("turbo:before-render", ({ detail: { newBody } }) => {
    for (const form of newBody.querySelectorAll("form")) own(form).reset();
    for (const frame of newBody.querySelectorAll("turbo-frame[busy]")) {
      frame.removeAttribute("busy");
      frame.removeAttribute("aria-busy");
      // Otherwise it would load the later list again.
      frame.removeAttribute("src");
    }
    for (const menu of newBody.querySelectorAll(".br-filter > details[open]")) {
      menu.open = false;
    }
  });

  const application = Application.start();
  // Stimulus 3.2.2 keeps an element that's taken away alone, such as the buttons of a removed
  // row, and with it the page that it was in. Unless it's told to drop what nobody listens to.
  const { dispatcher } = application;
  dispatcher.bindingDisconnected = (binding) =>
    Object.getPrototypeOf(dispatcher).bindingDisconnected.call(dispatcher, binding, true);
  application.register("br-message", MessageController);
  application.register("br-notice", NoticeController);
  application.register("br-unsaved", UnsavedController);
  application.register("br-theme", ThemeController);
  application.register("br-sidebar", SidebarController);
  application.register("br-list", ListController);
  application.register("br-query", QueryController);
  application.register("br-popover", PopoverController);
  application.register("br-narrow", NarrowController);
  application.register("br-expand", ExpandController);
  application.register("br-selection", SelectionController);
  application.register("br-combobox", ComboboxController);
  application.register("br-palette", PaletteController);
  application.register("br-confirm", ConfirmController);

  // Projects can register their own controllers on this application.
  window.Backroom = { application, ComboboxController, own, remark, say };
  returnToPlace();
})();
