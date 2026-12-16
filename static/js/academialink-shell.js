/*
 * AcademiaLink application shell.
 *
 * Moves between pages without refreshing the browser. Each destination is
 * fetched from the server as a normal page, then its content, styles, sidebar
 * and scripts replace the current ones. Anything that is not an AcademiaLink
 * workspace page (sign-in, public site, Django admin, external sites) still
 * opens normally, and file links download without leaving the page.
 *
 * Page scripts run every time their page opens. Listeners and timers they add
 * to window or document are removed when the user moves on.
 *
 * Available to page scripts:
 *   AcademiaLink.visit(url)   open a page without refreshing
 *   AcademiaLink.reload()     refresh the current page's content in place
 *   AcademiaLink.toast(text, "success" | "error")
 */
(function () {
  "use strict";
  if (window.AcademiaLink) return;

  const doc = document;
  const root = doc.documentElement;
  const body = doc.body;
  const native = {
    setTimeout: window.setTimeout.bind(window),
    clearTimeout: window.clearTimeout.bind(window),
    setInterval: window.setInterval.bind(window),
    clearInterval: window.clearInterval.bind(window),
    docAdd: doc.addEventListener.bind(doc),
    winAdd: window.addEventListener.bind(window),
  };
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

  /* ---------- Page script lifetime ---------- */
  let page = { listeners: [], timeouts: [], intervals: [] };

  function trackListeners(target, add) {
    target.addEventListener = function (type, handler, options) {
      const missed = (target === doc && type === "DOMContentLoaded" && doc.readyState !== "loading" && pageScriptsRunning)
        || (target === window && (type === "load" || type === "DOMContentLoaded") && doc.readyState === "complete" && pageScriptsRunning);
      if (missed) {
        // The browser fired this once already; a page opened later still needs it.
        native.setTimeout(function () {
          if (typeof handler === "function") handler.call(target, new Event(type));
          else if (handler && handler.handleEvent) handler.handleEvent(new Event(type));
        }, 0);
        return;
      }
      page.listeners.push([target, type, handler, options]);
      add(type, handler, options);
    };
  }
  let pageScriptsRunning = false;
  trackListeners(doc, native.docAdd);
  trackListeners(window, native.winAdd);
  window.setTimeout = function () {
    const id = native.setTimeout.apply(null, arguments);
    page.timeouts.push(id);
    return id;
  };
  window.setInterval = function () {
    const id = native.setInterval.apply(null, arguments);
    page.intervals.push(id);
    return id;
  };

  function endPage() {
    const old = page;
    page = { listeners: [], timeouts: [], intervals: [] };
    old.listeners.forEach(function (item) { item[0].removeEventListener(item[1], item[2], item[3]); });
    old.timeouts.forEach(native.clearTimeout);
    old.intervals.forEach(native.clearInterval);
  }

  /* ---------- Feedback ---------- */
  const toastBox = doc.getElementById("al-feedback");
  let toastTimer;
  function toast(text, kind) {
    if (!toastBox) return;
    doc.getElementById("al-feedback-message").textContent = text;
    toastBox.dataset.kind = kind || "success";
    const icon = toastBox.querySelector(".al-feedback-icon");
    if (icon) icon.className = "bi " + (kind === "error" ? "bi-exclamation-circle" : "bi-check-circle") + " al-feedback-icon";
    toastBox.classList.add("is-visible");
    native.clearTimeout(toastTimer);
    toastTimer = native.setTimeout(function () { toastBox.classList.remove("is-visible"); }, 4200);
  }
  window.academiaLinkToast = toast;

  const bar = doc.createElement("div");
  bar.className = "al-progress";
  bar.setAttribute("aria-hidden", "true");
  body.appendChild(bar);
  const announcer = doc.createElement("div");
  announcer.className = "visually-hidden";
  announcer.setAttribute("aria-live", "polite");
  body.appendChild(announcer);

  let barTimer, skeletonTimer, progress = 0;
  function startLoading(showSkeleton) {
    stopTimers();
    root.setAttribute("data-al-loading", "");
    progress = 0.12;
    bar.style.transition = "none";
    bar.style.transform = "scaleX(0)";
    bar.offsetWidth; // Restart the transition from zero.
    bar.style.transition = "";
    bar.classList.add("is-active");
    bar.style.transform = "scaleX(" + progress + ")";
    barTimer = native.setInterval(function () {
      progress += (0.92 - progress) * 0.12;
      bar.style.transform = "scaleX(" + progress + ")";
    }, 220);
    if (showSkeleton) {
      skeletonTimer = native.setTimeout(function () {
        const content = doc.getElementById("al-page-content");
        if (!content || doc.getElementById("al-skeleton")) return;
        const skeleton = doc.createElement("div");
        skeleton.id = "al-skeleton";
        skeleton.className = "al-page al-skeleton";
        skeleton.setAttribute("aria-hidden", "true");
        skeleton.innerHTML = '<div class="al-sk al-sk-title"></div><div class="al-sk al-sk-line"></div>'
          + '<div class="al-sk-grid">' + '<div class="al-sk al-sk-card"></div>'.repeat(6) + "</div>"
          + '<div class="al-sk al-sk-panel"></div>';
        content.hidden = true;
        content.after(skeleton);
      }, 420);
    }
  }
  function stopTimers() {
    native.clearInterval(barTimer);
    native.clearTimeout(skeletonTimer);
  }
  function stopLoading() {
    stopTimers();
    root.removeAttribute("data-al-loading");
    const skeleton = doc.getElementById("al-skeleton");
    if (skeleton) skeleton.remove();
    const content = doc.getElementById("al-page-content");
    if (content) content.hidden = false;
    doc.querySelectorAll(".is-opening").forEach(function (el) { el.classList.remove("is-opening"); });
    if (!bar.classList.contains("is-active")) return;
    bar.style.transform = "scaleX(1)";
    native.setTimeout(function () { bar.classList.remove("is-active"); }, 180);
  }

  /* ---------- Sidebar ---------- */
  const mobile = window.matchMedia("(max-width: 820px)");
  const storageKey = "academialink.sidebar.collapsed.v2";
  function setToggle(expanded, label) {
    const toggle = doc.getElementById("al-menu-toggle");
    if (!toggle) return;
    toggle.setAttribute("aria-expanded", String(expanded));
    toggle.setAttribute("aria-label", label);
    toggle.title = label;
  }
  function syncSidebar() {
    if (mobile.matches) {
      body.classList.remove("al-sidebar-collapsed");
      setToggle(body.classList.contains("al-nav-open"), "Toggle navigation");
      return;
    }
    body.classList.remove("al-nav-open");
    let collapsed = false;
    try { collapsed = localStorage.getItem(storageKey) === "true"; } catch (error) { /* Storage is optional. */ }
    body.classList.toggle("al-sidebar-collapsed", collapsed);
    setToggle(!collapsed, collapsed ? "Expand navigation" : "Collapse navigation");
  }
  native.docAdd("click", function (event) {
    if (event.target.closest("#al-menu-toggle")) {
      if (mobile.matches) {
        body.classList.toggle("al-nav-open");
        setToggle(body.classList.contains("al-nav-open"), "Toggle navigation");
      } else {
        const collapsed = body.classList.toggle("al-sidebar-collapsed");
        try { localStorage.setItem(storageKey, String(collapsed)); } catch (error) { /* Storage is optional. */ }
        setToggle(!collapsed, collapsed ? "Expand navigation" : "Collapse navigation");
      }
    } else if (event.target.closest("#al-sidebar-overlay")) {
      body.classList.remove("al-nav-open");
    } else if (mobile.matches && event.target.closest(".al-sidebar a")) {
      body.classList.remove("al-nav-open");
    }
  });
  native.docAdd("keydown", function (event) {
    if (event.key === "Escape") body.classList.remove("al-nav-open");
  });
  mobile.addEventListener("change", syncSidebar);

  function revealContent() {
    const items = doc.querySelectorAll("[data-al-reveal]:not(.al-visible)");
    if (reducedMotion.matches || !("IntersectionObserver" in window)) {
      items.forEach(function (el) { el.classList.add("al-visible"); });
      return;
    }
    const observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) { entry.target.classList.add("al-visible"); observer.unobserve(entry.target); }
      });
    }, { threshold: 0.08, rootMargin: "0px 0px -20px 0px" });
    items.forEach(function (el, index) {
      el.style.transitionDelay = Math.min(index % 6, 5) * 55 + "ms";
      observer.observe(el);
    });
  }

  /* ---------- Replacing the page ---------- */
  function styleRange(source) {
    const start = source.querySelector('meta[name="al-page-styles-start"]');
    const nodes = [];
    for (let node = start && start.nextElementSibling; node && node.name !== "al-page-styles-end"; node = node.nextElementSibling) nodes.push(node);
    return { start: start, nodes: nodes };
  }

  function replaceStyles(next) {
    const current = styleRange(doc);
    const incoming = styleRange(next).nodes.map(function (node) { return doc.importNode(node, true); });
    const pending = incoming.filter(function (node) { return node.tagName === "LINK" && node.rel === "stylesheet"; })
      .map(function (node) { return new Promise(function (done) { node.onload = node.onerror = done; }); });
    let anchor = current.start;
    incoming.forEach(function (node) { anchor.after(node); anchor = node; });
    const limit = new Promise(function (done) { native.setTimeout(done, 3000); });
    return Promise.race([Promise.all(pending), limit]).then(function () {
      return function removeOld() { current.nodes.forEach(function (node) { node.remove(); }); };
    });
  }

  const loadedScripts = new Set(Array.from(doc.scripts).filter(function (s) { return s.src; }).map(function (s) { return s.src; }));
  async function runScripts(container, stillCurrent) {
    for (const old of Array.from(container.querySelectorAll("script"))) {
      if (!stillCurrent()) return;
      const type = (old.type || "").toLowerCase();
      if (type && type !== "text/javascript" && type !== "application/javascript" && type !== "module") continue;
      if (old.src && loadedScripts.has(old.src)) continue;
      const script = doc.createElement("script");
      Array.from(old.attributes).forEach(function (attr) { script.setAttribute(attr.name, attr.value); });
      script.async = false;
      if (old.src) {
        loadedScripts.add(old.src);
        await new Promise(function (done) {
          script.onload = done;
          script.onerror = function () { loadedScripts.delete(old.src); done(); };
          old.replaceWith(script);
        });
      } else {
        script.textContent = old.textContent;
        old.replaceWith(script);
      }
    }
  }

  function closeOverlays() {
    doc.querySelectorAll(".modal-backdrop,.offcanvas-backdrop").forEach(function (el) { el.remove(); });
    body.classList.remove("modal-open", "al-nav-open");
    body.style.removeProperty("overflow");
    body.style.removeProperty("padding-right");
  }

  async function showPage(next, stillCurrent) {
    const removeOldStyles = await replaceStyles(next);
    if (!stillCurrent()) return false;
    endPage();
    closeOverlays();
    doc.title = next.title;
    body.className = next.body.className;
    body.classList.add("al-page-ready");
    const sidebar = doc.getElementById("al-sidebar");
    const scroll = sidebar.scrollTop;
    ["al-sidebar", "al-topbar-heading", "al-user-menu"].forEach(function (id) {
      const from = next.getElementById(id);
      const to = doc.getElementById(id);
      if (from && to) to.replaceWith(doc.importNode(from, true));
    });
    doc.getElementById("al-sidebar").scrollTop = scroll;
    syncSidebar();
    const content = doc.importNode(next.getElementById("al-page-content"), true);
    doc.getElementById("al-page-content").replaceWith(content);
    const scripts = doc.getElementById("al-page-scripts");
    const nextScripts = next.getElementById("al-page-scripts");
    if (scripts) scripts.innerHTML = nextScripts ? nextScripts.innerHTML : "";
    removeOldStyles();
    stopLoading();
    revealContent();
    pageScriptsRunning = true;
    await runScripts(content, stillCurrent);
    if (scripts && stillCurrent()) await runScripts(scripts, stillCurrent);
    return true;
  }

  function showProblem(status, text) {
    const messages = {
      0: ["You appear to be offline", "Check your connection, then try again."],
      403: ["You don't have access to this page", "Ask a school administrator if you need it for your work."],
      404: ["We couldn't find that page", "It may have been moved or removed."],
    };
    const message = messages[status] || ["This page could not be opened", "Please try again. If it keeps happening, tell your school administrator."];
    endPage();
    const content = doc.getElementById("al-page-content");
    content.innerHTML = '<div class="al-problem" role="alert"><i class="bi bi-exclamation-circle" aria-hidden="true"></i><h1></h1><p></p>'
      + '<div class="d-flex gap-2 justify-content-center"><button type="button" class="btn btn-primary" data-al-retry>Try again</button>'
      + '<a class="btn btn-outline-secondary" href="/workspace/">Go to Home</a></div></div>';
    content.querySelector("h1").textContent = message[0];
    content.querySelector("p").textContent = text || message[1];
    content.querySelector("[data-al-retry]").addEventListener("click", function () { reload(); });
    doc.title = message[0] + " | AcademiaLink";
    stopLoading();
  }

  /* ---------- Requests ---------- */
  const stripHash = function (url) { return String(url).split("#")[0]; };
  let currentUrl = stripHash(location.href);
  let visitId = 0;
  let controller = null;
  let submitting = false;

  function fileName(response, url) {
    const header = response.headers.get("Content-Disposition") || "";
    const encoded = /filename\*=(?:UTF-8'')?([^;]+)/i.exec(header);
    const plain = /filename="?([^";]+)"?/i.exec(header);
    try { if (encoded) return decodeURIComponent(encoded[1].replace(/"/g, "").trim()); } catch (error) { /* Use the plain name. */ }
    return plain ? plain[1].trim() : (new URL(url).pathname.split("/").filter(Boolean).pop() || "download");
  }

  async function saveFile(response, url) {
    const name = fileName(response, url);
    const href = URL.createObjectURL(await response.blob());
    const link = doc.createElement("a");
    link.href = href;
    link.download = name;
    link.setAttribute("data-al-native", "");
    body.appendChild(link);
    link.click();
    link.remove();
    native.setTimeout(function () { URL.revokeObjectURL(href); }, 60000);
    toast(name + " downloaded", "success");
  }

  function leavingIsAllowed() {
    // Respect pages that warn about unsaved work.
    const event = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(event);
    return !event.defaultPrevented || window.confirm("Leave this page? Changes you haven't saved will be lost.");
  }

  /**
   * options: method, body, history ("push" | "replace" | "none"), scroll
   * (number or null for the top). Resolves to true when a page was shown.
   */
  async function request(url, options) {
    options = options || {};
    const method = options.method || "GET";
    const isForm = method !== "GET";
    if (submitting) return false;
    const id = ++visitId;
    const stillCurrent = function () { return id === visitId; };
    if (controller) controller.abort();
    controller = new AbortController();
    submitting = isForm;
    startLoading(!isForm && !options.quiet);
    try {
      const response = await fetch(url, {
        method: method,
        body: options.body,
        credentials: "same-origin",
        headers: { Accept: "text/html,application/xhtml+xml,*/*;q=0.8", "X-AcademiaLink-Navigation": "1" },
        // A started form submission must finish, so it is never aborted.
        signal: isForm ? undefined : controller.signal,
      });
      if (!stillCurrent()) return false;
      const external = response.headers.get("X-AcademiaLink-Location");
      if (external) { location.assign(external); return true; }
      const type = response.headers.get("Content-Type") || "";
      const finalUrl = response.url || new URL(url, location.href).href;
      const attached = /attachment/i.test(response.headers.get("Content-Disposition") || "");

      if (response.ok && (attached || (type.indexOf("text/html") === -1 && type.indexOf("json") === -1))) {
        if (attached || isForm) { await saveFile(response, finalUrl); stopLoading(); return true; }
        location.assign(finalUrl);
        return true;
      }
      if (type.indexOf("json") !== -1) {
        const data = await response.json();
        stopLoading();
        if (data.status === "offline_queued") { toast("You are offline. Nothing was saved yet.", "error"); return false; }
        const good = response.ok && data.ok !== false && data.success !== false && data.status !== "error";
        const text = data.message || data.error || data.detail || (good ? "Saved" : "That could not be completed.");
        toast(typeof text === "string" ? text : "That could not be completed.", good ? "success" : "error");
        submitting = false;
        if (good && isForm) { const to = data.redirect_url || data.redirect; if (to) visit(to); else reload(); }
        return good;
      }

      const html = await response.text();
      if (!stillCurrent()) return false;
      const next = new DOMParser().parseFromString(html, "text/html");
      if (!next.getElementById("al-page-content") || !next.querySelector('meta[name="al-page-styles-start"]')) {
        if (response.ok) { location.assign(finalUrl); return true; }
        if (isForm) {
          stopLoading();
          const reason = (next.body.textContent || "").replace(/\s+/g, " ").trim();
          toast(reason && reason.length < 160 ? reason : "That could not be completed. Please check the form and try again.", "error");
          return false;
        }
        if (options.history !== "none") rememberUrl(finalUrl, options.history);
        showProblem(response.status);
        return false;
      }

      // Show the address the server settled on, keeping any #section.
      const hash = isForm ? "" : new URL(url, location.href).hash;
      const samePage = stripHash(finalUrl).split("?")[0] === currentUrl.split("?")[0];
      const invalidForm = isForm && !response.redirected;
      const keepScroll = isForm && samePage ? window.scrollY : null;
      if (!invalidForm && options.history !== "none") rememberUrl(finalUrl + hash, samePage && isForm ? "replace" : options.history);
      else if (options.history === "none") currentUrl = stripHash(finalUrl);
      if (!(await showPage(next, stillCurrent))) return false;

      const target = hash && doc.getElementById(decodeURIComponent(hash.slice(1)));
      const problem = invalidForm && doc.querySelector("#al-page-content .is-invalid,#al-page-content .invalid-feedback,#al-page-content .errorlist,#al-page-content .text-danger,#al-page-content .alert-danger");
      if (target) target.scrollIntoView();
      else if (problem) problem.scrollIntoView({ block: "center" });
      else window.scrollTo({ top: options.scroll != null ? options.scroll : (keepScroll || 0), behavior: "instant" });
      if (!options.quiet) {
        const focus = doc.querySelector("#al-page-content [autofocus]") || doc.getElementById("al-page-content");
        focus.focus({ preventScroll: true });
        announcer.textContent = doc.title;
      }
      return true;
    } catch (error) {
      if (error.name === "AbortError" || !stillCurrent()) return false;
      if (error instanceof TypeError) {
        if (isForm) toast("Connection problem. Your changes may not have been saved.", "error");
        else showProblem(0);
      } else {
        console.error(error);
        if (isForm) toast("The page could not be updated. Refresh to see the latest information.", "error");
        else location.assign(url);
      }
      return false;
    } finally {
      if (isForm) submitting = false;
      if (stillCurrent()) stopLoading();
    }
  }

  function rememberUrl(url, mode) {
    const state = { academialink: true, scroll: 0 };
    if (mode === "replace" || stripHash(url) === stripHash(location.href)) history.replaceState(state, "", url);
    else history.pushState(state, "", url);
    currentUrl = stripHash(url);
  }
  function rememberScroll() {
    history.replaceState(Object.assign({}, history.state, { academialink: true, scroll: window.scrollY }), "");
  }

  function visit(url, options) {
    const target = new URL(url, location.href);
    if (target.origin !== location.origin) { location.assign(target.href); return Promise.resolve(false); }
    rememberScroll();
    return request(target.href, Object.assign({ history: "push" }, options));
  }
  function reload() {
    return request(stripHash(location.href), { history: "none", scroll: window.scrollY, quiet: true });
  }

  /* ---------- Links, forms and the Back button ---------- */
  const nativePaths = /^\/(admin|static|media)\//;
  // Listening on window lets a page's own handlers run, and cancel, first.
  native.winAdd("click", function (event) {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const link = event.target.closest("a[href]");
    if (!link || link.hasAttribute("data-al-native") || link.hasAttribute("download") || (link.target && link.target !== "_self")) return;
    if (link.hasAttribute("data-bs-toggle") || link.getAttribute("href").charAt(0) === "#") return;
    const url = new URL(link.href, location.href);
    if (url.origin !== location.origin || !/^https?:$/.test(url.protocol) || nativePaths.test(url.pathname)) return;
    if (url.hash && stripHash(url.href) === stripHash(location.href)) return;
    event.preventDefault();
    if (!leavingIsAllowed()) return;
    link.classList.add("is-opening");
    visit(url.href);
  });

  /** Send a form without refreshing. Returns false when the browser should send it. */
  function sendForm(form, button) {
    if (form.hasAttribute("data-al-native")) return false;
    const attribute = function (name) {
      return (button && button.getAttribute("form" + name)) || form.getAttribute(name) || "";
    };
    const target = attribute("target");
    const method = (attribute("method") || "get").toUpperCase();
    if ((target && target !== "_self") || method === "DIALOG") return false;
    const url = new URL(attribute("action") || stripHash(location.href), location.href);
    if (url.origin !== location.origin || nativePaths.test(url.pathname)) return false;
    const data = new FormData(form);
    if (button && button.name) data.append(button.name, button.value);
    if (method === "GET") {
      url.search = new URLSearchParams(Array.from(data).filter(function (pair) { return typeof pair[1] === "string"; })).toString();
      visit(url.href);
      return true;
    }
    if (submitting) return true;
    if (button) { button.classList.add("al-busy"); button.setAttribute("aria-busy", "true"); button.disabled = true; }
    rememberScroll();
    request(url.href, { method: method, body: data, history: "push" }).finally(function () {
      if (button) { button.classList.remove("al-busy"); button.removeAttribute("aria-busy"); button.disabled = false; }
    });
    return true;
  }
  native.winAdd("submit", function (event) {
    if (!event.defaultPrevented && sendForm(event.target, event.submitter)) event.preventDefault();
  });
  // Filters call form.submit() from a script, which never fires a submit event.
  const nativeSubmit = HTMLFormElement.prototype.submit;
  HTMLFormElement.prototype.submit = function () {
    if (!sendForm(this)) nativeSubmit.call(this);
  };

  if ("scrollRestoration" in history) history.scrollRestoration = "manual";
  native.winAdd("popstate", function (event) {
    if (stripHash(location.href) === currentUrl) return;
    request(location.href, { history: "none", scroll: (event.state && event.state.scroll) || 0 });
  });
  history.replaceState(Object.assign({ scroll: 0 }, history.state, { academialink: true }), "");
  if (history.state.scroll) {
    native.winAdd("load", function () { window.scrollTo({ top: history.state.scroll, behavior: "instant" }); });
  }
  native.winAdd("pagehide", rememberScroll);

  window.AcademiaLink = { visit: visit, reload: reload, toast: toast };
  syncSidebar();
  body.classList.add("al-page-ready");
  revealContent();
})();
