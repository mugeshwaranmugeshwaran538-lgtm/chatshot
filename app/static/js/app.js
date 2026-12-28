/**
 * ChatShot - Main Futuristic 3D Frontend Controller
 */
(() => {
  const MAX_LIMIT_INR = 20000;
  const LIMIT_EXCEEDED_MSG = "Maximum transaction limit is ₹20,000.";

  const state = {
    user: null,
    providerStatus: {},
    webauthnCount: 0,
    pendingIntent: null,
    activePanel: "send",
  };

  const $ = (id) => document.getElementById(id);

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showBanner(el, message, type = "error") {
    el.className =
      type === "success"
        ? "success-banner"
        : type === "warning"
        ? "warning-banner"
        : "error-banner";
    el.textContent = message;
    el.classList.remove("hidden");
  }

  function hideEl(el) {
    el.classList.add("hidden");
  }

  function statusBadgeClass(status) {
    if (status === "SUCCESS") return "badge-success";
    if (status === "FAILED" || status === "BLOCKED") return "badge-danger";
    if (status === "PROCESSING" || status === "PENDING_PROVIDER") return "badge-pending";
    return "badge-warning";
  }

  function setRobotMood(mood, msg = null) {
    if (window.Robot3D) window.Robot3D.setMood(mood, msg);
  }

  function toast(title, message, level = "info") {
    if (window.Effects3D) window.Effects3D.showToast(title, message, level);
  }

  function switchPanel(panelName, skipMood = false) {
    state.activePanel = panelName;
    document.querySelectorAll(".panel").forEach((p) => {
      p.classList.add("hidden");
      p.classList.remove("panel-enter");
    });
    const target = $(`panel-${panelName}`);
    if (target) {
      target.classList.remove("hidden");
      target.classList.add("reveal-visible");
      if (!window.Effects3D || !window.Effects3D.isReducedMotion()) {
        void target.offsetWidth;
        target.classList.add("panel-enter");
      }
    }

    document.querySelectorAll(".dash-btn[data-panel]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.panel === panelName);
    });

    if (panelName !== "scan-qr") {
      window.QrScannerModule.stopCamera();
      $("stop-scan-btn").classList.add("hidden");
      $("start-scan-btn").classList.remove("hidden");
    }

    if (skipMood) return;
    if (panelName === "scan-qr") setRobotMood("scanning", "Scanning • Validating UPI QR");
    else if (panelName === "voice") setRobotMood("listening", "Listening • Speak in 6 languages");
    else if (panelName === "my-qr") {
      setRobotMood("success", "Personal UPI QR ready");
      loadMyQr();
    } else if (panelName === "history") {
      setRobotMood("idle", "Reviewing transaction history");
      loadHistory();
    } else if (panelName === "chat") {
      setRobotMood("thinking", "AI Chat ready in 6 languages");
      loadAiHistory();
    } else {
      setRobotMood("idle");
    }
  }

  async function bootstrap() {
    if (window.Effects3D) window.Effects3D.initAll();
    if (window.Robot3D) window.Robot3D.init("robot-canvas-wrap", "robot-speech-badge");

    try {
      const data = await window.ApiClient.get("/api/auth/me");
      window.ApiClient.setCsrfToken(data.csrf_token);
      state.providerStatus = data.provider_status || {};
      updateProviderPill();

      if (data.authenticated && data.user) {
        state.user = data.user;
        state.webauthnCount = data.webauthn_credentials_count || 0;
        enterApp();
      } else {
        showAuth();
      }
    } catch (err) {
      showAuth();
    }
  }

  function updateProviderPill() {
    const pill = $("provider-mode-pill");
    if (state.providerStatus.razorpayx_payouts_configured) {
      pill.textContent = "Razorpay + RazorpayX Sandbox Active • Max ₹20,000/tx";
    } else if (state.providerStatus.razorpay_configured) {
      pill.textContent = "Razorpay Sandbox Checkout + UPI Intent • Max ₹20,000/tx";
    } else {
      pill.textContent = "Signed UPI Intent Mode (Configure .env for Razorpay) • Max ₹20,000/tx";
    }
  }

  function showAuth() {
    $("auth-view").classList.remove("hidden");
    $("main-view").classList.add("hidden");
    $("topbar-user-actions").classList.add("hidden");
    $("hero-guest-intro").classList.remove("hidden");
    $("wallet-balance-card").classList.add("hidden");
    $("hero-quick-grid").classList.add("hidden");
    $("virtual-upi-card").classList.add("hidden");
    $("hero-recent-card").classList.add("hidden");
    $("hero-ai-card").classList.add("hidden");
    $("hero-open-settings-btn").classList.add("hidden");
    $("hero-qr-btn").classList.add("hidden");
  }

  function applyUserLanguage(langCode) {
    const lang = window.I18n.LOCALES[langCode] ? langCode : "en";
    $("lang-select").value = lang;
    $("voice-lang-select").value = window.I18n.getSpeechLocale(lang);
    window.I18n.applyTranslations(lang);
  }

  async function enterApp() {
    $("auth-view").classList.add("hidden");
    $("main-view").classList.remove("hidden");
    $("topbar-user-actions").classList.remove("hidden");
    $("hero-guest-intro").classList.add("hidden");
    $("wallet-balance-card").classList.remove("hidden");
    $("hero-quick-grid").classList.remove("hidden");
    $("virtual-upi-card").classList.remove("hidden");
    $("hero-recent-card").classList.remove("hidden");
    $("hero-ai-card").classList.remove("hidden");
    $("hero-open-settings-btn").classList.remove("hidden");
    $("hero-qr-btn").classList.remove("hidden");

    $("welcome-user-label").textContent = `${state.user.full_name} • Wallet Balance`;
    $("user-vpa-display").textContent = state.user.upi_vpa
      ? `UPI ID: ${state.user.upi_vpa}`
      : "UPI ID: Not set";
    $("virtual-card-owner").textContent = `${state.user.full_name} • Max ₹20,000 / tx`;
    applyUserLanguage(state.user.preferred_language || "en");

    if (window.Effects3D) window.Effects3D.initTiltCards();
    if (window.Robot3D) window.Robot3D.triggerWave(`Welcome back, ${state.user.full_name}`);

    await Promise.all([refreshSummary(), refreshNotifications(), refreshHeroRecent()]);
    switchPanel(state.activePanel || "send", true);
  }

  async function refreshHeroRecent() {
    const container = $("hero-recent-tx-list");
    if (!container) return;
    try {
      const data = await window.ApiClient.get("/api/payments/history");
      const items = (data.transactions || []).slice(0, 3);
      if (!items.length) {
        container.innerHTML = `<div class="tx-meta">No transactions yet.</div>`;
        return;
      }
      container.innerHTML = items
        .map(
          (tx) => `
          <div class="hero-recent-row">
            <div>
              <strong>${escapeHtml(tx.counterparty_name || tx.counterparty_vpa || tx.tx_id)}</strong>
              <div class="tx-meta">${escapeHtml(tx.status)}</div>
            </div>
            <span style="font-weight:700; color:${
              tx.direction === "RECEIVED" && tx.status === "SUCCESS"
                ? "#6ee7b7"
                : tx.status === "BLOCKED" || tx.status === "FAILED"
                ? "#fca5a5"
                : "#93c5fd"
            };">${tx.direction === "RECEIVED" ? "+" : "-"}₹${escapeHtml(tx.amount_inr)}</span>
          </div>
        `
        )
        .join("");
    } catch (_) {}
  }

  async function refreshSummary() {
    const data = await window.ApiClient.get("/api/payments/summary");
    $("hero-net-balance").textContent = `₹${data.tracked_net_balance_inr}`;
    $("stat-received").textContent = `₹${data.total_received_inr}`;
    $("stat-sent").textContent = `₹${data.total_sent_inr}`;
    $("stat-pending").textContent = String(data.pending_count);
    state.providerStatus = data.provider_status || state.providerStatus;
    updateProviderPill();
    refreshHeroRecent();
  }

  async function refreshNotifications() {
    const data = await window.ApiClient.get("/api/notifications");
    const badge = $("notif-badge");
    if (data.unread_count > 0) {
      badge.textContent = String(data.unread_count);
      badge.classList.remove("hidden");
    } else {
      badge.classList.add("hidden");
    }

    const list = $("notifications-list");
    if (!data.notifications.length) {
      list.innerHTML = `<div class="tx-meta">No payment notifications yet.</div>`;
      return;
    }

    list.innerHTML = data.notifications
      .map(
        (n) => `
        <div class="tx-item" style="opacity: ${n.is_read ? 0.72 : 1};">
          <div>
            <strong>${escapeHtml(n.title)}</strong>
            <div class="tx-meta">${escapeHtml(n.message)}</div>
            <div class="tx-meta">${escapeHtml(new Date(n.created_at).toLocaleString())}</div>
          </div>
          <span class="badge ${
            n.level === "success"
              ? "badge-success"
              : n.level === "error"
              ? "badge-danger"
              : n.level === "warning"
              ? "badge-warning"
              : "badge-pending"
          }">${escapeHtml(n.level.toUpperCase())}</span>
        </div>
      `
      )
      .join("");
  }

  // ---- HERO QUICK ACTIONS & AVATAR MODE ----
  function setAvatarMode(mode) {
    const isAnime = mode === "anime";
    $("mode-3d-btn").classList.toggle("active", !isAnime);
    $("mode-anime-btn").classList.toggle("active", isAnime);
    $("robot-canvas-wrap").classList.toggle("hidden", isAnime);
    $("anime-avatar-wrap").classList.toggle("hidden", !isAnime);
    if (!isAnime && window.Robot3D) {
      window.dispatchEvent(new Event("resize"));
      window.Robot3D.triggerWave("3D Live Robot active");
    } else if ($("robot-speech-badge")) {
      $("robot-speech-badge").textContent = "Cyber Avatar Online • Ready";
    }
  }

  $("mode-3d-btn").addEventListener("click", () => setAvatarMode("3d"));
  $("mode-anime-btn").addEventListener("click", () => setAvatarMode("anime"));
  $("anime-avatar-wrap").addEventListener("click", () => {
    if ($("robot-speech-badge")) {
      $("robot-speech-badge").textContent = "Hello • Ask me in 6 languages";
    }
  });

  $("hero-wave-btn").addEventListener("click", () => {
    if (window.Robot3D) {
      window.Robot3D.triggerWave("Hello • Ready to assist in 6 languages");
    }
  });
  $("hero-voice-btn").addEventListener("click", () => switchPanel("voice"));
  $("hero-qr-btn").addEventListener("click", () => switchPanel("scan-qr"));
  $("hq-send-btn").addEventListener("click", () => switchPanel("send"));
  $("hq-receive-btn").addEventListener("click", () => switchPanel("receive"));
  $("hq-scan-btn").addEventListener("click", () => switchPanel("scan-qr"));
  $("hq-history-btn").addEventListener("click", () => switchPanel("history"));
  $("hq-view-all-tx").addEventListener("click", () => switchPanel("history"));
  $("hero-open-settings-btn").addEventListener("click", openSecurityModal);

  $("hero-ai-quick-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const q = $("hero-ai-input").value.trim();
    if (!q) return;
    $("hero-ai-input").value = "";
    switchPanel("chat");
    $("chat-input").value = q;
    $("chat-form").dispatchEvent(new Event("submit", { cancelable: true }));
  });

  // ---- AUTH HANDLERS ----
  $("tab-login").addEventListener("click", () => {
    $("tab-login").classList.add("active");
    $("tab-register").classList.remove("active");
    $("login-form").classList.remove("hidden");
    $("register-form").classList.add("hidden");
    hideEl($("auth-error"));
  });

  $("tab-register").addEventListener("click", () => {
    $("tab-register").classList.add("active");
    $("tab-login").classList.remove("active");
    $("register-form").classList.remove("hidden");
    $("login-form").classList.add("hidden");
    hideEl($("auth-error"));
  });

  $("login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    hideEl($("auth-error"));
    try {
      const data = await window.ApiClient.post("/api/auth/login", {
        username: $("login-username").value.trim(),
        password: $("login-password").value,
      });
      window.ApiClient.setCsrfToken(data.csrf_token);
      state.user = data.user;
      toast("Signed In", "Encrypted session authenticated.", "success");
      await bootstrap();
    } catch (err) {
      setRobotMood("error", "Authentication failed");
      showBanner($("auth-error"), err.message, "error");
    }
  });

  $("register-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    hideEl($("auth-error"));
    try {
      const data = await window.ApiClient.post("/api/auth/register", {
        full_name: $("reg-fullname").value.trim(),
        username: $("reg-username").value.trim(),
        upi_vpa: $("reg-vpa").value.trim(),
        password: $("reg-password").value,
        app_pin: $("reg-pin").value.trim(),
        preferred_language: $("reg-lang").value,
      });
      window.ApiClient.setCsrfToken(data.csrf_token);
      state.user = data.user;
      toast("Account Created", "Welcome to ChatShot!", "success");
      await bootstrap();
    } catch (err) {
      setRobotMood("error", "Registration validation error");
      showBanner($("auth-error"), err.message, "error");
    }
  });

  $("biometric-login-btn").addEventListener("click", async () => {
    hideEl($("auth-error"));
    const username = $("login-username").value.trim();
    if (!username) {
      showBanner($("auth-error"), "Enter your username first to use Biometric / Passkey sign-in.", "warning");
      return;
    }
    try {
      const res = await window.BiometricAuth.authenticate(username);
      window.ApiClient.setCsrfToken(res.csrf_token);
      state.user = res.user;
      toast("Biometric Verified", "Signed in with Passkey / Windows Hello.", "success");
      await bootstrap();
    } catch (err) {
      setRobotMood("error", "Biometric sign-in failed");
      showBanner($("auth-error"), err.message, "error");
    }
  });

  $("logout-btn").addEventListener("click", async () => {
    await window.ApiClient.post("/api/auth/logout", {}).catch(() => {});
    state.user = null;
    state.pendingIntent = null;
    $("register-form").reset();
    $("login-form").reset();
    $("tab-login").click();
    setRobotMood("wave", "Signed out safely");
    showAuth();
  });

  // ---- DASHBOARD NAVIGATION ----
  document.querySelectorAll(".dash-btn[data-panel]").forEach((btn) => {
    btn.addEventListener("click", () => switchPanel(btn.dataset.panel));
  });

  $("dash-settings-btn").addEventListener("click", openSecurityModal);

  $("lang-select").addEventListener("change", async () => {
    if (!state.user) return;
    const nextLang = $("lang-select").value;
    const res = await window.ApiClient.post("/api/auth/profile", {
      preferred_language: nextLang,
    });
    state.user = res.user;
    applyUserLanguage(state.user.preferred_language);
    toast("Language Updated", `Switched UI & AI Voice to ${nextLang.toUpperCase()}.`, "info");
  });

  // ---- 1. SEND MONEY (TWO-STEP EXPLICIT CONFIRMATION) ----
  $("send-prepare-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    hideEl($("send-feedback"));
    hideEl($("send-result-box"));
    const rawAmount = parseFloat($("send-amount").value);
    if (!Number.isFinite(rawAmount) || rawAmount <= 0) {
      showBanner($("send-feedback"), "Please enter a valid positive amount.", "error");
      return;
    }
    if (rawAmount > MAX_LIMIT_INR) {
      setRobotMood("error", LIMIT_EXCEEDED_MSG);
      toast("Payment Blocked", LIMIT_EXCEEDED_MSG, "error");
      showBanner($("send-feedback"), LIMIT_EXCEEDED_MSG, "error");
      window.ApiClient.post("/api/payments/send/prepare", {
        recipient_name: $("send-name").value.trim(),
        recipient_vpa: $("send-vpa").value.trim(),
        amount: $("send-amount").value,
        note: $("send-note").value.trim(),
        source: $("send-source").value || "MANUAL",
      })
        .catch(() => {})
        .finally(() => refreshNotifications());
      return;
    }

    try {
      const prepared = await window.ApiClient.post("/api/payments/send/prepare", {
        recipient_name: $("send-name").value.trim(),
        recipient_vpa: $("send-vpa").value.trim(),
        amount: $("send-amount").value,
        note: $("send-note").value.trim(),
        source: $("send-source").value || "MANUAL",
      });
      state.pendingIntent = prepared;

      $("confirm-name").textContent = prepared.recipient_name;
      $("confirm-vpa").textContent = prepared.recipient_vpa;
      $("confirm-amount").textContent = `₹${prepared.amount_inr}`;
      $("confirm-source").textContent = prepared.source;
      $("confirm-note").textContent = prepared.note || "—";
      $("confirm-checkbox").checked = false;
      $("confirm-auth-secret").value = "";

      if (prepared.has_app_pin) {
        $("confirm-auth-label").textContent =
          "App Lock PIN (4–6 digits — NOT your bank UPI PIN)";
        $("confirm-auth-secret").placeholder = "Enter 4–6 digit App PIN";
      } else {
        $("confirm-auth-label").textContent =
          "Account Password (required to confirm payment)";
        $("confirm-auth-secret").placeholder = "Enter your account password";
      }

      if (prepared.has_webauthn && window.BiometricAuth.isSupported()) {
        $("confirm-biometric-btn").classList.remove("hidden");
      } else {
        $("confirm-biometric-btn").classList.add("hidden");
      }

      $("send-confirm-box").classList.remove("hidden");
      setRobotMood("thinking", `Review ₹${prepared.amount_inr} to ${prepared.recipient_name}`);
    } catch (err) {
      setRobotMood("error", err.message);
      toast("Payment Blocked", err.message, "error");
      showBanner($("send-feedback"), err.message, "error");
      refreshNotifications();
    }
  });

  function runBiometricDemoCheck(intent) {
    return new Promise((resolve, reject) => {
      const modal = $("biometric-demo-modal");
      const faceStage = $("bio-face-stage");
      const fpStage = $("bio-fp-stage");
      const faceWrap = $("face-scan-wrap");
      const faceStatus = $("bio-face-status");
      const fpWrap = $("fp-pad-wrap");
      const fpPad = $("fp-hold-pad");
      const fpRing = $("fp-ring-fill");
      const fpStatus = $("bio-fp-status");
      const cancelBtn = $("bio-demo-cancel-btn");
      const summaryEl = $("bio-demo-summary");

      const CIRCUMFERENCE = 326.7;
      let cancelled = false;
      let holding = false;
      let holdStart = 0;
      let holdRaf = null;
      let faceTimer = null;
      let nextStepTimer = null;
      const HOLD_DURATION_MS =
        window.Effects3D && window.Effects3D.isReducedMotion() ? 550 : 1200;
      const FACE_DURATION_MS =
        window.Effects3D && window.Effects3D.isReducedMotion() ? 650 : 1750;

      summaryEl.textContent = `₹${intent.amount_inr} to ${intent.recipient_name} (${intent.recipient_vpa})`;

      // Reset states
      faceWrap.classList.remove("matched");
      faceStatus.classList.remove("matched");
      faceStatus.textContent = "Look at AURA • Scanning face...";
      faceStage.classList.remove("hidden");
      fpStage.classList.add("hidden");
      fpWrap.classList.remove("fp-matched");
      fpPad.classList.remove("holding");
      fpRing.style.strokeDashoffset = String(CIRCUMFERENCE);
      fpStatus.classList.remove("matched");
      fpStatus.textContent = "Press & hold fingerprint pad (0%)";

      modal.classList.remove("hidden");
      setRobotMood("face_scan", "Scanning Face • Look at AURA");

      const cleanup = () => {
        if (faceTimer) clearTimeout(faceTimer);
        if (nextStepTimer) clearTimeout(nextStepTimer);
        if (holdRaf) cancelAnimationFrame(holdRaf);
        fpPad.removeEventListener("pointerdown", onHoldStart);
        window.removeEventListener("pointerup", onHoldEnd);
        window.removeEventListener("pointercancel", onHoldEnd);
        fpPad.removeEventListener("keydown", onKeyHold);
        window.removeEventListener("keyup", onKeyRelease);
        cancelBtn.removeEventListener("click", onCancel);
        modal.classList.add("hidden");
      };

      const onCancel = () => {
        cancelled = true;
        cleanup();
        setRobotMood("idle", "Biometric check cancelled");
        reject(new Error("Biometric check cancelled. Payment was not sent."));
      };

      const completeHold = () => {
        holding = false;
        fpPad.classList.remove("holding");
        fpWrap.classList.add("fp-matched");
        fpRing.style.strokeDashoffset = "0";
        fpStatus.classList.add("matched");
        fpStatus.textContent = "Fingerprint matched • Sending payment...";
        if (typeof navigator.vibrate === "function") {
          navigator.vibrate([45, 30, 85]);
        }
        setRobotMood("success", "Biometric Matched • Sending");
        setTimeout(() => {
          if (cancelled) return;
          cleanup();
          resolve(true);
        }, 420);
      };

      const tickHold = (now) => {
        if (!holding || cancelled) return;
        const elapsed = now - holdStart;
        const pct = Math.min(1, elapsed / HOLD_DURATION_MS);
        fpRing.style.strokeDashoffset = String((CIRCUMFERENCE * (1 - pct)).toFixed(2));
        fpStatus.textContent = `Verifying fingerprint (${Math.round(pct * 100)}%)`;
        if (pct >= 1) {
          completeHold();
        } else {
          holdRaf = requestAnimationFrame(tickHold);
        }
      };

      const onHoldStart = (e) => {
        if (cancelled || fpWrap.classList.contains("fp-matched")) return;
        if (e && e.cancelable) e.preventDefault();
        holding = true;
        holdStart = performance.now();
        fpPad.classList.add("holding");
        holdRaf = requestAnimationFrame(tickHold);
      };

      const onHoldEnd = () => {
        if (!holding || fpWrap.classList.contains("fp-matched")) return;
        holding = false;
        if (holdRaf) cancelAnimationFrame(holdRaf);
        fpPad.classList.remove("holding");
        fpRing.style.strokeDashoffset = String(CIRCUMFERENCE);
        fpStatus.textContent = "Hold finger on pad until 100%";
      };

      const onKeyHold = (e) => {
        if ((e.key === " " || e.key === "Enter") && !holding) {
          e.preventDefault();
          onHoldStart();
        }
      };

      const onKeyRelease = (e) => {
        if (e.key === " " || e.key === "Enter") {
          onHoldEnd();
        }
      };

      cancelBtn.addEventListener("click", onCancel);
      fpPad.addEventListener("pointerdown", onHoldStart);
      window.addEventListener("pointerup", onHoldEnd);
      window.addEventListener("pointercancel", onHoldEnd);
      fpPad.addEventListener("keydown", onKeyHold);
      window.addEventListener("keyup", onKeyRelease);

      // Step 1: Face scan runs -> "Face matched" -> reveals Step 2 Fingerprint pad
      faceTimer = setTimeout(() => {
        if (cancelled) return;
        faceWrap.classList.add("matched");
        faceStatus.classList.add("matched");
        faceStatus.textContent = "Face matched";
        setRobotMood("success", "Face matched • Hold fingerprint pad");

        nextStepTimer = setTimeout(() => {
          if (cancelled) return;
          faceStage.classList.add("hidden");
          fpStage.classList.remove("hidden");
        }, 700);
      }, FACE_DURATION_MS);
    });
  }

  async function submitConfirmation(authMethod) {
    if (!state.pendingIntent) return;
    if (!$("confirm-checkbox").checked) {
      showBanner(
        $("send-feedback"),
        "Please check the confirmation box after reviewing recipient and amount.",
        "warning"
      );
      return;
    }

    if (authMethod === "PIN" || authMethod === "PASSWORD") {
      if (!$("confirm-auth-secret").value.trim()) {
        showBanner(
          $("send-feedback"),
          authMethod === "PIN"
            ? "Please enter your App Lock PIN before proceeding."
            : "Please enter your account password before proceeding.",
          "warning"
        );
        return;
      }
    }

    const submitBtn = $("confirm-submit-btn");
    const bioBtn = $("confirm-biometric-btn");
    submitBtn.disabled = true;
    bioBtn.disabled = true;

    try {
      // Required demo biometric animation check (Face scan -> Fingerprint hold + vibration) before sending
      await runBiometricDemoCheck(state.pendingIntent);

      if (authMethod === "WEBAUTHN") {
        await window.BiometricAuth.authenticate();
      }

      const payload = {
        intent_id: state.pendingIntent.intent_id,
        confirm_token: state.pendingIntent.confirm_token,
        idempotency_key: state.pendingIntent.suggested_idempotency_key,
        explicit_confirm: true,
        auth_method: authMethod,
      };
      if (authMethod === "PIN") {
        payload.app_pin = $("confirm-auth-secret").value.trim();
      } else if (authMethod === "PASSWORD") {
        payload.password = $("confirm-auth-secret").value;
      }

      const res = await window.ApiClient.post("/api/payments/send/confirm", payload);
      const tx = res.transaction;
      state.pendingIntent = null;
      $("send-confirm-box").classList.add("hidden");

      const resultBox = $("send-result-box");
      resultBox.classList.remove("hidden");
      resultBox.className =
        tx.status === "SUCCESS"
          ? "success-banner"
          : tx.status === "FAILED"
          ? "error-banner"
          : "confirm-box";

      resultBox.innerHTML = `
        <div><strong>Transaction ID:</strong> ${escapeHtml(tx.tx_id)}</div>
        <div><strong>Status:</strong> <span class="badge ${statusBadgeClass(tx.status)}">${escapeHtml(tx.status)}</span></div>
        <div><strong>Amount:</strong> ₹${escapeHtml(tx.amount_inr)} to ${escapeHtml(tx.counterparty_name)} (${escapeHtml(tx.counterparty_vpa)})</div>
        <div class="tx-meta" style="margin-top:6px;">${escapeHtml(tx.status_reason)}</div>
        <div style="margin-top:10px; display:flex; gap:8px; flex-wrap:wrap;">
          ${
            tx.upi_uri && tx.status === "PENDING_PROVIDER"
              ? `<a class="btn btn-primary btn-sm" href="${escapeHtml(tx.upi_uri)}">Open Authorized UPI App to Enter Bank UPI PIN</a>`
              : ""
          }
          <a class="btn btn-ghost btn-sm" href="/api/payments/receipt/${encodeURIComponent(tx.tx_id)}" target="_blank" rel="noopener">View / Print Receipt</a>
        </div>
      `;

      if (tx.status === "SUCCESS") {
        setRobotMood("success", `₹${tx.amount_inr} sent successfully`);
        toast("Payment Success", `₹${tx.amount_inr} sent to ${tx.counterparty_name}.`, "success");
      } else if (tx.status === "FAILED") {
        setRobotMood("error", "Payment failed at provider");
        toast("Payment Failed", tx.status_reason || "Provider rejected payment.", "error");
      } else {
        setRobotMood("success", "Authorized • Complete in UPI app");
        toast("UPI Intent Ready", `Complete ₹${tx.amount_inr} in your authorized UPI app.`, "info");
      }

      await Promise.all([refreshSummary(), refreshNotifications()]);
    } catch (err) {
      setRobotMood("error", err.message);
      toast("Authorization Failed", err.message, "error");
      showBanner($("send-feedback"), err.message, "error");
    } finally {
      submitBtn.disabled = false;
      bioBtn.disabled = false;
    }
  }

  $("confirm-submit-btn").addEventListener("click", () => {
    const method = state.pendingIntent?.has_app_pin ? "PIN" : "PASSWORD";
    submitConfirmation(method);
  });

  $("confirm-biometric-btn").addEventListener("click", () => {
    submitConfirmation("WEBAUTHN");
  });

  $("confirm-cancel-btn").addEventListener("click", async () => {
    if (state.pendingIntent) {
      await window.ApiClient.post("/api/payments/send/cancel", {
        intent_id: state.pendingIntent.intent_id,
      }).catch(() => {});
    }
    state.pendingIntent = null;
    $("send-confirm-box").classList.add("hidden");
    setRobotMood("idle", "Payment cancelled");
  });

  // ---- 2. RECEIVE MONEY ----
  $("receive-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    hideEl($("receive-feedback"));
    const amt = parseFloat($("recv-amount").value);
    if (!Number.isFinite(amt) || amt <= 0) {
      showBanner($("receive-feedback"), "Enter a valid positive amount.", "error");
      return;
    }
    if (amt > MAX_LIMIT_INR) {
      setRobotMood("error", LIMIT_EXCEEDED_MSG);
      toast("Request Blocked", LIMIT_EXCEEDED_MSG, "error");
      showBanner($("receive-feedback"), LIMIT_EXCEEDED_MSG, "error");
      return;
    }

    try {
      const data = await window.ApiClient.post("/api/payments/receive/create", {
        amount: $("recv-amount").value,
        payer_name: $("recv-payer-name").value.trim(),
        note: $("recv-note").value.trim(),
      });
      const tx = data.transaction;
      const box = $("receive-result-box");
      box.className = "confirm-box";
      box.classList.remove("hidden");

      box.innerHTML = `
        <div><strong>Receive Request ID:</strong> ${escapeHtml(tx.tx_id)}</div>
        <div><strong>Amount:</strong> ₹${escapeHtml(tx.amount_inr)}</div>
        <div><strong>Status:</strong> <span class="badge ${statusBadgeClass(tx.status)}">${escapeHtml(tx.status)}</span></div>
        <div class="tx-meta" style="margin:6px 0;">${escapeHtml(tx.status_reason)}</div>
        ${
          data.qr_data_url
            ? `<div class="qr-preview-box" style="margin-top:10px;">
                 <img src="${data.qr_data_url}" alt="Receive UPI QR" />
                 <div class="tx-meta">${escapeHtml(tx.upi_uri || "")}</div>
               </div>`
            : ""
        }
        ${
          data.razorpay_checkout?.enabled
            ? `<button class="btn btn-primary btn-block" style="margin-top:10px;" id="launch-rzp-btn" type="button">
                 Pay via Razorpay Sandbox Checkout
               </button>`
            : ""
        }
      `;

      if (data.razorpay_checkout?.enabled) {
        $("launch-rzp-btn").addEventListener("click", () => {
          openRazorpayCheckout(tx.tx_id, data.razorpay_checkout);
        });
      }

      setRobotMood("success", `Receive request ₹${tx.amount_inr} ready`);
      toast("Receive Request Created", `Request ${tx.tx_id} for ₹${tx.amount_inr} created.`, "info");
      await Promise.all([refreshSummary(), refreshNotifications()]);
    } catch (err) {
      setRobotMood("error", err.message);
      showBanner($("receive-feedback"), err.message, "error");
    }
  });

  function openRazorpayCheckout(txId, checkoutCfg) {
    if (typeof window.Razorpay === "undefined") {
      showBanner(
        $("receive-feedback"),
        "Razorpay Checkout SDK could not load. Check internet connection.",
        "error"
      );
      return;
    }
    const rzp = new window.Razorpay({
      key: checkoutCfg.key_id,
      amount: checkoutCfg.amount_paise,
      currency: checkoutCfg.currency,
      name: checkoutCfg.name,
      description: checkoutCfg.description,
      order_id: checkoutCfg.order_id,
      handler: async (response) => {
        try {
          const verified = await window.ApiClient.post("/api/payments/receive/verify", {
            tx_id: txId,
            razorpay_order_id: response.razorpay_order_id,
            razorpay_payment_id: response.razorpay_payment_id,
            razorpay_signature: response.razorpay_signature,
          });
          const vtx = verified.transaction;
          showBanner(
            $("receive-feedback"),
            `Payment ${vtx.status}: ₹${vtx.amount_inr} received from ${vtx.counterparty_name} (${vtx.provider_payment_id}).`,
            vtx.status === "SUCCESS" ? "success" : "warning"
          );
          if (vtx.status === "SUCCESS") {
            setRobotMood("success", `Received ₹${vtx.amount_inr}`);
            toast("Payment Received", `₹${vtx.amount_inr} from ${vtx.counterparty_name}.`, "success");
          } else {
            setRobotMood("error", `Payment status: ${vtx.status}`);
            toast("Payment Status", `${vtx.status}: ₹${vtx.amount_inr}`, "warning");
          }
          await Promise.all([refreshSummary(), refreshNotifications()]);
        } catch (err) {
          setRobotMood("error", err.message);
          toast("Verification Failed", err.message, "error");
          showBanner($("receive-feedback"), err.message, "error");
        }
      },
    });
    rzp.open();
  }

  // ---- 3. SCAN QR (NEVER AUTO-EXECUTES) ----
  async function handleDecodedQrPayload(payloadText) {
    hideEl($("qr-scan-feedback"));
    try {
      const parsed = await window.ApiClient.post("/api/qr/parse", {
        payload: payloadText,
      });
      const box = $("qr-parsed-result");
      box.classList.remove("hidden");
      box.innerHTML = `
        <h3 style="margin-bottom:8px;">Scanned UPI Details (Review Before Paying)</h3>
        <div class="detail-row"><span>Recipient Name</span><strong>${escapeHtml(parsed.recipient_name)}</strong></div>
        <div class="detail-row"><span>Recipient UPI ID</span><strong>${escapeHtml(parsed.recipient_vpa)}</strong></div>
        <div class="detail-row"><span>QR Amount</span><strong>${parsed.amount_inr ? "₹" + escapeHtml(parsed.amount_inr) : "Not specified"}</strong></div>
        <div class="detail-row"><span>Note</span><span>${escapeHtml(parsed.note || "—")}</span></div>
        ${
          parsed.limit_exceeded
            ? `<div class="error-banner" style="margin-top:10px;">${escapeHtml(parsed.warning)}</div>`
            : `<button class="btn btn-primary btn-block" style="margin-top:12px;" id="qr-proceed-btn" type="button">
                 Proceed to Review & Confirm Payment
               </button>`
        }
      `;
      if (parsed.limit_exceeded) {
        setRobotMood("error", parsed.warning);
        toast("QR Limit Blocked", parsed.warning, "error");
      } else {
        setRobotMood("success", `Validated QR for ${parsed.recipient_name}`);
        toast("QR Validated", `Ready to review payment to ${parsed.recipient_name}.`, "info");
        $("qr-proceed-btn").addEventListener("click", () => {
          $("send-name").value = parsed.recipient_name || "";
          $("send-vpa").value = parsed.recipient_vpa || "";
          $("send-amount").value = parsed.amount_inr || "";
          $("send-note").value = parsed.note || "";
          $("send-source").value = "QR_SCAN";
          switchPanel("send");
        });
      }
    } catch (err) {
      setRobotMood("error", err.message);
      showBanner($("qr-scan-feedback"), err.message, "error");
    }
  }

  $("start-scan-btn").addEventListener("click", () => {
    hideEl($("qr-scan-feedback"));
    $("start-scan-btn").classList.add("hidden");
    $("stop-scan-btn").classList.remove("hidden");
    setRobotMood("scanning", "Camera QR scanner active");
    window.QrScannerModule.startCamera(
      "qr-reader",
      (decoded) => {
        $("stop-scan-btn").classList.add("hidden");
        $("start-scan-btn").classList.remove("hidden");
        handleDecodedQrPayload(decoded);
      },
      (err) => {
        $("stop-scan-btn").classList.add("hidden");
        $("start-scan-btn").classList.remove("hidden");
        setRobotMood("error", "Camera unavailable or denied");
        showBanner($("qr-scan-feedback"), err.message || "Camera access denied.", "error");
      }
    );
  });

  $("stop-scan-btn").addEventListener("click", async () => {
    await window.QrScannerModule.stopCamera();
    $("stop-scan-btn").classList.add("hidden");
    $("start-scan-btn").classList.remove("hidden");
    setRobotMood("idle");
  });

  $("qr-file-input").addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const decoded = await window.QrScannerModule.scanFile("qr-reader", file);
      await handleDecodedQrPayload(decoded);
    } catch (err) {
      setRobotMood("error", "Could not read QR image");
      showBanner($("qr-scan-feedback"), `Could not read QR image: ${err.message || err}`, "error");
    }
  });

  $("qr-manual-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    await handleDecodedQrPayload($("qr-manual-uri").value.trim());
  });

  // ---- 4. MY QR CODE ----
  async function loadMyQr() {
    hideEl($("my-qr-feedback"));
    const params = new URLSearchParams();
    const amt = $("my-qr-amount").value.trim();
    const note = $("my-qr-note").value.trim();
    if (amt) params.set("amount", amt);
    if (note) params.set("note", note);

    try {
      const data = await window.ApiClient.get(`/api/qr/my?${params.toString()}`);
      const container = $("my-qr-container");
      if (!data.configured) {
        container.innerHTML = `
          <div class="warning-banner">${escapeHtml(data.error)}</div>
          <button class="btn btn-primary" type="button" id="open-profile-for-qr">Set My UPI ID</button>
        `;
        $("open-profile-for-qr").addEventListener("click", openSecurityModal);
        return;
      }

      container.innerHTML = `
        <img src="${data.qr_data_url}" alt="My Personal UPI QR" />
        <div><strong>${escapeHtml(data.display_name)}</strong></div>
        <div class="tx-meta">UPI ID: <strong>${escapeHtml(data.upi_vpa)}</strong></div>
        <div style="display:flex; gap:8px; flex-wrap:wrap; justify-content:center;">
          <button class="btn btn-ghost btn-sm" id="copy-my-vpa-btn" type="button">Copy UPI ID</button>
          <a class="btn btn-primary btn-sm" href="${data.qr_data_url}" download="my-upi-qr.png">Download QR PNG</a>
        </div>
      `;
      $("copy-my-vpa-btn").addEventListener("click", async () => {
        await navigator.clipboard.writeText(data.upi_vpa);
        toast("Copied", "UPI ID copied to clipboard.", "success");
        showBanner($("my-qr-feedback"), "UPI ID copied to clipboard.", "success");
      });
    } catch (err) {
      showBanner($("my-qr-feedback"), err.message, "error");
    }
  }

  $("refresh-my-qr-btn").addEventListener("click", loadMyQr);
  $("update-my-qr-btn").addEventListener("click", loadMyQr);

  // ---- 5. VOICE ASSISTANT & 7. AI CHAT (WITH TYPING ANIMATION) ----
  function applyAiAction(res) {
    if (res.action === "NAVIGATE" && res.target) {
      switchPanel(res.target);
    } else if (res.action === "PREPARE_SEND") {
      if (res.amount_inr) $("send-amount").value = res.amount_inr;
      if (res.recipient_vpa) $("send-vpa").value = res.recipient_vpa;
      if (res.recipient_name) $("send-name").value = res.recipient_name;
      if (res.note) $("send-note").value = res.note;
      $("send-source").value = "VOICE";
    }
  }

  async function runVoiceCommand(transcript) {
    const langHint = ($("voice-lang-select").value || "en-IN").split("-")[0].toLowerCase();
    const box = $("voice-result-box");
    box.classList.remove("hidden");
    box.innerHTML = `<div class="tx-meta">Heard: "${escapeHtml(transcript)}" — processing...</div>`;
    setRobotMood("thinking", "Processing voice command");

    try {
      const res = await window.ApiClient.post("/api/ai/chat", {
        message: transcript,
        language: langHint,
      });
      box.innerHTML = `
        <div><strong>You said:</strong> ${escapeHtml(transcript)}</div>
        <div style="margin-top:8px;"><strong>AI (${escapeHtml(res.language.toUpperCase())}):</strong> ${escapeHtml(res.reply)}</div>
        ${
          res.action === "PREPARE_SEND"
            ? `<button class="btn btn-primary btn-sm" style="margin-top:10px;" id="voice-review-send-btn" type="button">
                 Open Send Money to Review & Confirm
               </button>`
            : ""
        }
      `;
      if ($("voice-tts-toggle").checked) {
        window.VoiceModule.speak(res.reply, res.language);
      }
      setRobotMood("success", "Voice command ready");
      applyAiAction(res);
      if (res.action === "PREPARE_SEND" && $("voice-review-send-btn")) {
        $("voice-review-send-btn").addEventListener("click", () => switchPanel("send"));
      }
    } catch (err) {
      setRobotMood("error", err.message);
      box.innerHTML = `<div class="error-banner">${escapeHtml(err.message)}</div>`;
    }
  }

  $("voice-mic-btn").addEventListener("click", () => {
    const orb = $("voice-mic-btn");
    const status = $("voice-status-text");
    orb.classList.add("listening");
    status.textContent = "Listening... speak clearly in Tamil, English, Hindi, Telugu, Malayalam, or Kannada";
    setRobotMood("listening", "Listening • Speak now");

    window.VoiceModule.startListening({
      lang: $("voice-lang-select").value,
      onResult: (transcript) => {
        status.textContent = `Recognized: "${transcript}"`;
        runVoiceCommand(transcript);
      },
      onError: (err) => {
        setRobotMood("error", "Mic permission or speech error");
        status.textContent = err.message;
      },
      onEnd: () => {
        orb.classList.remove("listening");
      },
    });
  });

  document.querySelectorAll(".voice-sample").forEach((chip) => {
    chip.addEventListener("click", () => runVoiceCommand(chip.textContent.trim()));
  });

  async function loadAiHistory() {
    const data = await window.ApiClient.get("/api/ai/history");
    const log = $("chat-log");
    if (!data.messages.length) {
      log.innerHTML = `
        <div class="chat-bubble assistant">
          Vanakkam! Ask me anything in English, Tamil, Hindi, Telugu, Malayalam, or Kannada (e.g., "எவ்வளவு பணம் வந்திருக்கு?", "Send 500 rupees.", "Show my transaction history.").
        </div>
      `;
      return;
    }
    log.innerHTML = data.messages
      .map(
        (m) => `
        <div class="chat-bubble ${m.role === "user" ? "user" : "assistant"}">
          ${escapeHtml(m.content)}
        </div>
      `
      )
      .join("");
    log.scrollTop = log.scrollHeight;
  }

  function typeTextIntoElement(targetEl, fullText, onDone) {
    if (window.Effects3D && window.Effects3D.isReducedMotion()) {
      targetEl.textContent = fullText;
      if (onDone) onDone();
      return;
    }
    let idx = 0;
    const step = Math.max(1, Math.ceil(fullText.length / 45));
    const timer = setInterval(() => {
      idx = Math.min(fullText.length, idx + step);
      targetEl.textContent = fullText.slice(0, idx);
      const log = $("chat-log");
      log.scrollTop = log.scrollHeight;
      if (idx >= fullText.length) {
        clearInterval(timer);
        if (onDone) onDone();
      }
    }, 18);
  }

  $("chat-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const input = $("chat-input");
    const text = input.value.trim();
    if (!text) return;
    input.value = "";

    const log = $("chat-log");
    log.insertAdjacentHTML(
      "beforeend",
      `<div class="chat-bubble user">${escapeHtml(text)}</div>`
    );

    const typingBubble = document.createElement("div");
    typingBubble.className = "chat-bubble assistant";
    typingBubble.innerHTML = `<div class="typing-dots" aria-label="AI is typing"><span></span><span></span><span></span></div>`;
    log.appendChild(typingBubble);
    log.scrollTop = log.scrollHeight;
    setRobotMood("thinking", "Thinking • Generating reply");

    try {
      const res = await window.ApiClient.post("/api/ai/chat", {
        message: text,
        language: $("lang-select").value || "en",
      });
      $("ai-mode-badge").textContent =
        res.mode === "openai" ? "OpenAI API Active" : "Multilingual AI";

      typingBubble.innerHTML = "";
      const textEl = document.createElement("div");
      typingBubble.appendChild(textEl);

      typeTextIntoElement(textEl, res.reply, () => {
        if (res.action === "PREPARE_SEND") {
          const btn = document.createElement("button");
          btn.className = "btn btn-primary btn-sm chat-open-send";
          btn.style.marginTop = "8px";
          btn.type = "button";
          btn.textContent = "Review & Confirm in Send Money";
          btn.addEventListener("click", () => switchPanel("send"));
          typingBubble.appendChild(btn);
        }
        setRobotMood("success", "Ready");
        applyAiAction(res);
      });
    } catch (err) {
      typingBubble.textContent = err.message;
      setRobotMood("error", err.message);
    }
  });

  // ---- 6. TRANSACTION HISTORY ----
  async function loadHistory() {
    const params = new URLSearchParams();
    const dir = $("history-direction").value;
    const status = $("history-status").value;
    const q = $("history-search").value.trim();
    if (dir) params.set("direction", dir);
    if (status) params.set("status", status);
    if (q) params.set("q", q);

    const data = await window.ApiClient.get(`/api/payments/history?${params.toString()}`);
    const list = $("history-list");
    if (!data.transactions.length) {
      list.innerHTML = `<div class="tx-meta">No transactions found matching your filter.</div>`;
      return;
    }

    list.innerHTML = data.transactions
      .map(
        (tx) => `
        <div class="tx-item">
          <div>
            <strong>${tx.direction === "SENT" ? "↑ Sent" : "↓ Received"} ₹${escapeHtml(tx.amount_inr)}</strong>
            <div class="tx-meta">${escapeHtml(tx.counterparty_name || "Unknown")} (${escapeHtml(tx.counterparty_vpa || "—")})</div>
            <div class="tx-meta">ID: ${escapeHtml(tx.tx_id)} • ${escapeHtml(new Date(tx.created_at).toLocaleString())}</div>
            ${tx.status_reason ? `<div class="tx-meta">${escapeHtml(tx.status_reason)}</div>` : ""}
          </div>
          <div style="text-align:right;">
            <span class="badge ${statusBadgeClass(tx.status)}">${escapeHtml(tx.status)}</span>
            <div class="tx-meta" style="margin-top:4px;">${escapeHtml(tx.provider)}</div>
            <div style="margin-top:6px;">
              <a class="btn btn-ghost btn-sm" href="/api/payments/receipt/${encodeURIComponent(tx.tx_id)}" target="_blank" rel="noopener">Receipt</a>
            </div>
          </div>
        </div>
      `
      )
      .join("");
  }

  $("refresh-history-btn").addEventListener("click", loadHistory);
  $("history-direction").addEventListener("change", loadHistory);
  $("history-status").addEventListener("change", loadHistory);
  $("history-search").addEventListener("input", loadHistory);

  // ---- NOTIFICATIONS & PAYMENT SETTINGS MODALS ----
  $("notif-btn").addEventListener("click", async () => {
    await refreshNotifications();
    $("notifications-modal").classList.remove("hidden");
  });
  $("close-notif-modal").addEventListener("click", () => {
    $("notifications-modal").classList.add("hidden");
  });
  $("mark-all-read-btn").addEventListener("click", async () => {
    await window.ApiClient.post("/api/notifications/read", {});
    await refreshNotifications();
    toast("Notifications Cleared", "All payment notifications marked as read.", "info");
  });

  function openSecurityModal() {
    hideEl($("security-modal-feedback"));
    $("prof-fullname").value = state.user.full_name || "";
    $("prof-vpa").value = state.user.upi_vpa || "";
    $("prof-lang").value = state.user.preferred_language || "en";
    $("webauthn-status-text").textContent = `Registered passkeys on this account: ${state.webauthnCount}`;
    $("security-modal").classList.remove("hidden");
  }

  $("security-btn").addEventListener("click", openSecurityModal);
  $("close-security-modal").addEventListener("click", () => {
    $("security-modal").classList.add("hidden");
  });

  $("profile-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await window.ApiClient.post("/api/auth/profile", {
        full_name: $("prof-fullname").value.trim(),
        upi_vpa: $("prof-vpa").value.trim(),
        preferred_language: $("prof-lang").value,
      });
      state.user = res.user;
      applyUserLanguage(state.user.preferred_language);
      $("user-vpa-display").textContent = state.user.upi_vpa
        ? `UPI ID: ${state.user.upi_vpa}`
        : "UPI ID: Not set";
      setRobotMood("success", "Profile updated");
      toast("Settings Saved", "Profile & UPI settings updated.", "success");
      showBanner($("security-modal-feedback"), "Profile updated successfully.", "success");
    } catch (err) {
      setRobotMood("error", err.message);
      showBanner($("security-modal-feedback"), err.message, "error");
    }
  });

  $("pin-setup-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await window.ApiClient.post("/api/auth/pin/setup", {
        password: $("pin-current-password").value,
        app_pin: $("pin-new-value").value.trim(),
      });
      state.user = res.user;
      $("pin-current-password").value = "";
      $("pin-new-value").value = "";
      setRobotMood("success", "App PIN updated");
      toast("Security Updated", "App Lock PIN updated securely.", "success");
      showBanner($("security-modal-feedback"), "App Lock PIN updated securely.", "success");
    } catch (err) {
      setRobotMood("error", err.message);
      showBanner($("security-modal-feedback"), err.message, "error");
    }
  });

  $("register-biometric-btn").addEventListener("click", async () => {
    try {
      const res = await window.BiometricAuth.registerPasskey();
      state.webauthnCount += 1;
      $("webauthn-status-text").textContent = `Registered passkeys on this account: ${state.webauthnCount}`;
      setRobotMood("success", "Biometric passkey registered");
      toast("Biometric Ready", "Passkey / Windows Hello registered.", "success");
      showBanner($("security-modal-feedback"), res.message || "Biometric passkey registered!", "success");
    } catch (err) {
      setRobotMood("error", err.message);
      showBanner($("security-modal-feedback"), err.message, "error");
    }
  });

  $("aadhaar-verify-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const out = $("aadhaar-verify-result");
    const input = $("aadhaar-number-input");
    const btn = $("aadhaar-verify-btn");
    btn.disabled = true;
    try {
      const res = await window.ApiClient.post("/api/verify/aadhaar", {
        aadhaar_number: input.value.trim(),
      });
      input.value = ""; // Never keep raw Aadhaar in DOM after check
      out.className = "success-banner";
      out.innerHTML = `<div><strong>Verified (Demo):</strong> ${escapeHtml(res.masked_aadhaar)}</div><div class="tx-meta" style="margin-top:4px;">${escapeHtml(res.message)}</div>`;
      out.classList.remove("hidden");
      setRobotMood("success", "Aadhaar demo check passed");
      toast("Aadhaar Demo Check", `Format valid: ${res.masked_aadhaar}`, "success");
    } catch (err) {
      out.className = "error-banner";
      out.textContent = err.message;
      out.classList.remove("hidden");
      setRobotMood("error", err.message);
    } finally {
      btn.disabled = false;
    }
  });

  $("ifsc-verify-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const out = $("ifsc-verify-result");
    const input = $("ifsc-code-input");
    const btn = $("ifsc-verify-btn");
    const code = input.value.trim().toUpperCase();
    input.value = code;
    btn.disabled = true;
    try {
      const res = await window.ApiClient.post("/api/verify/ifsc", {
        ifsc_code: code,
      });
      out.className = "success-banner";
      if (res.lookup_ok) {
        out.innerHTML = `<div><strong>${escapeHtml(res.bank)}</strong> (${escapeHtml(res.ifsc)})</div><div class="tx-meta" style="margin-top:4px;">${escapeHtml(res.branch)}${res.city ? ", " + escapeHtml(res.city) : ""}${res.state ? ", " + escapeHtml(res.state) : ""}</div>`;
      } else {
        out.textContent = res.message || `IFSC ${res.ifsc} format is valid.`;
      }
      out.classList.remove("hidden");
      setRobotMood("success", "IFSC verified");
      toast("IFSC Verified", res.lookup_ok ? `${res.bank} — ${res.branch}` : `${res.ifsc} format valid`, "success");
    } catch (err) {
      out.className = "error-banner";
      out.textContent = err.message;
      out.classList.remove("hidden");
      setRobotMood("error", err.message);
    } finally {
      btn.disabled = false;
    }
  });

  // Connect Phone QR modal
  const phoneModal = $("connect-phone-modal");
  $("connect-phone-btn")?.addEventListener("click", async () => {
    phoneModal?.classList.remove("hidden");
    const box = $("connect-phone-qr-box");
    const urlInput = $("connect-phone-url");
    const waLink = $("whatsapp-phone-link-btn");
    try {
      const data = await window.ApiClient.get("/api/qr/app-link");
      urlInput.value = data.url;
      box.innerHTML = `<img src="${escapeHtml(data.qr_data_url)}" alt="ChatShot Phone QR Code" style="width:190px;height:190px;border-radius:12px;background:#fff;padding:6px;" />`;
      waLink.href = `https://wa.me/?text=${encodeURIComponent("Open ChatShot on your phone: " + data.url)}`;
    } catch (err) {
      box.innerHTML = `<div class="error-banner">${escapeHtml(err.message)}</div>`;
    }
  });
  $("close-connect-phone-modal")?.addEventListener("click", () => phoneModal?.classList.add("hidden"));
  phoneModal?.addEventListener("click", (e) => {
    if (e.target === phoneModal) phoneModal.classList.add("hidden");
  });
  $("copy-phone-link-btn")?.addEventListener("click", async () => {
    const val = $("connect-phone-url")?.value || window.location.origin;
    try {
      await navigator.clipboard.writeText(val);
      toast("Link Copied", val, "success");
    } catch (_) {
      $("connect-phone-url")?.select();
      toast("Copy Link", "Tap Copy to share the link.", "info");
    }
  });

  // Legal Notice & Privacy modal
  const legalModal = $("legal-modal");
  $("open-legal-modal-btn")?.addEventListener("click", () => legalModal?.classList.remove("hidden"));
  $("close-legal-modal")?.addEventListener("click", () => legalModal?.classList.add("hidden"));
  legalModal?.addEventListener("click", (e) => {
    if (e.target === legalModal) legalModal.classList.add("hidden");
  });

  // Boot app
  bootstrap();
})();
