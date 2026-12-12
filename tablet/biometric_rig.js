/**
 * Real-time 3D-projected electric-cyan (#00E5FF -> #0088FF) wireframe human
 * biometric scanner, 360° turnaround, skeletal calibration, and training rig.
 */
(function () {
  const canvas = document.getElementById("biometric-canvas");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");

  const state = {
    mode: "AUTO", // AUTO | SCAN | ROTATE | CALIBRATE | TRAIN
    statusText: "SYSTEM OK",
    injuredRegion: "none",
    injurySeverity: "low",
  };

  const REGION_JOINTS = {
    head: ["head"],
    neck: ["neck"],
    chest: ["chest"],
    abdomen: ["chest", "pelvis"],
    back: ["chest", "pelvis"],
    l_shoulder: ["lShl"],
    r_shoulder: ["rShl"],
    l_elbow: ["lElb"],
    r_elbow: ["rElb"],
    l_wrist: ["lWrs"],
    r_wrist: ["rWrs"],
    l_knee: ["lKnee"],
    r_knee: ["rKnee"],
    l_ankle: ["lAnk"],
    r_ankle: ["rAnk"],
  };

  window.HugoBiometricRig = {
    setMode(mode, statusText) {
      state.mode = String(mode || "AUTO").toUpperCase();
      if (statusText) state.statusText = String(statusText).toUpperCase();
    },
    setInjury(region, severity) {
      state.injuredRegion = String(region || "none").toLowerCase();
      state.injurySeverity = String(severity || "moderate").toLowerCase();
    },
  };

  // Base anatomical 3D skeleton (Y up from floor = 0 to head = 1.75)
  const BASE_JOINTS = {
    head: [0, 1.62, 0],
    neck: [0, 1.44, 0],
    chest: [0, 1.24, 0],
    pelvis: [0, 0.94, 0],
    lShl: [-0.21, 1.40, 0],
    lElb: [-0.28, 1.12, 0.03],
    lWrs: [-0.31, 0.86, 0.06],
    rShl: [0.21, 1.40, 0],
    rElb: [0.28, 1.12, 0.03],
    rWrs: [0.31, 0.86, 0.06],
    lHip: [-0.11, 0.92, 0],
    lKnee: [-0.12, 0.49, 0.02],
    lAnk: [-0.12, 0.06, 0],
    rHip: [0.11, 0.92, 0],
    rKnee: [0.12, 0.49, 0.02],
    rAnk: [0.12, 0.06, 0],
  };

  const BONES = [
    ["head", "neck"],
    ["neck", "chest"],
    ["chest", "pelvis"],
    ["neck", "lShl"],
    ["lShl", "lElb"],
    ["lElb", "lWrs"],
    ["neck", "rShl"],
    ["rShl", "rElb"],
    ["rElb", "rWrs"],
    ["pelvis", "lHip"],
    ["lHip", "lKnee"],
    ["lKnee", "lAnk"],
    ["pelvis", "rHip"],
    ["rHip", "rKnee"],
    ["rKnee", "rAnk"],
    // Torso polygonal ribcage / pelvis wireframe struts
    ["lShl", "chest"],
    ["rShl", "chest"],
    ["lShl", "lHip"],
    ["rShl", "rHip"],
    ["lHip", "rHip"],
  ];

  function cloneJoints() {
    const out = {};
    for (const k in BASE_JOINTS) out[k] = BASE_JOINTS[k].slice();
    return out;
  }

  function lerp(a, b, t) {
    return a + (b - a) * t;
  }

  function buildPose(phaseName, p) {
    const j = cloneJoints();
    const s = 0.5 - 0.5 * Math.cos(p * Math.PI * 2);

    if (phaseName === "T_POSE") {
      j.lElb = [lerp(-0.28, -0.46, s), lerp(1.12, 1.40, s), 0];
      j.lWrs = [lerp(-0.31, -0.72, s), lerp(0.86, 1.40, s), 0];
      j.rElb = [lerp(0.28, 0.46, s), lerp(1.12, 1.40, s), 0];
      j.rWrs = [lerp(0.31, 0.72, s), lerp(0.86, 1.40, s), 0];
    } else if (phaseName === "OVERHEAD") {
      j.lElb = [lerp(-0.28, -0.22, s), lerp(1.12, 1.66, s), 0];
      j.lWrs = [lerp(-0.31, -0.18, s), lerp(0.86, 1.92, s), 0];
      j.rElb = [lerp(0.28, 0.22, s), lerp(1.12, 1.66, s), 0];
      j.rWrs = [lerp(0.31, 0.18, s), lerp(0.86, 1.92, s), 0];
    } else if (phaseName === "HIGH_KNEE") {
      j.lKnee = [-0.12, lerp(0.49, 0.92, s), lerp(0.02, 0.34, s)];
      j.lAnk = [-0.12, lerp(0.06, 0.52, s), lerp(0, 0.34, s)];
    } else if (phaseName === "SQUAT") {
      const drop = 0.34 * s;
      j.head[1] -= drop;
      j.neck[1] -= drop;
      j.chest[1] -= drop;
      j.pelvis[1] -= drop;
      j.lShl[1] -= drop;
      j.rShl[1] -= drop;
      j.lHip[1] -= drop;
      j.rHip[1] -= drop;
      j.pelvis[2] = -0.14 * s;
      j.lHip[2] = -0.14 * s;
      j.rHip[2] = -0.14 * s;
      j.lKnee[2] = 0.24 * s;
      j.rKnee[2] = 0.24 * s;
      j.lElb = [-0.26, 1.12 - drop * 0.7, 0.24 * s];
      j.lWrs = [-0.22, 1.14 - drop * 0.5, 0.48 * s];
      j.rElb = [0.26, 1.12 - drop * 0.7, 0.24 * s];
      j.rWrs = [0.22, 1.14 - drop * 0.5, 0.48 * s];
    }
    return j;
  }

  function project(pt, yaw, w, h) {
    const cosY = Math.cos(yaw);
    const sinY = Math.sin(yaw);
    const x = pt[0] * cosY - pt[2] * sinY;
    const z = pt[0] * sinY + pt[2] * cosY;
    const y = pt[1];
    const scale = (h * 0.68) / (2.6 + z * 0.45);
    return {
      x: w * 0.5 + x * scale,
      y: h * 0.87 - y * scale,
      z,
    };
  }

  function render(ts) {
    const t = ts * 0.001;
    const w = canvas.width;
    const h = canvas.height;
    ctx.clearRect(0, 0, w, h);

    // Subtle blueprint grid
    ctx.strokeStyle = "rgba(0, 229, 255, 0.08)";
    ctx.lineWidth = 1;
    for (let gx = 0; gx < w; gx += 16) {
      ctx.beginPath();
      ctx.moveTo(gx, 0);
      ctx.lineTo(gx, h);
      ctx.stroke();
    }
    for (let gy = 0; gy < h; gy += 16) {
      ctx.beginPath();
      ctx.moveTo(0, gy);
      ctx.lineTo(w, gy);
      ctx.stroke();
    }

    // Determine active sequence phase
    let activeMode = state.mode;
    if (activeMode === "AUTO") {
      const cycle = Math.floor(t / 5) % 4;
      activeMode = ["SCAN", "ROTATE", "CALIBRATE", "TRAIN"][cycle];
    }

    let yaw = 0.22 * Math.sin(t * 0.8);
    let poseName = "NEUTRAL";
    let phaseProgress = (t * 0.45) % 1;
    let footerLabel = state.statusText || "SYSTEM OK";

    if (activeMode === "SCAN") {
      footerLabel = phaseProgress > 0.82 ? "SCAN COMPLETE" : "BIOMETRIC SCAN";
    } else if (activeMode === "ROTATE") {
      yaw = (t * 1.1) % (Math.PI * 2);
      const deg = Math.round(((yaw * 180) / Math.PI) % 360);
      footerLabel = `360° ROT: ${deg}°`;
    } else if (activeMode === "CALIBRATE") {
      const idx = Math.floor(t / 2.5) % 3;
      poseName = ["T_POSE", "HIGH_KNEE", "OVERHEAD"][idx];
      footerLabel = poseName.replace("_", " ");
    } else if (activeMode === "TRAIN") {
      poseName = "SQUAT";
      footerLabel = "SQUAT CALIB";
    }

    // Circular glowing floor platform
    const platY = h * 0.87;
    ctx.save();
    ctx.strokeStyle = "#00E5FF";
    ctx.shadowColor = "#00E5FF";
    ctx.shadowBlur = 10;
    ctx.lineWidth = 1.4;
    ctx.beginPath();
    ctx.ellipse(w * 0.5, platY, w * 0.28, 7, 0, 0, Math.PI * 2);
    ctx.stroke();
    ctx.strokeStyle = "rgba(0, 136, 255, 0.55)";
    ctx.beginPath();
    ctx.ellipse(w * 0.5, platY, w * 0.36, 10, 0, 0, Math.PI * 2);
    ctx.stroke();
    ctx.restore();

    const joints = buildPose(poseName, phaseProgress);
    const proj = {};
    for (const k in joints) proj[k] = project(joints[k], yaw, w, h);

    // Wireframe skeleton & mesh glow
    ctx.save();
    ctx.strokeStyle = "#00E5FF";
    ctx.shadowColor = "#0088FF";
    ctx.shadowBlur = 8;
    ctx.lineWidth = 1.5;
    for (let i = 0; i < BONES.length; i++) {
      const a = proj[BONES[i][0]];
      const b = proj[BONES[i][1]];
      ctx.beginPath();
      ctx.moveTo(a.x, a.y);
      ctx.lineTo(b.x, b.y);
      ctx.stroke();
    }

    // Head wireframe ring
    ctx.beginPath();
    ctx.arc(proj.head.x, proj.head.y, 9, 0, Math.PI * 2);
    ctx.stroke();

    // Illuminated vertex joints
    ctx.fillStyle = "#e0f2fe";
    for (const k in proj) {
      ctx.beginPath();
      ctx.arc(proj[k].x, proj[k].y, 2.2, 0, Math.PI * 2);
      ctx.fill();
    }

    // 3D Anatomical Injury & Inflammation Localization overlay
    const injKeys = REGION_JOINTS[state.injuredRegion];
    if (injKeys && injKeys.length > 0) {
      const pulse = 0.55 + 0.45 * Math.sin(t * 6.5);
      const injColor = state.injurySeverity === "high" ? "#ef4444" : "#f59e0b";
      injKeys.forEach((jk) => {
        const pt = proj[jk];
        if (!pt) return;
        const g = ctx.createRadialGradient(pt.x, pt.y, 1, pt.x, pt.y, 18 + pulse * 8);
        g.addColorStop(0, injColor);
        g.addColorStop(1, "rgba(239, 68, 68, 0)");
        ctx.fillStyle = g;
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, 18 + pulse * 8, 0, Math.PI * 2);
        ctx.fill();

        ctx.strokeStyle = injColor;
        ctx.lineWidth = 1.4;
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, 9 + pulse * 4, 0, Math.PI * 2);
        ctx.stroke();
      });
      footerLabel = `LOC: ${state.injuredRegion.toUpperCase()}`;
    }
    ctx.restore();

    // Sweeping laser scan plane during SCAN mode
    if (activeMode === "SCAN") {
      const scanY = h * 0.14 + phaseProgress * (h * 0.74);
      ctx.save();
      const grad = ctx.createLinearGradient(0, scanY - 12, 0, scanY + 2);
      grad.addColorStop(0, "rgba(0, 229, 255, 0)");
      grad.addColorStop(1, "rgba(0, 229, 255, 0.45)");
      ctx.fillStyle = grad;
      ctx.fillRect(w * 0.12, scanY - 12, w * 0.76, 14);
      ctx.strokeStyle = "#7dd3fc";
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.moveTo(w * 0.1, scanY);
      ctx.lineTo(w * 0.9, scanY);
      ctx.stroke();
      ctx.restore();
    }

    // Telemetry label at bottom
    ctx.fillStyle = "#7dd3fc";
    ctx.font = "700 9px Consolas, monospace";
    ctx.textAlign = "center";
    ctx.fillText(footerLabel, w * 0.5, h - 4);

    requestAnimationFrame(render);
  }

  requestAnimationFrame(render);
})();
