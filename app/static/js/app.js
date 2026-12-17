/* Road Accident Reporting: small, dependency-free interactions.
   Every page also works without JavaScript; this file only enhances it. */
(function () {
  "use strict";
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  document.documentElement.classList.remove("no-js");
  if (reduceMotion) document.documentElement.classList.add("no-motion");

  /* ---------- Top loading bar on navigation ---------- */
  const progress = $(".progress");
  function startProgress() {
    if (progress) { progress.classList.remove("run"); void progress.offsetWidth; progress.classList.add("run"); }
  }
  // Skeleton screen: only if the next page is slow (e.g. statistics), never for fast pages.
  let skeletonTimer = null;
  function showSkeletonSoon() {
    const content = $(".shell .content");
    if (!content) return;
    clearTimeout(skeletonTimer);
    skeletonTimer = setTimeout(() => {
      const sk = document.createElement("div");
      sk.className = "skeleton-screen";
      sk.setAttribute("aria-hidden", "true");
      sk.innerHTML =
        '<div class="skeleton sk-title"></div><div class="skeleton sk-line"></div>' +
        '<div class="sk-kpis">' + '<div class="skeleton sk-kpi"></div>'.repeat(4) + "</div>" +
        '<div class="skeleton sk-card"></div><div class="skeleton sk-card"></div>';
      content.setAttribute("aria-busy", "true");
      content.appendChild(sk);
    }, 350);
  }
  document.addEventListener("click", (e) => {
    const a = e.target.closest("a[href]");
    if (!a || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || a.target === "_blank") return;
    const url = new URL(a.href, location.href);
    if (url.origin === location.origin && url.pathname !== location.pathname && !a.hasAttribute("download")) {
      startProgress();
      showSkeletonSoon();
    }
  });
  window.addEventListener("pageshow", () => {
    clearTimeout(skeletonTimer);
    $$(".skeleton-screen").forEach((s) => s.remove());
    $(".shell .content")?.removeAttribute("aria-busy");
    if (progress) progress.classList.remove("run");
    $$(".btn.is-loading").forEach((b) => { b.classList.remove("is-loading"); b.disabled = false; });
  });

  /* ---------- Sidebar drawer (mobile) ---------- */
  const body = document.body;
  $$("[data-nav-toggle]").forEach((btn) =>
    btn.addEventListener("click", () => {
      const open = body.classList.toggle("nav-open");
      $$("[data-nav-toggle]").forEach((b) => b.setAttribute("aria-expanded", String(open)));
    })
  );

  /* ---------- Dropdowns ---------- */
  $$("[data-dropdown]").forEach((dd) => {
    const trigger = $("[data-dropdown-trigger]", dd);
    trigger.addEventListener("click", (e) => {
      e.stopPropagation();
      const open = !dd.classList.contains("open");
      $$("[data-dropdown].open").forEach((o) => o.classList.remove("open"));
      dd.classList.toggle("open", open);
      trigger.setAttribute("aria-expanded", String(open));
    });
  });
  document.addEventListener("click", (e) => {
    $$("[data-dropdown].open").forEach((dd) => {
      if (!dd.contains(e.target)) { dd.classList.remove("open"); $("[data-dropdown-trigger]", dd).setAttribute("aria-expanded", "false"); }
    });
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    $$("[data-dropdown].open").forEach((dd) => dd.classList.remove("open"));
    body.classList.remove("nav-open");
    closeModal(false);
  });

  /* ---------- Topbar shadow on scroll ---------- */
  const topbar = $(".topbar");
  if (topbar) {
    const onScroll = () => topbar.classList.toggle("scrolled", window.scrollY > 4);
    window.addEventListener("scroll", onScroll, { passive: true });
    onScroll();
  }

  /* ---------- Toasts (flash messages) ---------- */
  $$(".toast").forEach((t) => {
    const dismiss = () => { t.classList.add("out"); setTimeout(() => t.remove(), 300); };
    $("button", t)?.addEventListener("click", dismiss);
    setTimeout(dismiss, 5000);
  });

  /* ---------- Confirm dialog for risky actions ---------- */
  const backdrop = $("#confirm");
  let pendingForm = null;
  function closeModal(confirmed) {
    if (!backdrop || !backdrop.classList.contains("open")) return;
    backdrop.classList.remove("open");
    if (confirmed && pendingForm) { pendingForm.dataset.confirmed = "1"; pendingForm.requestSubmit(); }
    pendingForm = null;
  }
  if (backdrop) {
    $("[data-confirm-ok]", backdrop).addEventListener("click", () => closeModal(true));
    $("[data-confirm-cancel]", backdrop).addEventListener("click", () => closeModal(false));
    backdrop.addEventListener("click", (e) => { if (e.target === backdrop) closeModal(false); });
  }

  /* ---------- Forms: confirm + loading state (prevents double submit) ---------- */
  $$("form").forEach((form) =>
    form.addEventListener("submit", (e) => {
      if (form.dataset.confirm && !form.dataset.confirmed && backdrop) {
        e.preventDefault();
        pendingForm = form;
        $("[data-confirm-title]", backdrop).textContent = form.dataset.confirm;
        $("[data-confirm-text]", backdrop).textContent = form.dataset.confirmText || "";
        const ok = $("[data-confirm-ok]", backdrop);
        ok.textContent = form.dataset.confirmButton || "Confirm";
        backdrop.classList.add("open");
        setTimeout(() => ok.focus(), 50);
        return;
      }
      if (!form.checkValidity()) return;
      const btn = e.submitter || $("button[type=submit], button:not([type])", form);
      if (btn && btn.classList.contains("btn")) {
        btn.classList.add("is-loading");
        setTimeout(() => (btn.disabled = true), 0);   // after the browser has collected the form data
      }
      startProgress();
    })
  );

  /* ---------- Password show / hide ---------- */
  $$("[data-reveal]").forEach((btn) => {
    const input = document.getElementById(btn.dataset.reveal);
    btn.addEventListener("click", () => {
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      btn.setAttribute("aria-pressed", String(show));
      btn.setAttribute("aria-label", show ? "Hide password" : "Show password");
      $("use", btn).setAttribute("href", show ? "#i-eye-off" : "#i-eye");
    });
  });

  /* ---------- Live password rules (8+ characters, a number) and match ---------- */
  $$("[data-pw-rules]").forEach((list) => {
    const input = document.getElementById(list.dataset.pwRules);
    const again = list.dataset.pwAgain ? document.getElementById(list.dataset.pwAgain) : null;
    const rules = {
      length: (v) => v.length >= 8,
      number: (v) => /\d/.test(v),
      match: (v) => again && v.length > 0 && v === again.value,
    };
    const update = () => {
      $$("li[data-rule]", list).forEach((li) => {
        const ok = rules[li.dataset.rule](input.value);
        li.classList.toggle("ok", ok);
      });
    };
    input.addEventListener("input", update);
    again?.addEventListener("input", update);
    update();
  });

  /* ---------- Register: show the hospital and code fields only when needed ---------- */
  const roleSelect = $("[data-role-select]");
  if (roleSelect) {
    const hospital = $("[data-show-for-hospital]");
    const code = $("[data-show-for-code]");
    const sync = () => {
      const opt = roleSelect.selectedOptions[0];
      const needsHospital = roleSelect.value === "HOSPITAL";
      const needsCode = opt && opt.dataset.needsCode === "1";
      hospital.classList.toggle("is-hidden", !needsHospital);
      code.classList.toggle("is-hidden", !needsCode);
      $("select", hospital).required = needsHospital;
      $("input", code).required = needsCode;
      if (needsHospital) hospital.classList.add("slide");
      if (needsCode) code.classList.add("slide");
    };
    roleSelect.addEventListener("change", sync);
    sync();
  }

  /* ---------- Report form: add / remove vehicle and victim rows ---------- */
  function hasValue(row) {
    return $$("input, select", row).some((el) => el.value.trim() !== "");
  }
  $$("[data-repeat]").forEach((group) => {
    const rows = $$(".repeat-item", group);
    const addBtn = $("[data-repeat-add]", group);
    const minVisible = Number(group.dataset.min || 0);
    rows.forEach((row, i) => { if (i >= minVisible && !hasValue(row)) row.classList.add("is-hidden"); });
    const refresh = () => {
      const hidden = rows.filter((r) => r.classList.contains("is-hidden"));
      addBtn.classList.toggle("is-hidden", hidden.length === 0);
      group.dispatchEvent(new CustomEvent("rows-changed", { bubbles: true }));
    };
    addBtn.addEventListener("click", () => {
      const next = rows.find((r) => r.classList.contains("is-hidden"));
      if (!next) return;
      next.classList.remove("is-hidden");
      next.classList.add("slide");
      $("select, input", next)?.focus();
      refresh();
    });
    rows.forEach((row) =>
      $("[data-repeat-remove]", row)?.addEventListener("click", () => {
        $$("input", row).forEach((el) => (el.value = ""));
        $$("select", row).forEach((el) => (el.selectedIndex = 0));
        row.classList.add("is-hidden");
        $$("select", row).forEach((el) => el.dispatchEvent(new Event("change", { bubbles: true })));
        refresh();
      })
    );
    refresh();
  });

  // Victim "on vehicle" lists only show vehicles that are in the form; pedestrians have none.
  const reportForm = $("[data-report-form]");
  if (reportForm) {
    const syncVictims = () => {
      const visibleVehicles = new Set(
        $$("[data-vehicle-row]", reportForm)
          .filter((r) => !r.classList.contains("is-hidden") && $("select", r).value)
          .map((r) => r.dataset.vehicleRow)
      );
      $$("[data-victim-row]", reportForm).forEach((row) => {
        const role = $("select[name^=role_]", row);
        const veh = $("select[name^=victim_vehicle_]", row);
        const pedestrian = role.value === "PEDESTRIAN";
        veh.disabled = pedestrian;
        if (pedestrian) veh.value = "";
        $$("option", veh).forEach((o) => { if (o.value !== "") o.hidden = !visibleVehicles.has(o.value); });
        if (veh.value && !visibleVehicles.has(veh.value)) veh.value = "";
      });
      let vehicles = 0, victims = 0;
      $$("[data-vehicle-row]", reportForm).forEach((r) => { if ($("select", r).value) vehicles++; });
      $$("[data-victim-row]", reportForm).forEach((r) => { if ($("select[name^=severity_]", r).value) victims++; });
      $$("[data-count-vehicles]").forEach((el) => (el.textContent = vehicles));
      $$("[data-count-victims]").forEach((el) => (el.textContent = victims));
    };
    reportForm.addEventListener("change", syncVictims);
    reportForm.addEventListener("rows-changed", syncVictims);
    syncVictims();

    // "Now" for the accident time when the field is empty.
    const when = $("input[name=occurred_at]", reportForm);
    const pad = (n) => String(n).padStart(2, "0");
    const nowLocal = () => { const d = new Date(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`; };
    if (when) {
      when.max = nowLocal();
      $("[data-now]")?.addEventListener("click", () => { when.value = nowLocal(); when.dispatchEvent(new Event("change")); });
    }

    // Fill GPS from the device.
    const gpsBtn = $("[data-gps]");
    const gpsStatus = $("[data-gps-status]");
    const setStatus = (text, kind) => {
      if (!gpsStatus) return;
      gpsStatus.textContent = text;
      gpsStatus.classList.toggle("ok", kind === "ok");
      gpsStatus.classList.toggle("bad", kind === "bad");
    };
    const placeNote = $("input[name=location_note]");
    if (gpsBtn && "geolocation" in navigator) {
      gpsBtn.addEventListener("click", () => {
        gpsBtn.classList.add("is-loading");
        setStatus("Finding your location...");
        navigator.geolocation.getCurrentPosition(
          (pos) => {
            $("input[name=latitude]").value = pos.coords.latitude.toFixed(5);
            $("input[name=longitude]").value = pos.coords.longitude.toFixed(5);
            gpsBtn.classList.remove("is-loading");
            setStatus("✓ Location captured (accurate to about " + Math.round(pos.coords.accuracy) + " m)", "ok");
          },
          () => {
            gpsBtn.classList.remove("is-loading");
            $("input[name=latitude]").value = "";
            $("input[name=longitude]").value = "";
            setStatus("Location not available. Please describe the place below.", "bad");
            if (placeNote) placeNote.focus();
          },
          { enableHighAccuracy: true, timeout: 10000 }
        );
      });
    } else if (gpsBtn) {
      gpsBtn.classList.add("is-hidden");
      setStatus("GPS is not available on this device. Please describe the place below.");
    }

    // Quick report: "Right now" (default) or "Earlier" with a date and time.
    const whenBox = $("[data-when]", reportForm);
    if (whenBox) {
      const timeBox = $("[data-when-time]", whenBox);
      const timeInput = $("input", timeBox);
      const radios = whenBox.querySelectorAll("input[name=when_mode]");
      const syncWhen = () => {
        const picked = whenBox.querySelector("input[name=when_mode]:checked");
        const earlier = picked && picked.value === "earlier";
        timeBox.classList.toggle("is-hidden", !earlier);
        timeInput.disabled = !earlier;
        timeInput.required = earlier;
        if (earlier) {
          timeInput.max = nowLocal();
          if (!timeInput.value) timeInput.value = nowLocal();
          timeBox.classList.add("slide");
        }
      };
      radios.forEach((r) => r.addEventListener("change", syncWhen));
      syncWhen();
    }
  }

  /* ---------- Table search and status filter ---------- */
  $$("[data-table-filter]").forEach((root) => {
    const table = document.getElementById(root.dataset.tableFilter);
    const rows = $$("tbody tr[data-row]", table);
    const search = $("input[type=search]", root);
    const chips = $$(".chip", root);
    const noMatch = $("tr.no-match", table);
    let status = "ALL";
    const apply = () => {
      const q = (search?.value || "").trim().toLowerCase();
      let shown = 0;
      rows.forEach((r) => {
        const ok = (status === "ALL" || r.dataset.status === status) && (!q || r.textContent.toLowerCase().includes(q));
        r.classList.toggle("is-hidden", !ok);
        if (ok) shown++;
      });
      noMatch?.classList.toggle("is-hidden", shown > 0);
    };
    search?.addEventListener("input", apply);
    chips.forEach((c) =>
      c.addEventListener("click", () => {
        chips.forEach((x) => { x.classList.toggle("active", x === c); x.setAttribute("aria-pressed", String(x === c)); });
        status = c.dataset.status;
        apply();
      })
    );
    apply();
  });

  /* ---------- Count-up numbers ---------- */
  function countUp(el) {
    const target = Number(el.dataset.count);
    if (!Number.isFinite(target) || reduceMotion) return;
    const decimals = (el.dataset.count.split(".")[1] || "").length;
    const start = performance.now(), dur = 900;
    const fmt = (n) => n.toLocaleString(undefined, { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
    const step = (t) => {
      const p = Math.min(1, (t - start) / dur), eased = 1 - Math.pow(1 - p, 3);
      el.textContent = fmt(target * eased) + (el.dataset.suffix || "");
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }

  /* ---------- Scroll-triggered reveal ---------- */
  const revealEls = $$(".reveal");
  if ("IntersectionObserver" in window && !reduceMotion) {
    const io = new IntersectionObserver((entries) => {
      entries.forEach((en) => {
        if (!en.isIntersecting) return;
        en.target.classList.add("is-visible");
        $$("[data-count]", en.target).forEach(countUp);
        io.unobserve(en.target);
      });
    }, { threshold: 0.12, rootMargin: "0px 0px -40px 0px" });
    revealEls.forEach((el) => io.observe(el));
  } else {
    revealEls.forEach((el) => el.classList.add("is-visible"));
  }

  /* ---------- Bar tooltips ---------- */
  const tip = document.createElement("div");
  tip.className = "tip";
  tip.setAttribute("role", "tooltip");
  document.body.appendChild(tip);
  $$("[data-tip]").forEach((el) => {
    el.addEventListener("mouseenter", () => { tip.textContent = el.dataset.tip; tip.classList.add("show"); });
    el.addEventListener("mousemove", (e) => {
      const x = Math.min(e.clientX + 14, window.innerWidth - tip.offsetWidth - 10);
      tip.style.left = x + "px";
      tip.style.top = e.clientY + 16 + "px";
    });
    el.addEventListener("mouseleave", () => tip.classList.remove("show"));
  });
})();
