/**
 * Gemini-Live-style rising light wave & atmospheric blue fog plume renderer.
 * Fog wisps and fluid light curtains rise continuously from the bottom edge upward
 * against the pure-black /tablet canvas and fade out smoothly as they ascend.
 */
(function () {
  const canvas = document.getElementById("orb-canvas");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");

  let w = window.innerWidth;
  let h = Math.min(420, Math.round(window.innerHeight * 0.55));
  function resize() {
    // Cap DPR at 1 so low-RAM (2GB) tablets avoid 4x GPU fill-rate overhead
    const dpr = 1;
    w = canvas.clientWidth || window.innerWidth;
    h = canvas.clientHeight || Math.min(420, Math.round(window.innerHeight * 0.55));
    canvas.width = Math.max(1, Math.floor(w * dpr));
    canvas.height = Math.max(1, Math.floor(h * dpr));
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }
  resize();
  window.addEventListener("resize", resize);

  const state = {
    uiStatus: "LISTENING",
    vocalAmp: 0.0,
    smoothAmp: 0.0,
  };

  window.HugoOrb = {
    setState(uiStatus) {
      state.uiStatus = String(uiStatus || "IDLE").toUpperCase();
    },
    setVocalAmplitude(amp) {
      state.vocalAmp = Math.max(0, Math.min(1, Number(amp) || 0));
    },
  };

  function getPalette(st) {
    switch (st) {
      case "THINKING":
        return { left: "#38bdf8", center: "#818cf8", right: "#0284c7", intensity: 0.78, speed: 1.5 };
      case "SURFING":
        return { left: "#06b6d4", center: "#38bdf8", right: "#7dd3fc", intensity: 0.88, speed: 2.0 };
      case "SPEAKING":
        return { left: "#0284c7", center: "#38bdf8", right: "#bae6fd", intensity: 1.0, speed: 2.4 };
      case "LOLLIPOP_MODE":
        return { left: "#f472b6", center: "#38bdf8", right: "#60a5fa", intensity: 0.85, speed: 1.4 };
      case "ALERT_CHECK":
        return { left: "#ef4444", center: "#f59e0b", right: "#38bdf8", intensity: 0.92, speed: 2.5 };
      case "IDLE":
        return { left: "#0369a1", center: "#0ea5e9", right: "#0284c7", intensity: 0.52, speed: 0.8 };
      default: // LISTENING / ONBOARDING
        return { left: "#0284c7", center: "#38bdf8", right: "#7dd3fc", intensity: 0.82, speed: 1.3 };
    }
  }

  // Rising fog wisps that continuously travel from bottom (progress=0) upward (progress=1)
  const WISPS = Array.from({ length: 7 }, (_, i) => ({
    xNorm: 0.14 + (i / 6) * 0.72,
    phase: i * 0.143,
    driftAmp: 26 + (i % 3) * 14,
    rxNorm: 0.16 + (i % 2) * 0.06,
    ryBase: 64 + (i % 3) * 18,
  }));

  function drawPlume(cx, cy, rx, ry, color, alpha) {
    if (alpha <= 0.005 || rx <= 1 || ry <= 1) return;
    ctx.save();
    ctx.translate(cx, cy);
    ctx.scale(1, ry / rx);
    const g = ctx.createRadialGradient(0, 0, 0, 0, 0, rx);
    g.addColorStop(0, color);
    g.addColorStop(0.45, color);
    g.addColorStop(1, "rgba(0, 0, 0, 0)");
    ctx.globalAlpha = Math.max(0, Math.min(1, alpha));
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(0, 0, rx, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  function drawRisingLightCurtain(t, pal, amp) {
    // Fluid wave silhouette anchored at bottom, rising upward into a vertical gradient fog
    const baseHeight = h * (0.28 + amp * 0.34);
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(0, h);
    const steps = 36;
    for (let i = 0; i <= steps; i++) {
      const u = i / steps;
      const x = u * w;
      const edgeBell = Math.sin(u * Math.PI); // taller in center, tapers at screen edges
      const wave1 = Math.sin(u * 4.2 + t * pal.speed * 1.4) * (18 + amp * 34);
      const wave2 = Math.cos(u * 7.5 - t * pal.speed * 1.9) * (10 + amp * 22);
      const y = h - Math.max(18, (baseHeight + wave1 + wave2) * (0.35 + 0.65 * edgeBell));
      ctx.lineTo(x, y);
    }
    ctx.lineTo(w, h);
    ctx.closePath();

    const grad = ctx.createLinearGradient(0, h - baseHeight - 40, 0, h);
    grad.addColorStop(0, "rgba(56, 189, 248, 0)");
    grad.addColorStop(0.45, pal.center);
    grad.addColorStop(0.85, pal.right);
    grad.addColorStop(1, "#e0f2fe");
    ctx.globalAlpha = pal.intensity * (0.34 + amp * 0.28);
    ctx.fillStyle = grad;
    ctx.fill();
    ctx.restore();
  }

  let lastRenderTs = 0;
  function render(ts) {
    if (ts - lastRenderTs < 32) { // ~30fps cap for smooth 2GB-RAM tablet battery & thermals
      requestAnimationFrame(render);
      return;
    }
    lastRenderTs = ts;
    const t = ts * 0.001;
    state.smoothAmp += (state.vocalAmp - state.smoothAmp) * 0.22;
    ctx.clearRect(0, 0, w, h);

    const pal = getPalette(state.uiStatus);
    const amp = state.smoothAmp;

    ctx.save();
    ctx.filter = "blur(28px)";
    ctx.globalCompositeOperation = "screen";

    // 1. Rising fluid light wave curtain from bottom
    drawRisingLightCurtain(t, pal, amp);

    // 2. Bottom horizon glow anchor
    drawPlume(
      w * 0.5 + Math.sin(t * pal.speed * 0.5) * (w * 0.03),
      h + 12,
      w * 0.52,
      78 + amp * 68,
      pal.center,
      pal.intensity * 0.72
    );

    // 3. Continuous bottom-to-top rising fog plumes that fade as they ascend
    for (let i = 0; i < WISPS.length; i++) {
      const wisp = WISPS[i];
      const progress = (t * (0.18 + pal.speed * 0.08) + wisp.phase) % 1; // 0 = bottom, 1 = top
      const travel = h * (0.48 + amp * 0.32);
      const cy = h + 16 - progress * travel;
      const cx = w * wisp.xNorm + Math.sin(t * pal.speed + i * 1.7) * wisp.driftAmp;
      const fadeIn = Math.min(1, progress * 3.5);
      const fadeOut = Math.pow(1 - progress, 1.35);
      const alpha = pal.intensity * (0.42 + amp * 0.35) * fadeIn * fadeOut;
      const color = i % 3 === 0 ? pal.left : i % 3 === 1 ? pal.center : pal.right;
      drawPlume(
        cx,
        cy,
        w * wisp.rxNorm * (1 + progress * 0.35),
        wisp.ryBase + amp * 48 + progress * 36,
        color,
        alpha
      );
    }

    // 4. Bright sky-white core rising from bottom center during speech
    if (amp > 0.05 || state.uiStatus === "SPEAKING") {
      drawPlume(
        w * 0.5 + Math.sin(t * pal.speed * 1.2) * 18,
        h + 8 - (24 + amp * 80),
        w * 0.2,
        48 + amp * 72,
        "#ffffff",
        0.22 + amp * 0.42
      );
    }

    ctx.restore();
    requestAnimationFrame(render);
  }

  requestAnimationFrame(render);
})();
