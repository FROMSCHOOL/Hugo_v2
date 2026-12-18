/**
 * Minimal Hugo /tablet controller:
 * - Pure black screen with Gemini-Live bottom blue fog/water waveform
 * - Auto-starts hands-free Live Voice + camera/mic stream on load/first tap
 * - Conditionally reveals Diagnostic HUD (with trend), Training Steps, Lollipop,
 *   1-10 Emoji Pain Scale + 1-5 Satisfaction, and Exit Gate only when triggered.
 */
(function () {
  const uiStateLabel = document.getElementById("ui-state-label");
  const spokenCaption = document.getElementById("spoken-caption");
  const liveInterim = document.getElementById("live-interim");
  const orbTapArea = document.getElementById("orb-tap-area");

  const trainingCard = document.getElementById("training-card");
  const trainingSteps = document.getElementById("training-steps");
  const lollipopCard = document.getElementById("lollipop-card");
  const lollipopDesc = document.getElementById("lollipop-desc");
  const onboardingCard = document.getElementById("onboarding-card");

  const hudCard = document.getElementById("hud-card");
  const hudTitle = document.getElementById("hud-title");
  const hudBadge = document.getElementById("hud-badge");
  const hudTemp = document.getElementById("hud-temp");
  const hudHum = document.getElementById("hud-hum");
  const hudDist = document.getElementById("hud-dist");
  const hudHr = document.getElementById("hud-hr");
  const hudSpo2 = document.getElementById("hud-spo2");
  const hudBodyTemp = document.getElementById("hud-body-temp");
  const hudTrend = document.getElementById("hud-trend");
  const hudSafety = document.getElementById("hud-safety");
  const hudSymptoms = document.getElementById("hud-symptoms");
  const searchLinksCard = document.getElementById("search-links-card");
  const searchLinksList = document.getElementById("search-links-list");

  const ratingCard = document.getElementById("rating-card");
  const ratingSaved = document.getElementById("rating-saved");
  const exitGateCard = document.getElementById("exit-gate-card");
  const emojiButtons = document.querySelectorAll("#emoji-scale .emoji-btn");
  const starButtons = document.querySelectorAll("#satisfaction-stars button");

  const audioBanner = document.getElementById("audio-banner");
  const btnBannerAudio = document.getElementById("btn-banner-audio");
  const btnAcceptLollipop = document.getElementById("btn-accept-lollipop");
  const btnExitGate = document.getElementById("btn-exit-gate");

  let selectedSatisfaction = 5;
  let userPausedLive = false;
  let camMicStarted = false;
  let pendingDoctorRedirect = "";
  const tempHistory = [];

  const STATE_DISPLAY_LABELS = {
    IDLE: "IDLE",
    ONBOARDING: "ONBOARDING",
    LISTENING: "LISTENING",
    THINKING: "THINKING",
    SURFING: "SURFING",
    SPEAKING: "SPEAKING",
    LOLLIPOP_MODE: "LOLLIPOP CARE",
    ALERT_CHECK: "CARE TRIAGE",
    RESULTS_RATING: "CARE RATING",
  };

  function setUIStatus(status) {
    const raw = String(status || "IDLE").toUpperCase();
    const label = STATE_DISPLAY_LABELS[raw] || raw;
    if (uiStateLabel) uiStateLabel.textContent = label;
    if (onboardingCard) onboardingCard.classList.toggle("hidden", raw !== "ONBOARDING");
    if (window.HugoOrb) window.HugoOrb.setState(raw);
    if (hudBadge && (raw === "LISTENING" || raw === "IDLE") && hudBadge.textContent === "ACTIVE") {
      hudBadge.textContent = "READY";
    }
    const micPill = document.getElementById("mic-pill");
    const micLabel = document.getElementById("mic-pill-label");
    if (micPill && micLabel && !userPausedLive) {
      micPill.classList.remove("listening", "hearing", "thinking", "speaking", "off");
      if (raw === "THINKING" || raw === "SURFING") {
        micPill.classList.add("thinking");
        micLabel.textContent = raw;
      } else if (raw === "SPEAKING" || raw === "LOLLIPOP_MODE") {
        micPill.classList.add("speaking");
        micLabel.textContent = "SPEAKING";
      } else {
        micPill.classList.add("listening");
        micLabel.textContent = raw === "IDLE" ? "LISTENING" : label;
      }
    }
  }

  function setSessionActive(active) {
    const on = Boolean(active);
    if (!on) {
      if (ratingCard) ratingCard.classList.add("hidden");
      if (hudCard) hudCard.classList.add("hidden");
      if (trainingCard) trainingCard.classList.add("hidden");
      if (spokenCaption) spokenCaption.classList.add("hidden");
    }
    if (exitGateCard) exitGateCard.classList.toggle("hidden", !on);
  }

  function stripTtsTags(txt) {
    return String(txt || "")
      .replace(/\[[A-Za-z0-9_ ]+\]/g, "")
      .replace(/\s+/g, " ")
      .trim();
  }

  function drawHudTrend() {
    if (!hudTrend) return;
    const pts = tempHistory.length > 0 ? tempHistory : [23.8, 24.0, 24.1, 24.0, 24.2, 24.1];
    const ctx = hudTrend.getContext("2d");
    const w = hudTrend.width;
    const h = hudTrend.height;
    ctx.clearRect(0, 0, w, h);

    // Subtle grid
    ctx.strokeStyle = "rgba(125, 211, 252, 0.14)";
    ctx.lineWidth = 1;
    for (let y = 18; y < h; y += 18) {
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(w, y);
      ctx.stroke();
    }

    const minV = Math.min(...pts, 18) - 2;
    const maxV = Math.max(...pts, 32) + 2;
    const span = Math.max(1, maxV - minV);

    ctx.beginPath();
    pts.forEach((val, idx) => {
      const x = pts.length === 1 ? w / 2 : (idx / (pts.length - 1)) * (w - 16) + 8;
      const y = h - 8 - ((val - minV) / span) * (h - 16);
      if (idx === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 2;
    ctx.stroke();
  }

  function updateTelemetry(t) {
    if (!t) return;
    const ecgActive = Boolean(t.ecg_checkup && t.ecg_checkup.active);
    if (hudCard && (ecgActive || t.mq135_raw != null || (t.temp_c != null && t.temp_c > 0))) {
      hudCard.classList.remove("hidden");
    }
    if (hudTemp) hudTemp.textContent = t.temp_c != null ? `${Number(t.temp_c).toFixed(1)} °C` : "-- °C";
    if (hudHum) hudHum.textContent = t.humidity_pct != null ? `${Math.round(t.humidity_pct)} %` : "-- %";
    if (hudDist) hudDist.textContent = t.distance_cm != null ? `${Math.round(t.distance_cm)} cm` : "-- cm";
    if (hudHr) {
      if (ecgActive) {
        hudHr.textContent = t.ecg_leads_off
          ? "REC: LEADS OFF"
          : `REC ECG (${t.ecg_checkup.sample_count || 0})`;
      } else if (t.ecg_checkup && t.ecg_checkup.last_analysis) {
        hudHr.textContent = t.ecg_checkup.last_analysis.bpm_text || "Analyzed";
      } else if (t.heart_rate_bpm != null) {
        hudHr.textContent = `${Math.round(t.heart_rate_bpm)} bpm`;
      } else {
        hudHr.textContent = "STANDBY";
      }
    }
    if (hudSafety && t.safety) {
      hudSafety.setAttribute("data-level", t.safety.level || "SAFE");
      hudSafety.textContent = `${t.safety.label || "SAFE / GOOD"} — ${t.safety.reason || ""}`;
    }
    if (hudSpo2) {
      if (t.emg_raw != null || t.mq135_raw != null) {
        const emgTxt = t.emg_raw != null ? `EMG ${Math.round(t.emg_raw)}` : "";
        const mqTxt = t.mq135_raw != null ? `AQ ${Math.round(t.mq135_raw)}` : "";
        hudSpo2.textContent = [emgTxt, mqTxt].filter(Boolean).join(" / ");
      } else if (t.spo2_pct != null) hudSpo2.textContent = `${Math.round(t.spo2_pct)}%`;
      else if (t.distance_cm != null) hudSpo2.textContent = `${Math.round(t.distance_cm)} cm`;
      else hudSpo2.textContent = "--";
    }
    if (hudBodyTemp) hudBodyTemp.textContent = t.body_temp_c != null ? `${Number(t.body_temp_c).toFixed(1)} °C` : "-- °C";
    if (t.temp_c != null) {
      tempHistory.push(Number(t.temp_c));
      if (tempHistory.length > 24) tempHistory.shift();
      drawHudTrend();
    }
  }

  function renderTrainingSteps(steps) {
    if (!trainingSteps || !trainingCard) return;
    trainingSteps.innerHTML = "";
    if (!Array.isArray(steps) || steps.length === 0) {
      trainingCard.classList.add("hidden");
      return;
    }
    steps.forEach((step) => {
      const li = document.createElement("li");
      li.textContent = step;
      trainingSteps.appendChild(li);
    });
    trainingCard.classList.remove("hidden");
  }

  function renderSearchLinks(links) {
    if (!searchLinksCard || !searchLinksList) return "";
    searchLinksList.replaceChildren();
    const safeLinks = Array.isArray(links) ? links : [];
    let firstSafeUrl = "";
    safeLinks.forEach((item) => {
      try {
        const url = new URL(String(item.url || ""));
        if (url.protocol !== "https:") return;
        if (!firstSafeUrl) firstSafeUrl = url.href;
        const li = document.createElement("li");
        const anchor = document.createElement("a");
        anchor.href = url.href;
        anchor.target = "_blank";
        anchor.rel = "noopener noreferrer";
        anchor.textContent = String(item.title || url.hostname).slice(0, 120);
        li.appendChild(anchor);
        searchLinksList.appendChild(li);
      } catch (_err) {
        // Ignore malformed or unsafe search results.
      }
    });
    searchLinksCard.classList.toggle("hidden", searchLinksList.children.length === 0);
    return firstSafeUrl;
  }

  function submitUserSpeech(text) {
    const cleaned = String(text || "").trim();
    if (!cleaned) return;
    if (window.HugoMedia && window.HugoMedia.setAwaitingReply) {
      window.HugoMedia.setAwaitingReply(true);
    }
    const send = (location) => window.HugoMedia.sendJson({
      type: "user_speech",
      text: cleaned,
      ...(location ? { location } : {}),
    });
    if (/\b(doctor|physician|gp|clinic|dentist|pediatrician|dermatologist|cardiologist|urgent care)\b/i.test(cleaned)
        && /\b(near me|nearby|closest)\b/i.test(cleaned)
        && window.isSecureContext
        && navigator.geolocation) {
      if (liveInterim) {
        liveInterim.textContent = "Hugo is asking for permission to use your location…";
        liveInterim.classList.remove("hidden");
      }
      navigator.geolocation.getCurrentPosition(
        (position) => {
          if (liveInterim) liveInterim.classList.add("hidden");
          send({
            latitude: position.coords.latitude,
            longitude: position.coords.longitude,
          });
        },
        () => {
          if (liveInterim) liveInterim.classList.add("hidden");
          send(null);
        },
        { enableHighAccuracy: false, maximumAge: 120000, timeout: 8000 }
      );
      return;
    }
    send(null);
  }

  function handleServerMessage(msg) {
    if (msg.session_active !== undefined) {
      setSessionActive(msg.session_active);
    }
    if (msg.telemetry) {
      updateTelemetry(msg.telemetry);
    }
    if (msg.type === "telemetry") {
      return;
    }

    if (msg.type === "stt_transcript") {
      const txt = String(msg.text || "").trim();
      if (!txt && window.HugoMedia && window.HugoMedia.setAwaitingReply) {
        window.HugoMedia.setAwaitingReply(false);
      }
      if (liveInterim) {
        liveInterim.textContent = txt ? `You: "${txt}"` : "";
        liveInterim.classList.toggle("hidden", !txt);
      }
      return;
    }

    if (msg.type === "ui_state") {
      setUIStatus(msg.ui_status);
      if (msg.prompt && spokenCaption) {
        spokenCaption.textContent = msg.prompt;
        spokenCaption.classList.remove("hidden");
      }
      if (msg.offer_lollipop !== undefined && lollipopCard) {
        lollipopCard.classList.toggle("hidden", !msg.offer_lollipop);
      }
      if (hudCard) {
        const st = String(msg.ui_status || "").toUpperCase();
        const hasLiveArduino = Boolean(msg.telemetry && (msg.telemetry.ecg_raw != null || msg.telemetry.mq135_raw != null));
        const showHud = st === "ALERT_CHECK" || st === "SURFING" || hasLiveArduino;
        hudCard.classList.toggle("hidden", !showHud);
        hudCard.classList.toggle("thermal", st === "ALERT_CHECK");
        if (hudTitle) hudTitle.textContent = st === "SURFING" ? "THERMAL & SEARCH MAP HUD" : "DIAGNOSTIC SCANNER HUD";
        if (hudBadge) hudBadge.textContent = st === "ALERT_CHECK" ? "ANOMALY" : st;
        if (window.HugoBiometricRig) {
          window.HugoBiometricRig.setMode(st === "SURFING" ? "ROTATE" : "SCAN", st);
        }
      }
      return;
    }

    if (msg.type === "stop_speech") {
      if (window.HugoMedia && window.HugoMedia.stopSpeechAudio) {
        window.HugoMedia.stopSpeechAudio();
      }
      return;
    }

    if (msg.type === "speak_preview") {
      pendingDoctorRedirect = "";
      renderSearchLinks([]);
      setUIStatus(msg.ui_status || "SPEAKING");
      const cleanSpoken = stripTtsTags(msg.spoken_text);
      if (spokenCaption && cleanSpoken) {
        spokenCaption.textContent = cleanSpoken;
        spokenCaption.classList.remove("hidden");
      }
      if (msg.training_or_care_steps) {
        renderTrainingSteps(msg.training_or_care_steps);
      }
      if (msg.offer_lollipop !== undefined && lollipopCard) {
        lollipopCard.classList.toggle("hidden", !msg.offer_lollipop);
      }
      return;
    }

    if (msg.type === "speak") {
      if (msg.search_links) pendingDoctorRedirect = renderSearchLinks(msg.search_links);
      setUIStatus(msg.ui_status || "SPEAKING");
      const cleanSpoken = stripTtsTags(msg.spoken_text);
      const cleanSummary = stripTtsTags(msg.results_summary);
      if (spokenCaption && cleanSpoken) {
        spokenCaption.textContent = cleanSpoken;
        spokenCaption.classList.remove("hidden");
      }
      if (hudCard) {
        const hasInjury = Boolean(msg.injured_region && msg.injured_region !== "none");
        const hasDistinctSummary = Boolean(cleanSummary && cleanSummary !== cleanSpoken);
        const showHud = hasInjury || Boolean(cleanSummary) || msg.ui_status === "ALERT_CHECK" || msg.ui_status === "SURFING";
        hudCard.classList.toggle("hidden", !showHud);
        hudCard.classList.toggle("thermal", msg.ui_status === "ALERT_CHECK" || hasInjury);
        if (hudBadge) hudBadge.textContent = msg.ui_status === "ALERT_CHECK" ? "ANOMALY" : (hasInjury ? "INJURY LOC" : "ACTIVE");
        if (hudSymptoms) {
          const baseTxt = hasDistinctSummary ? cleanSummary : "Biometric telemetry & comfort scan active.";
          const bio = msg.telemetry && msg.telemetry.biomarkers;
          const fer = msg.telemetry && msg.telemetry.rppg_fer;
          const extras = [];
          if (bio && bio.stress_index != null) extras.push(`Stress: ${bio.stress_index}`);
          if (fer && fer.emotion) extras.push(`Mood: ${fer.emotion}`);
          hudSymptoms.textContent = extras.length ? `${baseTxt} (${extras.join(" · ")})` : baseTxt;
        }
        if (window.HugoBiometricRig) {
          const hasSteps = Array.isArray(msg.training_or_care_steps) && msg.training_or_care_steps.length > 0;
          window.HugoBiometricRig.setMode(hasSteps ? "TRAIN" : (msg.ui_status === "SURFING" ? "ROTATE" : "SCAN"), msg.ui_status);
          window.HugoBiometricRig.setInjury(msg.injured_region || "none", msg.injury_severity || "moderate");
        }
        drawHudTrend();
      }
      if (msg.training_or_care_steps) {
        renderTrainingSteps(msg.training_or_care_steps);
      }
      if (lollipopCard) {
        lollipopCard.classList.toggle("hidden", !msg.offer_lollipop);
        if (msg.offer_lollipop && lollipopDesc) {
          lollipopDesc.textContent = "Please take a lollipop for comfort!";
        }
        if (btnAcceptLollipop) {
          btnAcceptLollipop.disabled = false;
          btnAcceptLollipop.textContent = "Accept";
        }
      }
      if (ratingCard) {
        const showScale = Boolean(msg.show_rating || msg.offer_lollipop || msg.ui_status === "ALERT_CHECK");
        ratingCard.classList.toggle("hidden", !showScale);
      }
      if (msg.show_rating) {
        setSessionActive(true);
      }

      const playReply = msg.tts_voice === "mock"
        ? window.HugoMedia.playSpeechText
        : window.HugoMedia.playSpeechAudio;
      playReply.call(
        window.HugoMedia,
        msg.tts_voice === "mock" ? msg.speech_text : msg.audio_wav_b64,
        msg.lipsync_frames,
        () => {
          const next = msg.post_ui_status || (window.HugoMedia.isListening() ? "LISTENING" : "IDLE");
          setUIStatus(next);
          if (next === "LISTENING" && !window.HugoMedia.isListening()) {
            ensureAutoLiveStarted();
          }
          if (hudBadge && hudBadge.textContent === "ACTIVE") {
            hudBadge.textContent = "READY";
          }
          if (msg.is_final_chunk !== false && pendingDoctorRedirect) {
            const destination = pendingDoctorRedirect;
            pendingDoctorRedirect = "";
            window.location.assign(destination);
          }
        },
        msg.is_final_chunk !== false,
        msg.speech_id ?? null
      );
      return;
    }

    if (msg.type === "speak_chunk") {
      const enqueueReply = msg.tts_voice === "mock"
        ? window.HugoMedia.enqueueSpeechText
        : window.HugoMedia.enqueueSpeechChunk;
      enqueueReply.call(
        window.HugoMedia,
        msg.tts_voice === "mock" ? msg.speech_text : msg.audio_wav_b64,
        msg.lipsync_frames,
        Boolean(msg.is_final_chunk),
        () => {
          const next = msg.post_ui_status || (window.HugoMedia.isListening() ? "LISTENING" : "IDLE");
          setUIStatus(next);
          if (next === "LISTENING" && !window.HugoMedia.isListening()) {
            ensureAutoLiveStarted();
          }
          if (msg.is_final_chunk && pendingDoctorRedirect) {
            const destination = pendingDoctorRedirect;
            pendingDoctorRedirect = "";
            window.location.assign(destination);
          }
        },
        msg.speech_id ?? null
      );
      return;
    }

    if (msg.type === "session_closed") {
      if (window.HugoMedia && window.HugoMedia.setAwaitingReply) {
        window.HugoMedia.setAwaitingReply(false);
      }
      setUIStatus(window.HugoMedia.isListening() ? "LISTENING" : "IDLE");
      setSessionActive(false);
      if (lollipopCard) lollipopCard.classList.add("hidden");
      if (hudSymptoms) hudSymptoms.textContent = "";
      if (liveInterim) {
        liveInterim.textContent = "";
        liveInterim.classList.add("hidden");
      }
      emojiButtons.forEach((b) => b.classList.remove("selected"));
      renderTrainingSteps([]);
    }
  }

  function startVoiceListening() {
    if (!window.HugoMedia.isSpeechRecognitionSupported()) return false;
    return window.HugoMedia.startListening({
      onInterim(text) {
        if (liveInterim) {
          liveInterim.textContent = text ? `"${text}"` : "";
          liveInterim.classList.toggle("hidden", !text);
        }
      },
      onFinal(text) {
        if (liveInterim) {
          liveInterim.textContent = "";
          liveInterim.classList.add("hidden");
        }
        submitUserSpeech(text);
      },
      onHearing(active) {
        const micPill = document.getElementById("mic-pill");
        const micLabel = document.getElementById("mic-pill-label");
        if (!micPill || !micLabel || userPausedLive) return;
        micPill.classList.remove("listening", "hearing", "thinking", "speaking", "off");
        if (active) {
          micPill.classList.add("hearing");
          micLabel.textContent = "HEARING YOU";
        } else {
          micPill.classList.add("listening");
          micLabel.textContent = "LISTENING";
        }
      },
      onStatusChange(active, errorMsg) {
        if (errorMsg && audioBanner) {
          if (btnBannerAudio) btnBannerAudio.textContent = errorMsg;
          audioBanner.classList.remove("hidden");
        } else if (!errorMsg && btnBannerAudio) {
          btnBannerAudio.textContent = "Tap anywhere to start Hugo Live";
        }
      },
    });
  }

  let gestureUnlockInFlight = false;

  function ensureAutoLiveStarted(fromGesture = false) {
    if (userPausedLive) return;
    if (fromGesture) {
      gestureUnlockInFlight = true;
      setTimeout(() => { gestureUnlockInFlight = false; }, 350);
    }
    window.HugoMedia.unlockAudio(Boolean(fromGesture));
    if (audioBanner) audioBanner.classList.add("hidden");
    if (!window.HugoMedia.isListening()) {
      startVoiceListening();
    }
    if (!camMicStarted) {
      camMicStarted = true;
      window.HugoMedia.enableCameraAndMic().catch(() => {
        camMicStarted = false;
      });
    }
  }

  // Compact Corner Mic Pill Toggle (On = start VAD, Off = stop mic + stop any speech)
  const micPillEl = document.getElementById("mic-pill");
  const micPillLbl = document.getElementById("mic-pill-label");
  if (micPillEl) {
    micPillEl.addEventListener("click", (e) => {
      e.stopPropagation();
      if (window.HugoMedia.isListening()) {
        userPausedLive = true;
        window.HugoMedia.stopListening();
        window.HugoMedia.stopSpeechAudio();
        window.HugoMedia.sendJson({ type: "interrupt" });
        micPillEl.classList.remove("listening", "hearing", "thinking", "speaking");
        micPillEl.classList.add("off");
        if (micPillLbl) micPillLbl.textContent = "MIC OFF";
      } else {
        userPausedLive = false;
        micPillEl.classList.remove("off");
        micPillEl.classList.add("listening");
        if (micPillLbl) micPillLbl.textContent = "LISTENING";
        ensureAutoLiveStarted(true);
      }
    });
  }

  // Auto-start Live Voice + Camera/Mic on load and on first user gesture
  ensureAutoLiveStarted(false);
  ["pointerdown", "keydown", "touchstart"].forEach((evtName) => {
    window.addEventListener(evtName, () => ensureAutoLiveStarted(true), { once: true, passive: true });
  });

  // Tap screen to interrupt Hugo while speaking, or toggle Live Voice
  function handleTapToggle(e) {
    if (gestureUnlockInFlight) return;
    if (e && (e.target.closest(".card") || e.target.closest(".tap-overlay"))) return;
    if (window.HugoMedia.isSpeakingNow()) {
      window.HugoMedia.stopSpeechAudio();
      setUIStatus("LISTENING");
      return;
    }
    if (window.HugoMedia.isListening()) {
      userPausedLive = true;
      window.HugoMedia.stopListening();
      setUIStatus("IDLE");
    } else {
      userPausedLive = false;
      ensureAutoLiveStarted(true);
      setUIStatus("LISTENING");
    }
  }
  if (orbTapArea) orbTapArea.addEventListener("click", handleTapToggle);

  if (btnBannerAudio) {
    btnBannerAudio.addEventListener("click", (e) => {
      e.stopPropagation();
      ensureAutoLiveStarted(true);
    });
  }

  window.HugoMedia.onAudioBlocked(() => {
    if (audioBanner) audioBanner.classList.remove("hidden");
  });

  if (btnAcceptLollipop) {
    btnAcceptLollipop.addEventListener("click", () => {
      btnAcceptLollipop.disabled = true;
      btnAcceptLollipop.textContent = "Accepted 🍭";
      if (lollipopDesc) lollipopDesc.textContent = "Enjoy your lollipop! Let Hugo know if you need anything else.";
      window.HugoMedia.sendJson({
        type: "tablet_input",
        payload: { lollipop_accepted: true, text: "Thank you for the lollipop." },
      });
    });
  }

  emojiButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const pain = Number(btn.dataset.pain || 3);
      emojiButtons.forEach((b) => b.classList.toggle("selected", b === btn));
      window.HugoMedia.sendJson({
        type: "tablet_input",
        payload: {
          pain_rating: pain,
          satisfaction_rating: selectedSatisfaction,
          text: `My pain rating is ${pain} out of 10.`,
        },
      });
      if (ratingSaved) {
        ratingSaved.classList.remove("hidden");
        setTimeout(() => ratingSaved.classList.add("hidden"), 2500);
      }
    });
  });

  starButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      selectedSatisfaction = Number(btn.dataset.score || 5);
      starButtons.forEach((b) => b.classList.toggle("active", b === btn));
      window.HugoMedia.sendJson({
        type: "tablet_input",
        payload: {
          satisfaction_rating: selectedSatisfaction,
          text: `My care satisfaction rating is ${selectedSatisfaction} out of 5.`,
        },
      });
      if (ratingSaved) {
        ratingSaved.classList.remove("hidden");
        setTimeout(() => ratingSaved.classList.add("hidden"), 2500);
      }
    });
  });

  if (btnExitGate) {
    btnExitGate.addEventListener("click", () => {
      window.HugoMedia.sendJson({
        type: "tablet_input",
        payload: {
          confirm_exit_gate: true,
          text: "I am satisfied with my care",
        },
      });
    });
  }

  window.HugoMedia.onMessage(handleServerMessage);
  window.HugoMedia.connect();
})();
