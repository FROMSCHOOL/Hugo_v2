/**
 * Main Baymax tablet UI controller: state rendering, results/training, lollipop mode, and ratings.
 */
(function () {
  const uiStateLabel = document.getElementById("ui-state-label");
  const activeUserLabel = document.getElementById("active-user-label");
  const spokenCaption = document.getElementById("spoken-caption");
  const resultsSummary = document.getElementById("results-summary");
  const trainingSteps = document.getElementById("training-steps");
  const lollipopCard = document.getElementById("lollipop-card");
  const onboardingCard = document.getElementById("onboarding-card");
  const onboardingForm = document.getElementById("onboarding-form");
  const onboardingName = document.getElementById("onboarding-name");

  const speechForm = document.getElementById("speech-form");
  const speechInput = document.getElementById("speech-input");
  const btnDistress = document.getElementById("btn-distress");
  const btnEnableIO = document.getElementById("btn-enable-io");
  const btnAcceptLollipop = document.getElementById("btn-accept-lollipop");

  const painSlider = document.getElementById("pain-slider");
  const painVal = document.getElementById("pain-val");
  const starButtons = document.querySelectorAll("#satisfaction-stars button");
  const btnSubmitRating = document.getElementById("btn-submit-rating");
  const btnExitGate = document.getElementById("btn-exit-gate");

  let selectedSatisfaction = 5;

  function setUIStatus(status) {
    const label = String(status || "IDLE").toUpperCase();
    if (uiStateLabel) uiStateLabel.textContent = label;
    if (onboardingCard) onboardingCard.classList.toggle("hidden", label !== "ONBOARDING");
    if (window.BaymaxOrb) window.BaymaxOrb.setState(label);
  }

  function renderTrainingSteps(steps) {
    if (!trainingSteps) return;
    trainingSteps.innerHTML = "";
    if (!Array.isArray(steps) || steps.length === 0) {
      const li = document.createElement("li");
      li.className = "muted";
      li.textContent = "Guidance steps will appear here during your check-in.";
      trainingSteps.appendChild(li);
      return;
    }
    steps.forEach((step) => {
      const li = document.createElement("li");
      li.textContent = step;
      trainingSteps.appendChild(li);
    });
  }

  function handleServerMessage(msg) {
    if (msg.active_user !== undefined && activeUserLabel) {
      activeUserLabel.textContent = msg.active_user
        ? `Caring for: ${msg.active_user}`
        : "Guest / Standby";
    }

    if (msg.type === "ui_state") {
      setUIStatus(msg.ui_status);
      if (msg.prompt && spokenCaption) {
        spokenCaption.textContent = msg.prompt;
      }
      return;
    }

    if (msg.type === "speak") {
      setUIStatus(msg.ui_status || "SPEAKING");
      if (spokenCaption && msg.spoken_text) {
        spokenCaption.textContent = msg.spoken_text;
      }
      if (resultsSummary && msg.results_summary) {
        resultsSummary.textContent = msg.results_summary;
        resultsSummary.classList.remove("muted");
      }
      if (msg.training_or_care_steps) {
        renderTrainingSteps(msg.training_or_care_steps);
      }
      if (lollipopCard) {
        lollipopCard.classList.toggle("hidden", !msg.offer_lollipop);
      }

      window.BaymaxMedia.playSpeechAudio(
        msg.audio_wav_b64,
        msg.lipsync_frames,
        () => setUIStatus(msg.post_ui_status || "LISTENING")
      );
      return;
    }

    if (msg.type === "session_closed") {
      setUIStatus("IDLE");
      if (lollipopCard) lollipopCard.classList.add("hidden");
      if (resultsSummary) {
        resultsSummary.textContent = "Session saved. Standing by for your next check-in.";
        resultsSummary.classList.add("muted");
      }
      renderTrainingSteps([]);
    }
  }

  // Wire UI interactions
  if (speechForm && speechInput) {
    speechForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const text = speechInput.value.trim();
      if (!text) return;
      window.BaymaxMedia.sendJson({ type: "user_speech", text });
      speechInput.value = "";
    });
  }

  if (onboardingForm && onboardingName) {
    onboardingForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const name = onboardingName.value.trim();
      if (!name) return;
      window.BaymaxMedia.sendJson({ type: "user_speech", text: `My name is ${name}` });
      onboardingName.value = "";
    });
  }

  if (btnDistress) {
    btnDistress.addEventListener("click", () => {
      window.BaymaxMedia.sendJson({
        type: "audio_chunk",
        transcript: "Ow! That hurts!",
        distress_hint: true,
      });
    });
  }

  if (btnEnableIO) {
    btnEnableIO.addEventListener("click", async () => {
      try {
        await window.BaymaxMedia.enableCameraAndMic();
        btnEnableIO.textContent = "Cam & Mic Active";
        btnEnableIO.disabled = true;
      } catch (err) {
        alert("Could not access camera/microphone: " + err.message);
      }
    });
  }

  if (btnAcceptLollipop) {
    btnAcceptLollipop.addEventListener("click", () => {
      window.BaymaxMedia.sendJson({
        type: "tablet_input",
        payload: { lollipop_accepted: true, text: "Thank you for the lollipop." },
      });
    });
  }

  if (painSlider && painVal) {
    painSlider.addEventListener("input", () => {
      painVal.textContent = painSlider.value;
    });
  }

  starButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      selectedSatisfaction = Number(btn.dataset.score || 5);
      starButtons.forEach((b) => b.classList.toggle("active", b === btn));
    });
  });

  if (btnSubmitRating) {
    btnSubmitRating.addEventListener("click", () => {
      const pain = painSlider ? Number(painSlider.value) : 3;
      window.BaymaxMedia.sendJson({
        type: "tablet_input",
        payload: {
          pain_rating: pain,
          satisfaction_rating: selectedSatisfaction,
          text: `My pain rating is ${pain} out of 10.`,
        },
      });
    });
  }

  if (btnExitGate) {
    btnExitGate.addEventListener("click", () => {
      window.BaymaxMedia.sendJson({
        type: "tablet_input",
        payload: {
          confirm_exit_gate: true,
          text: "I am satisfied with my care",
        },
      });
    });
  }

  window.BaymaxMedia.onMessage(handleServerMessage);
  window.BaymaxMedia.connect();
})();
