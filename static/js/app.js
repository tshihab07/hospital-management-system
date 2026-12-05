/*
 * IHMS — global JavaScript.
 *
 * Responsibilities:
 *  - dark-mode toggle (persisted in a cookie)
 *  - HTMX CSRF, top progress bar & global loading ergonomics
 *  - Keyboard shortcuts (Cmd/Ctrl+K global search)
 *  - Auto-submit discrete filter controls (selects / dates in GET filter forms)
 *  - Alpine.js store/component registration
 *  - small helpers (toasts, chart defaults)
 *
 * No business logic lives here; this is presentation only.
 */
(function () {
  "use strict";

  const THEME_COOKIE = "ihms_theme";

  function getCookie(name) {
    const match = document.cookie.match(new RegExp("(^| )" + name + "=([^;]+)"));
    return match ? match[2] : null;
  }

  function setCookie(name, value, days) {
    const expires = new Date(Date.now() + (days || 365) * 864e5).toUTCString();
    document.cookie = name + "=" + value + "; expires=" + expires + "; path=/; SameSite=Lax";
  }

  window.IHMS = {
    csrfToken: () => (document.querySelector("[name=csrfmiddlewaretoken]") || {}).value || "",
    theme: {
      get: () => document.documentElement.getAttribute("data-theme") || "light",
      set: (mode) => {
        document.documentElement.setAttribute("data-theme", mode);
        setCookie(THEME_COOKIE, mode);
      },
      toggle() {
        this.set(this.get() === "dark" ? "light" : "dark");
      },
    },
    toast(message, variant) {
      window.dispatchEvent(
        new CustomEvent("ihms:toast", { detail: { message, variant: variant || "info" } })
      );
    },
  };

  // Apply persisted theme as early as possible.
  const saved = getCookie(THEME_COOKIE);
  if (saved) {
    document.documentElement.setAttribute("data-theme", saved);
  }

  document.addEventListener("DOMContentLoaded", function () {
    const progressBar = document.getElementById("ihms-progress-bar");

    // Global Cmd/Ctrl+K shortcut to focus search.
    document.addEventListener("keydown", function (event) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        const search = document.getElementById("global-search");
        if (search) {
          event.preventDefault();
          search.focus();
          search.select();
        }
      }
    });

    // Auto-submit discrete filter controls (selects & date inputs) in GET filter forms.
    document.querySelectorAll('main form[method="get"]:not([data-no-auto-submit])').forEach(function (form) {
      form.querySelectorAll('select, input[type="date"]').forEach(function (control) {
        control.addEventListener("change", function () {
          if (form.requestSubmit) {
            form.requestSubmit();
          } else {
            form.submit();
          }
        });
      });
    });

    // HTMX: send CSRF header, show progress bar, and surface server errors.
    if (window.htmx) {
      document.body.addEventListener("htmx:configRequest", function (event) {
        const token = window.IHMS.csrfToken();
        if (token) event.detail.headers["X-CSRFToken"] = token;
      });
      document.body.addEventListener("htmx:beforeRequest", function () {
        if (progressBar) {
          progressBar.classList.remove("is-done");
          progressBar.classList.add("is-active");
        }
      });
      document.body.addEventListener("htmx:afterRequest", function () {
        if (progressBar) {
          progressBar.classList.remove("is-active");
          progressBar.classList.add("is-done");
          setTimeout(function () {
            progressBar.classList.remove("is-done");
          }, 250);
        }
      });
      document.body.addEventListener("htmx:responseError", function (event) {
        const status = event.detail.xhr.status;
        if (status === 403) {
          window.IHMS.toast("Session expired or permission denied. Please reload.", "danger");
        }
      });
    }
  });

  document.addEventListener("alpine:init", function () {
    Alpine.store("theme", {
      mode: window.IHMS.theme.get(),
      set(mode) {
        this.mode = mode;
        window.IHMS.theme.set(mode);
      },
      toggle() {
        this.set(this.mode === "dark" ? "light" : "dark");
      },
    });

    Alpine.data("toasts", () => ({
      items: [],
      init() {
        window.addEventListener("ihms:toast", (event) => this.push(event.detail));
      },
      push(detail) {
        const id = Date.now() + Math.random();
        this.items.push({ id, message: detail.message, variant: detail.variant });
        setTimeout(() => this.remove(id), 4500);
      },
      remove(id) {
        this.items = this.items.filter((t) => t.id !== id);
      },
    }));
  });

  window.ihmsChartDefaults = {
    fontFamily: "Inter, 'Noto Sans Bengali', sans-serif",
    palette: ["#0D9488", "#10B981", "#0284C7", "#D97706", "#DC2626"],
  };
})();
