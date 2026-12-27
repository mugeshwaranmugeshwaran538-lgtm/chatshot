/**
 * Futuristic 3D Card Lift & Tilt (hover + tap), Mouse/Touch Parallax,
 * Lightweight Background Particles, Scroll Reveal & SVG Toast Notifications.
 * Respects prefers-reduced-motion and optimizes for low-end laptops.
 */
window.Effects3D = (() => {
  let reducedMotion = false;

  const TOAST_ICONS = {
    success:
      '<svg viewBox="0 0 24 24" class="icon-svg"><path d="M20 6L9 17l-5-5"/></svg>',
    error:
      '<svg viewBox="0 0 24 24" class="icon-svg"><circle cx="12" cy="12" r="10"/><path d="M15 9l-6 6M9 9l6 6"/></svg>',
    warning:
      '<svg viewBox="0 0 24 24" class="icon-svg"><path d="M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z"/><path d="M12 9v4M12 17h.01"/></svg>',
    info:
      '<svg viewBox="0 0 24 24" class="icon-svg"><circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/></svg>',
  };

  function checkReducedMotion() {
    const mq = window.matchMedia
      ? window.matchMedia("(prefers-reduced-motion: reduce)")
      : null;
    reducedMotion = Boolean(mq && mq.matches);
    if (mq && mq.addEventListener) {
      mq.addEventListener("change", (e) => {
        reducedMotion = e.matches;
      });
    }
    return reducedMotion;
  }

  function isReducedMotion() {
    return reducedMotion;
  }

  function initTiltCards() {
    if (reducedMotion) return;

    document.querySelectorAll(".tilt-card").forEach((card) => {
      if (card.dataset.tiltBound) return;
      card.dataset.tiltBound = "1";

      card.addEventListener("pointermove", (e) => {
        if (reducedMotion || e.pointerType === "touch") return;
        const rect = card.getBoundingClientRect();
        const x = (e.clientX - rect.left) / rect.width;
        const y = (e.clientY - rect.top) / rect.height;
        const rotateY = (x - 0.5) * 10;
        const rotateX = (0.5 - y) * 9;

        card.style.transform = `perspective(1000px) rotateX(${rotateX.toFixed(
          2
        )}deg) rotateY(${rotateY.toFixed(2)}deg) translateY(-4px)`;
        card.style.setProperty("--glare-x", `${(x * 100).toFixed(1)}%`);
        card.style.setProperty("--glare-y", `${(y * 100).toFixed(1)}%`);
      });

      card.addEventListener("pointerdown", (e) => {
        if (reducedMotion) return;
        const rect = card.getBoundingClientRect();
        const x = (e.clientX - rect.left) / rect.width;
        const y = (e.clientY - rect.top) / rect.height;
        const rotateY = (x - 0.5) * 8;
        const rotateX = (0.5 - y) * 8;
        card.style.transform = `perspective(1000px) rotateX(${rotateX.toFixed(
          2
        )}deg) rotateY(${rotateY.toFixed(2)}deg) scale(0.985)`;
      });

      const reset = () => {
        card.style.transform = "";
      };
      card.addEventListener("pointerup", reset);
      card.addEventListener("pointerleave", reset);
      card.addEventListener("pointercancel", reset);
    });
  }

  function initParallax() {
    if (reducedMotion) return;
    window.addEventListener(
      "pointermove",
      (e) => {
        if (reducedMotion) return;
        const nx = e.clientX / window.innerWidth - 0.5;
        const ny = e.clientY / window.innerHeight - 0.5;
        document.documentElement.style.setProperty("--px", (nx * 26).toFixed(1) + "px");
        document.documentElement.style.setProperty("--py", (ny * 26).toFixed(1) + "px");
      },
      { passive: true }
    );
  }

  function initBgParticles() {
    const container = document.getElementById("bg-particles");
    if (!container || reducedMotion) return;
    if (container.childElementCount > 0) return;

    // Lightweight 26 CSS particles (GPU-friendly transform/opacity only)
    const count = 26;
    const frag = document.createDocumentFragment();
    for (let i = 0; i < count; i++) {
      const dot = document.createElement("span");
      dot.className = "bg-particle";
      dot.style.left = `${(Math.random() * 100).toFixed(2)}%`;
      dot.style.top = `${(Math.random() * 100).toFixed(2)}%`;
      const size = 2 + Math.random() * 3;
      dot.style.width = `${size.toFixed(1)}px`;
      dot.style.height = `${size.toFixed(1)}px`;
      dot.style.animationDuration = `${(9 + Math.random() * 10).toFixed(1)}s`;
      dot.style.animationDelay = `${(-Math.random() * 10).toFixed(1)}s`;
      frag.appendChild(dot);
    }
    container.appendChild(frag);
  }

  function initScrollReveal() {
    const els = document.querySelectorAll(".reveal-on-scroll");
    if (reducedMotion || !("IntersectionObserver" in window)) {
      els.forEach((el) => el.classList.add("reveal-visible"));
      return;
    }

    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add("reveal-visible");
          }
        });
      },
      { threshold: 0.08 }
    );
    els.forEach((el) => observer.observe(el));
  }

  function showToast(title, message, level = "info") {
    const stack = document.getElementById("toast-stack");
    if (!stack) return;

    const toast = document.createElement("div");
    toast.className = `toast toast-${level}`;

    const header = document.createElement("div");
    header.className = "toast-title";
    header.innerHTML = `<span class="toast-icon-wrap">${
      TOAST_ICONS[level] || TOAST_ICONS.info
    }</span><span></span>`;
    header.querySelector("span:last-child").textContent = title;

    const body = document.createElement("div");
    body.className = "toast-msg";
    body.textContent = message;

    const bar = document.createElement("div");
    bar.className = "toast-progress";

    toast.appendChild(header);
    toast.appendChild(body);
    toast.appendChild(bar);

    toast.addEventListener("click", () => dismissToast(toast));
    stack.appendChild(toast);

    requestAnimationFrame(() => toast.classList.add("toast-enter"));
    setTimeout(() => dismissToast(toast), 5200);
  }

  function dismissToast(toast) {
    if (!toast || toast.dataset.closing) return;
    toast.dataset.closing = "1";
    toast.classList.remove("toast-enter");
    toast.classList.add("toast-exit");
    setTimeout(() => toast.remove(), 280);
  }

  function initAll() {
    checkReducedMotion();
    initBgParticles();
    initTiltCards();
    initParallax();
    initScrollReveal();
  }

  return {
    initAll,
    initTiltCards,
    showToast,
    isReducedMotion,
  };
})();
