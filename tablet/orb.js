/**
 * Fluid breathing blue orb renderer for the Baymax stomach tablet.
 * Adapts motion and glow to: IDLE, LISTENING, THINKING, SURFING, SPEAKING, LOLLIPOP_MODE, ALERT_CHECK, ONBOARDING.
 */
(function () {
  const canvas = document.getElementById("orb-canvas");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");

  const state = {
    uiStatus: "IDLE",
    vocalAmp: 0.0,
    phase: 0,
  };

  window.BaymaxOrb = {
    setState(uiStatus) {
      state.uiStatus = String(uiStatus || "IDLE").toUpperCase();
    },
    setVocalAmplitude(amp) {
      state.vocalAmp = Math.max(0, Math.min(1, Number(amp) || 0));
    },
  };

  function drawOrb(ts) {
    const t = ts * 0.001;
    const w = canvas.width;
    const h = canvas.height;
    const cx = w / 2;
    const cy = h / 2;
    ctx.clearRect(0, 0, w, h);

    let baseRadius = 92;
    let breathAmp = 7;
    let breathSpeed = 1.4;
    let primaryColor = "#38bdf8";
    let secondaryColor = "#1d4ed8";
    let rippleCount = 1;

    switch (state.uiStatus) {
      case "LISTENING":
        breathAmp = 11;
        breathSpeed = 2.6;
        primaryColor = "#60a5fa";
        break;
      case "THINKING":
        breathAmp = 9;
        breathSpeed = 3.2;
        primaryColor = "#818cf8";
        secondaryColor = "#312e81";
        rippleCount = 2;
        break;
      case "SURFING":
        breathAmp = 12;
        breathSpeed = 4.0;
        primaryColor = "#22d3ee";
        secondaryColor = "#0369a1";
        rippleCount = 3;
        break;
      case "SPEAKING":
        breathAmp = 6 + state.vocalAmp * 26;
        breathSpeed = 5.0;
        primaryColor = "#38bdf8";
        secondaryColor = "#2563eb";
        rippleCount = 2;
        break;
      case "LOLLIPOP_MODE":
        breathAmp = 10;
        breathSpeed = 2.0;
        primaryColor = "#f472b6";
        secondaryColor = "#2563eb";
        break;
      case "ALERT_CHECK":
        breathAmp = 13;
        breathSpeed = 4.5;
        primaryColor = "#f59e0b";
        secondaryColor = "#b45309";
        rippleCount = 2;
        break;
      default:
        break;
    }

    const pulse = Math.sin(t * breathSpeed) * breathAmp;
    const radius = baseRadius + pulse + (state.uiStatus === "SPEAKING" ? state.vocalAmp * 18 : 0);

    // Outer wave / scan ripples (especially visible in SURFING & THINKING)
    for (let i = 0; i < rippleCount; i++) {
      const waveOffset = ((t * (state.uiStatus === "SURFING" ? 0.9 : 0.45) + i / rippleCount) % 1);
      const rRadius = radius + waveOffset * 48;
      const alpha = (1 - waveOffset) * 0.35;
      ctx.beginPath();
      ctx.arc(cx, cy, rRadius, 0, Math.PI * 2);
      ctx.strokeStyle = primaryColor;
      ctx.globalAlpha = alpha;
      ctx.lineWidth = 2.5;
      ctx.stroke();
    }
    ctx.globalAlpha = 1;

    // Fluid radial gradient sphere
    const grad = ctx.createRadialGradient(
      cx - radius * 0.28,
      cy - radius * 0.28,
      radius * 0.12,
      cx,
      cy,
      radius
    );
    grad.addColorStop(0, "#e0f2fe");
    grad.addColorStop(0.35, primaryColor);
    grad.addColorStop(1, secondaryColor);

    ctx.save();
    ctx.shadowColor = primaryColor;
    ctx.shadowBlur = 32 + (state.uiStatus === "SPEAKING" ? state.vocalAmp * 24 : 0);
    ctx.beginPath();

    // Subtle organic fluid contour
    const points = 64;
    for (let i = 0; i <= points; i++) {
      const angle = (i / points) * Math.PI * 2;
      const wobble =
        Math.sin(angle * 3 + t * 2.2) * (state.uiStatus === "SURFING" ? 4.5 : 2.0) +
        Math.cos(angle * 5 - t * 1.6) * 1.5;
      const r = radius + wobble;
      const x = cx + Math.cos(angle) * r;
      const y = cy + Math.sin(angle) * r;
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.closePath();
    ctx.fillStyle = grad;
    ctx.fill();
    ctx.restore();

    requestAnimationFrame(drawOrb);
  }

  requestAnimationFrame(drawOrb);
})();
