(function (global) {
  "use strict";

  var MAX_TILT_DEG = 4;
  var MAX_MAGNET_PX = 5;
  var DEFAULT_COUNTER_DURATION_MS = 680;

  var state = {
    globalsBound: false,
    resizeRaf: 0,
    blurObserver: null,
    navObservers: [],
    trackedIndicators: [],
    counterRafs: new WeakMap(),
    pointerRafs: new WeakMap()
  };

  function prefersReducedMotion() {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return false;
    }
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  function clamp(val, min, max) {
    return val < min ? min : val > max ? max : val;
  }

  function resolveRoot(rootEl) {
    if (!rootEl) return document;
    if (typeof rootEl === "string") {
      return document.querySelector(rootEl) || document;
    }
    return rootEl;
  }

  function collectTargets(root, selector) {
    var list = [];
    if (!root || typeof root.querySelectorAll !== "function") return list;
    if (typeof root.matches === "function" && root.matches(selector)) {
      list.push(root);
    }
    var found = root.querySelectorAll(selector);
    for (var i = 0; i < found.length; i++) {
      list.push(found[i]);
    }
    return list;
  }

  /* ------------------------------------------------------------------------
     1. BLUR TEXT ([data-blur-text])
     ------------------------------------------------------------------------ */
  function getBlurObserver() {
    if (state.blurObserver || typeof IntersectionObserver !== "function") {
      return state.blurObserver;
    }
    state.blurObserver = new IntersectionObserver(
      function (entries) {
        for (var i = 0; i < entries.length; i++) {
          if (entries[i].isIntersecting) {
            revealBlurTarget(entries[i].target);
            state.blurObserver.unobserve(entries[i].target);
          }
        }
      },
      { threshold: 0.08 }
    );
    return state.blurObserver;
  }

  function revealBlurTarget(el) {
    if (!el || !el.isConnected) return;
    var words = el.querySelectorAll(".blur-word");
    requestAnimationFrame(function () {
      for (var i = 0; i < words.length; i++) {
        words[i].classList.add("revealed");
      }
    });
  }

  function splitNodeToBlurWords(node, counter, inheritShiny) {
    var frag = document.createDocumentFragment();
    var text = node.nodeValue || "";
    var tokens = text.split(/(\s+)/);
    for (var i = 0; i < tokens.length; i++) {
      var token = tokens[i];
      if (!token) continue;
      if (/^\s+$/.test(token)) {
        frag.appendChild(document.createTextNode(token));
      } else {
        var span = document.createElement("span");
        span.className = inheritShiny ? "blur-word shiny-text" : "blur-word";
        span.style.setProperty("--blur-delay", counter.index * counter.stepMs + "ms");
        span.textContent = token;
        counter.index += 1;
        frag.appendChild(span);
      }
    }
    return frag;
  }

  function processBlurElement(el, counter, parentShiny) {
    var hasShiny = parentShiny || (el.classList && el.classList.contains("shiny-text"));
    if (hasShiny && el.classList && el.classList.contains("shiny-text") && !el.hasAttribute("data-blur-text")) {
      // Remove shiny-text from inline wrapper so background-clip: text applies cleanly on each inline-block word
      el.classList.remove("shiny-text");
    }
    var children = Array.prototype.slice.call(el.childNodes);
    for (var i = 0; i < children.length; i++) {
      var child = children[i];
      if (child.nodeType === 3) {
        if (child.nodeValue && child.nodeValue.trim().length > 0) {
          el.replaceChild(splitNodeToBlurWords(child, counter, hasShiny), child);
        }
      } else if (child.nodeType === 1 && !child.classList.contains("blur-word")) {
        processBlurElement(child, counter, hasShiny);
      }
    }
  }

  function bindBlurText(root) {
    var targets = collectTargets(root, "[data-blur-text]");
    var reduced = prefersReducedMotion();
    var observer = reduced ? null : getBlurObserver();

    for (var i = 0; i < targets.length; i++) {
      var el = targets[i];
      if (el.dataset.blurBound === "1") continue;
      el.dataset.blurBound = "1";
      el.dataset.motionBound = "1";

      var stepMs = parseInt(el.getAttribute("data-blur-step") || "45", 10);
      if (!Number.isFinite(stepMs) || stepMs < 0) stepMs = 45;

      processBlurElement(el, { index: 0, stepMs: stepMs }, false);

      if (reduced) {
        var words = el.querySelectorAll(".blur-word");
        for (var j = 0; j < words.length; j++) {
          words[j].classList.add("revealed");
        }
      } else if (observer) {
        observer.observe(el);
      } else {
        revealBlurTarget(el);
      }
    }
  }

  /* ------------------------------------------------------------------------
     2. SPOTLIGHT, 3D TILT & MAGNETIC CTA
     ------------------------------------------------------------------------ */
  function cancelPointerRaf(el) {
    var rafId = state.pointerRafs.get(el);
    if (rafId) {
      cancelAnimationFrame(rafId);
      state.pointerRafs.delete(el);
    }
  }

  function bindInteractiveCards(root) {
    var selector = "[data-spotlight], [data-tilt], [data-magnet]";
    var targets = collectTargets(root, selector);
    var reduced = prefersReducedMotion();

    for (var i = 0; i < targets.length; i++) {
      var el = targets[i];
      var needSpot = el.hasAttribute("data-spotlight") && el.dataset.spotlightBound !== "1";
      var needTilt = el.hasAttribute("data-tilt") && el.dataset.tiltBound !== "1";
      var needMagnet = el.hasAttribute("data-magnet") && el.dataset.magnetBound !== "1";

      if (!needSpot && !needTilt && !needMagnet) continue;

      if (needSpot) el.dataset.spotlightBound = "1";
      if (needTilt) el.dataset.tiltBound = "1";
      if (needMagnet) el.dataset.magnetBound = "1";

      if (el.dataset.motionBound === "1") continue;
      el.dataset.motionBound = "1";

      attachPointerMechanics(el, reduced);
    }
  }

  function attachPointerMechanics(el, reduced) {
    function onPointerMove(e) {
      if (e.pointerType === "touch") return;
      if (!el.isConnected) return;

      var clientX = e.clientX;
      var clientY = e.clientY;

      cancelPointerRaf(el);
      var rafId = requestAnimationFrame(function () {
        state.pointerRafs.delete(el);
        if (!el.isConnected) return;

        var rect = el.getBoundingClientRect();
        if (!rect.width || !rect.height) return;

        var relX = clientX - rect.left;
        var relY = clientY - rect.top;

        if (el.hasAttribute("data-spotlight")) {
          el.style.setProperty("--mx", relX.toFixed(1) + "px");
          el.style.setProperty("--my", relY.toFixed(1) + "px");
          el.classList.add("is-spotlight-active");
        }

        if (reduced) return;

        var nx = clamp(relX / rect.width, 0, 1);
        var ny = clamp(relY / rect.height, 0, 1);

        if (el.hasAttribute("data-tilt")) {
          var tiltAttr = parseFloat(el.getAttribute("data-tilt") || "");
          var maxTilt = Number.isFinite(tiltAttr) && tiltAttr > 0 ? Math.min(MAX_TILT_DEG, tiltAttr) : MAX_TILT_DEG;
          var rx = clamp((0.5 - ny) * 2 * maxTilt, -MAX_TILT_DEG, MAX_TILT_DEG);
          var ry = clamp((nx - 0.5) * 2 * maxTilt, -MAX_TILT_DEG, MAX_TILT_DEG);
          el.classList.add("is-tilting");
          el.style.setProperty("--rx", rx.toFixed(2) + "deg");
          el.style.setProperty("--ry", ry.toFixed(2) + "deg");
        }

        if (el.hasAttribute("data-magnet")) {
          var magAttr = parseFloat(el.getAttribute("data-magnet") || "");
          var maxPull = Number.isFinite(magAttr) && magAttr > 0 ? Math.min(MAX_MAGNET_PX, magAttr) : MAX_MAGNET_PX;
          var tx = clamp((nx - 0.5) * 2 * maxPull, -MAX_MAGNET_PX, MAX_MAGNET_PX);
          var ty = clamp((ny - 0.5) * 2 * maxPull, -MAX_MAGNET_PX, MAX_MAGNET_PX);
          el.classList.add("is-magnetizing");
          el.style.setProperty("--tx", tx.toFixed(2) + "px");
          el.style.setProperty("--ty", ty.toFixed(2) + "px");
        }
      });
      state.pointerRafs.set(el, rafId);
    }

    function onPointerLeave() {
      cancelPointerRaf(el);
      if (el.hasAttribute("data-spotlight")) {
        el.classList.remove("is-spotlight-active");
      }
      if (el.hasAttribute("data-tilt")) {
        el.classList.remove("is-tilting");
        el.style.setProperty("--rx", "0deg");
        el.style.setProperty("--ry", "0deg");
      }
      if (el.hasAttribute("data-magnet")) {
        el.classList.remove("is-magnetizing");
        el.style.setProperty("--tx", "0px");
        el.style.setProperty("--ty", "0px");
      }
    }

    el.addEventListener("pointermove", onPointerMove, { passive: true });
    el.addEventListener("pointerleave", onPointerLeave, { passive: true });
    el.addEventListener("pointercancel", onPointerLeave, { passive: true });
  }

  /* ------------------------------------------------------------------------
     3. CLICK RIPPLE (.orbit-ripple)
     ------------------------------------------------------------------------ */
  function spawnRipple(target, clientX, clientY) {
    if (!target || target.disabled || target.hasAttribute("data-no-ripple")) return;
    var rect = target.getBoundingClientRect();
    if (!rect.width || !rect.height) return;

    var size = Math.max(rect.width, rect.height) * 2.1;
    var x = clientX && clientY ? clientX - rect.left : rect.width / 2;
    var y = clientX && clientY ? clientY - rect.top : rect.height / 2;

    var ripple = document.createElement("span");
    ripple.className = "orbit-ripple";
    ripple.style.width = size + "px";
    ripple.style.height = size + "px";
    ripple.style.left = x + "px";
    ripple.style.top = y + "px";
    ripple.setAttribute("aria-hidden", "true");

    target.appendChild(ripple);

    var cleaned = false;
    function cleanup() {
      if (cleaned) return;
      cleaned = true;
      ripple.removeEventListener("animationend", cleanup);
      if (ripple.parentNode) {
        ripple.parentNode.removeChild(ripple);
      }
    }

    ripple.addEventListener("animationend", cleanup);
    setTimeout(cleanup, 700);
  }

  function bindGlobalRipples() {
    if (state.globalsBound) return;
    state.globalsBound = true;

    document.addEventListener(
      "pointerdown",
      function (e) {
        if (e.button && e.button !== 0) return;
        var target = e.target && typeof e.target.closest === "function"
          ? e.target.closest(".btn, .corridor-btn, [data-ripple]")
          : null;
        if (!target) return;
        spawnRipple(target, e.clientX, e.clientY);
      },
      { passive: true }
    );

    window.addEventListener(
      "resize",
      function () {
        if (state.resizeRaf) cancelAnimationFrame(state.resizeRaf);
        state.resizeRaf = requestAnimationFrame(function () {
          state.resizeRaf = 0;
          syncTrackedIndicators();
        });
      },
      { passive: true }
    );
  }

  /* ------------------------------------------------------------------------
     4. SLIDING TAB PILL (.sliding-pill / .tab-indicator / .subtab-indicator)
     ------------------------------------------------------------------------ */
  function registerTrackedIndicator(container, activeSelector) {
    for (var i = 0; i < state.trackedIndicators.length; i++) {
      if (state.trackedIndicators[i].container === container) {
        state.trackedIndicators[i].activeSelector = activeSelector;
        return;
      }
    }
    state.trackedIndicators.push({
      container: container,
      activeSelector: activeSelector
    });
  }

  function ensureIndicatorElement(container) {
    var children = container.children;
    for (var i = 0; i < children.length; i++) {
      var child = children[i];
      if (
        child.classList.contains("sliding-pill") ||
        child.classList.contains("tab-indicator") ||
        child.classList.contains("subtab-indicator")
      ) {
        if (!child.classList.contains("sliding-pill")) {
          child.classList.add("sliding-pill");
        }
        return child;
      }
    }

    var pill = document.createElement("span");
    var isSideNav = container.classList.contains("side-nav") || container.id === "nav-tabs";
    pill.className = isSideNav ? "sliding-pill tab-indicator" : "sliding-pill subtab-indicator";
    pill.setAttribute("aria-hidden", "true");
    container.insertBefore(pill, container.firstChild);
    return pill;
  }

  function updateSlidingIndicator(containerSelector, activeSelector) {
    var container =
      typeof containerSelector === "string"
        ? document.querySelector(containerSelector)
        : containerSelector;
    if (!container || !container.isConnected) return false;

    var selector = activeSelector || ".active";
    container.classList.add("has-sliding-pill");
    var pill = ensureIndicatorElement(container);
    registerTrackedIndicator(container, selector);

    var activeEl = container.querySelector(selector);
    if (!activeEl || container.offsetWidth === 0 || activeEl.offsetWidth === 0 || activeEl.offsetHeight === 0) {
      pill.style.opacity = "0";
      return false;
    }

    var x = activeEl.offsetLeft;
    var y = activeEl.offsetTop;
    var w = activeEl.offsetWidth;
    var h = activeEl.offsetHeight;

    pill.style.width = w + "px";
    pill.style.height = h + "px";
    pill.style.transform = "translate3d(" + x + "px, " + y + "px, 0)";
    pill.style.opacity = "1";
    return true;
  }

  function syncTrackedIndicators() {
    for (var i = state.trackedIndicators.length - 1; i >= 0; i--) {
      var entry = state.trackedIndicators[i];
      if (!entry.container || !entry.container.isConnected) {
        state.trackedIndicators.splice(i, 1);
        continue;
      }
      updateSlidingIndicator(entry.container, entry.activeSelector);
    }
  }

  function mountTabIndicator(containerSelector, activeSelector) {
    var container = document.querySelector(containerSelector);
    if (!container) return;

    updateSlidingIndicator(container, activeSelector);

    if (container.dataset.indicatorBound === "1") return;
    container.dataset.indicatorBound = "1";

    if (typeof MutationObserver === "function") {
      var mo = new MutationObserver(function () {
        requestAnimationFrame(function () {
          updateSlidingIndicator(container, activeSelector);
        });
      });
      mo.observe(container, {
        attributes: true,
        attributeFilter: ["class"],
        subtree: true
      });
      state.navObservers.push(mo);
    }

    container.addEventListener(
      "click",
      function () {
        requestAnimationFrame(function () {
          updateSlidingIndicator(container, activeSelector);
        });
      },
      { passive: true }
    );
  }

  function mountDefaultIndicators() {
    mountTabIndicator("#nav-tabs", ".nav-btn.active");
    mountTabIndicator("#insp-subtabs", ".subtab.active");
  }

  /* ------------------------------------------------------------------------
     5. TELEMETRY COUNTERS ([data-count-up])
     ------------------------------------------------------------------------ */
  function formatCounterValue(value, decimals, formatMode) {
    var fixed = decimals > 0 ? value.toFixed(decimals) : String(Math.round(value));
    if (formatMode === "en-IN" || formatMode === "comma") {
      var locale = formatMode === "en-IN" ? "en-IN" : "en-US";
      return Number(fixed).toLocaleString(locale, {
        minimumFractionDigits: decimals,
        maximumFractionDigits: decimals
      });
    }
    return fixed;
  }

  function inferDecimals(rawTarget, explicitDecimals) {
    if (explicitDecimals !== null && explicitDecimals !== "") {
      var parsed = parseInt(explicitDecimals, 10);
      if (Number.isFinite(parsed) && parsed >= 0) return parsed;
    }
    var dotIdx = rawTarget.indexOf(".");
    if (dotIdx === -1) return 0;
    return rawTarget.length - dotIdx - 1;
  }

  function animateSingleCounter(el) {
    var rawTarget = (el.getAttribute("data-count-up") || "").trim();
    if (!rawTarget) return;

    var target = parseFloat(rawTarget);
    if (!Number.isFinite(target)) return;

    var prevRaf = state.counterRafs.get(el);
    if (prevRaf) {
      cancelAnimationFrame(prevRaf);
      state.counterRafs.delete(el);
    }

    var prefix = el.getAttribute("data-count-prefix") || "";
    var suffix = el.getAttribute("data-count-suffix") || "";
    var formatMode = el.getAttribute("data-count-format") || "";
    var decimals = inferDecimals(rawTarget, el.getAttribute("data-count-decimals"));
    var fromAttr = parseFloat(el.getAttribute("data-count-from") || "0");
    var startVal = Number.isFinite(fromAttr) ? fromAttr : 0;
    var durationAttr = parseInt(el.getAttribute("data-count-duration") || "", 10);
    var duration = Number.isFinite(durationAttr) && durationAttr > 0 ? durationAttr : DEFAULT_COUNTER_DURATION_MS;

    el.dataset.countAnimatedTarget = rawTarget;

    if (prefersReducedMotion()) {
      el.textContent = prefix + formatCounterValue(target, decimals, formatMode) + suffix;
      return;
    }

    var startTime = null;
    function step(timestamp) {
      if (!el.isConnected) {
        state.counterRafs.delete(el);
        return;
      }
      if (startTime === null) startTime = timestamp;
      var elapsed = timestamp - startTime;
      var progress = clamp(elapsed / duration, 0, 1);
      var eased = 1 - Math.pow(1 - progress, 3);
      var current = startVal + (target - startVal) * eased;

      el.textContent = prefix + formatCounterValue(current, decimals, formatMode) + suffix;

      if (progress < 1) {
        var nextId = requestAnimationFrame(step);
        state.counterRafs.set(el, nextId);
      } else {
        el.textContent = prefix + formatCounterValue(target, decimals, formatMode) + suffix;
        state.counterRafs.delete(el);
      }
    }

    var rafId = requestAnimationFrame(step);
    state.counterRafs.set(el, rafId);
  }

  function animateCounters(rootEl) {
    var root = resolveRoot(rootEl);
    var targets = collectTargets(root, "[data-count-up]");
    for (var i = 0; i < targets.length; i++) {
      animateSingleCounter(targets[i]);
    }
  }

  function animateUnboundCounters(root) {
    var targets = collectTargets(root, "[data-count-up]");
    for (var i = 0; i < targets.length; i++) {
      var el = targets[i];
      var rawTarget = (el.getAttribute("data-count-up") || "").trim();
      if (el.dataset.countAnimatedTarget === rawTarget) continue;
      animateSingleCounter(el);
    }
  }

  /* ------------------------------------------------------------------------
     PUBLIC API: window.OrbitMotion
     ------------------------------------------------------------------------ */
  function initAll() {
    bindGlobalRipples();
    bindBlurText(document);
    bindInteractiveCards(document);
    mountDefaultIndicators();
    animateUnboundCounters(document);
  }

  function rebindDynamic(rootEl) {
    var root = resolveRoot(rootEl);
    bindBlurText(root);
    bindInteractiveCards(root);
    animateUnboundCounters(root);
    mountDefaultIndicators();
    syncTrackedIndicators();
  }

  var OrbitMotion = {
    initAll: initAll,
    rebindDynamic: rebindDynamic,
    animateCounters: animateCounters,
    updateSlidingIndicator: updateSlidingIndicator
  };

  global.OrbitMotion = OrbitMotion;
})(typeof window !== "undefined" ? window : globalThis);
