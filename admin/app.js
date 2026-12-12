/**
 * Hugo Central Brain — Vercel-style Admin Dashboard Controller
 * Connects to /ws/admin for live terminal logs, < > inside-work AI traces,
 * SQLite memory inspection, simulators, and Chatterbox-Turbo audio preview.
 */
(function () {
  const wsDot = document.getElementById("ws-dot");
  const wsText = document.getElementById("ws-text");
  const ttsPill = document.getElementById("tts-pill");

  const kpiState = document.getElementById("kpi-state");
  const kpiUser = document.getElementById("kpi-user");
  const kpiMode = document.getElementById("kpi-mode");
  const kpiQueue = document.getElementById("kpi-queue");
  const kpiSerial = document.getElementById("kpi-serial");
  const kpiSensors = document.getElementById("kpi-sensors");
  const pillClients = document.getElementById("pill-clients");

  const feed = document.getElementById("conversation-feed");
  const terminalLogs = document.getElementById("terminal-logs");
  const serialTx = document.getElementById("serial-tx");
  const serialRx = document.getElementById("serial-rx");
  const memoryView = document.getElementById("memory-view");

  const chatForm = document.getElementById("admin-chat-form");
  const chatInput = document.getElementById("admin-chat-input");
  const btnAdminMic = document.getElementById("btn-admin-mic");
  const adminInterim = document.getElementById("admin-interim");

  const pipeAiStatus = document.getElementById("pipe-ai-status");
  const pipeAiBody = document.getElementById("pipe-ai-body");
  const pipeAiDetail = document.getElementById("pipe-ai-detail");
  const pipeSurfStatus = document.getElementById("pipe-surf-status");
  const pipeSurfBody = document.getElementById("pipe-surf-body");
  const pipeSurfDetail = document.getElementById("pipe-surf-detail");
  const pipeTtsStatus = document.getElementById("pipe-tts-status");
  const pipeTtsBody = document.getElementById("pipe-tts-body");
  const pipeTtsDetail = document.getElementById("pipe-tts-detail");

  let ws = null;
  let currentDbTab = "users";
  let lastSnapshot = null;
  let pendingTrace = null;
  let currentAdminAudio = null;
  let adminAudioQueue = [];
  let adminStreamEnded = true;
  let adminVoiceMode = "auto"; // "auto" (only plays if tablet_clients === 0), "on", "off"
  const btnAdminVoice = document.getElementById("btn-admin-voice");

  function appendLogLine(line) {
    if (!terminalLogs) return;
    terminalLogs.textContent += (terminalLogs.textContent ? "\n" : "") + line;
    terminalLogs.scrollTop = terminalLogs.scrollHeight;
  }

  const openTabletLink = document.getElementById("open-tablet-link");
  if (openTabletLink) {
    openTabletLink.href = `${window.location.protocol}//${window.location.hostname}:8000/tablet`;
  }

  function stripTtsTags(txt) {
    return String(txt || "")
      .replace(/\[(?:chuckle|sigh|laugh|gasp|cough|groan|sniff|shush|clear throat)\]/gi, "")
      .replace(/\s+/g, " ")
      .trim();
  }

  function formatLogTs(entry) {
    const raw = entry?.ts ?? entry?.timestamp;
    const num = Number(raw);
    if (!Number.isFinite(num) || num <= 0) return new Date().toLocaleTimeString();
    return new Date(num > 1e12 ? num : num * 1000).toLocaleTimeString();
  }

  function appendMsgCard(role, text, traceObj, audioB64) {
    if (!feed) return;
    const card = document.createElement("div");
    card.className = `msg-card ${role}`;

    const meta = document.createElement("div");
    meta.className = "msg-meta";

    const roleSpan = document.createElement("span");
    roleSpan.className = "msg-role";
    roleSpan.textContent = role === "user" ? "User / Admin" : "Hugo Brain";

    const actions = document.createElement("div");
    actions.className = "msg-actions";

    const tsSpan = document.createElement("span");
    tsSpan.textContent = new Date().toLocaleTimeString();
    actions.appendChild(tsSpan);

    if (audioB64) {
      const playBtn = document.createElement("button");
      playBtn.type = "button";
      playBtn.className = "trace-toggle";
      playBtn.textContent = "▶ Voice";
      playBtn.onclick = () => {
        const audio = new Audio(`data:audio/wav;base64,${audioB64}`);
        audio.play().catch(() => {});
      };
      actions.appendChild(playBtn);
    }

    let drawer = null;
    if (traceObj) {
      const toggleBtn = document.createElement("button");
      toggleBtn.type = "button";
      toggleBtn.className = "trace-toggle";
      toggleBtn.textContent = "▸ Inside Process";
      drawer = document.createElement("div");
      drawer.className = "trace-drawer";

      const addBlock = (title, content) => {
        if (!content) return;
        const blk = document.createElement("div");
        blk.className = "trace-block";
        const t = document.createElement("div");
        t.className = "trace-block-title";
        t.textContent = title;
        const b = document.createElement("div");
        b.textContent = typeof content === "string" ? content : JSON.stringify(content, null, 2);
        blk.appendChild(t);
        blk.appendChild(b);
        drawer.appendChild(blk);
      };

      addBlock("FSM & Hardware Dispatch", {
        ui_state: traceObj.ui_state,
        care_mode: traceObj.care_mode,
        eye_expression: traceObj.eye_expression,
        arm_gesture: traceObj.arm_gesture,
        offer_lollipop: traceObj.offer_lollipop,
      });
      if (traceObj.search_context) {
        addBlock("WebSurfer Lookup Result", traceObj.search_context);
      }
      if (traceObj.reasoning_text) {
        addBlock("AI Internal Reasoning", traceObj.reasoning_text);
      }
      if (traceObj.raw_response) {
        addBlock("Hack Club AI Raw Output", traceObj.raw_response);
      }
      if (traceObj.tts) {
        addBlock("Chatterbox-Turbo 350M (male.wav) + 40ms Lip-Sync", traceObj.tts);
      }

      toggleBtn.onclick = () => {
        const open = drawer.classList.toggle("open");
        toggleBtn.textContent = open ? "▾ Inside Process" : "▸ Inside Process";
      };
      actions.appendChild(toggleBtn);
    }

    meta.appendChild(roleSpan);
    meta.appendChild(actions);

    const body = document.createElement("div");
    body.textContent = role === "user" ? text : stripTtsTags(text);

    card.appendChild(meta);
    card.appendChild(body);
    if (drawer) card.appendChild(drawer);
    feed.appendChild(card);
    feed.scrollTop = feed.scrollHeight;
  }

  function renderMemoryTab() {
    if (!memoryView || !lastSnapshot) return;
    memoryView.innerHTML = "";
    let rows = [];
    if (currentDbTab === "users") rows = lastSnapshot.users || [];
    else if (currentDbTab === "sessions") rows = lastSnapshot.sessions || [];
    else if (currentDbTab === "sensors") rows = lastSnapshot.sensor_logs || [];
    else if (currentDbTab === "traces") rows = (lastSnapshot.traces || []).slice().reverse();

    if (rows.length === 0) {
      memoryView.innerHTML = '<div class="mem-row">No records yet.</div>';
      return;
    }
    rows.forEach((row) => {
      const div = document.createElement("div");
      div.className = "mem-row";
      div.textContent = JSON.stringify(row, null, 2);
      memoryView.appendChild(div);
    });
  }

  function applySnapshot(s) {
    lastSnapshot = s;
    if (kpiState) kpiState.textContent = s.ui_status || "IDLE";
    if (kpiUser) kpiUser.textContent = s.active_user || "None";
    if (kpiMode) kpiMode.textContent = s.care_mode || "NONE";
    if (kpiQueue) kpiQueue.textContent = String(s.queue_depth ?? 0);

    if (ttsPill) {
      const ready = s.tts_backend === "mock" || s.tts_ready;
      ttsPill.textContent = s.tts_backend === "mock" ? "TTS: mock" : ready ? "TTS: Chatterbox-Turbo Ready" : "TTS: Preloading 350M…";
      ttsPill.classList.toggle("ready", Boolean(ready));
      if (pipeTtsStatus && pipeTtsStatus.textContent === "Preloading…" && ready) {
        pipeTtsStatus.textContent = "Ready";
        pipeTtsStatus.className = "pipe-status ok";
        if (pipeTtsBody) pipeTtsBody.textContent = "Chatterbox-Turbo (350M) loaded on CUDA.";
      }
    }

    const t = s.telemetry || {};
    if (kpiSerial) kpiSerial.textContent = `${t.serial_status || "mock"} · ${t.arm_pose || "REST"}`;
    if (kpiSensors) {
      const d = t.distance_cm != null ? Math.round(t.distance_cm) : "--";
      const temp = t.temp_c != null ? Number(t.temp_c).toFixed(1) : "--";
      const h = t.humidity_pct != null ? Math.round(t.humidity_pct) : "--";
      kpiSensors.textContent = `${d}cm · ${temp}°C · ${h}%`;
    }
    if (pillClients) pillClients.textContent = `Tablet: ${s.tablet_clients ?? 0} · Admin: ${s.admin_clients ?? 1}`;

    if (serialTx && Array.isArray(s.serial_tx)) {
      serialTx.textContent = s.serial_tx.join("\n");
      serialTx.scrollTop = serialTx.scrollHeight;
    }
    if (serialRx && Array.isArray(s.serial_rx)) {
      serialRx.textContent = s.serial_rx.join("\n");
      serialRx.scrollTop = serialRx.scrollHeight;
    }
    if (terminalLogs && Array.isArray(s.logs) && !terminalLogs.textContent) {
      terminalLogs.textContent = s.logs
        .map((l) => `[${formatLogTs(l)}] ${l.level} ${l.logger}: ${l.message}`)
        .join("\n");
      terminalLogs.scrollTop = terminalLogs.scrollHeight;
    }
    renderMemoryTab();
  }

  async function refreshOverview() {
    try {
      const resp = await fetch("/api/admin/overview");
      if (resp.ok) applySnapshot(await resp.json());
    } catch (err) {}
  }

  function connect() {
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    ws = new WebSocket(`${proto}//${location.host}/ws/admin`);
    ws.onopen = () => {
      if (wsDot) wsDot.classList.add("ok");
      if (wsText) wsText.textContent = "Live";
    };
    ws.onclose = () => {
      if (wsDot) wsDot.classList.remove("ok");
      if (wsText) wsText.textContent = "Reconnecting";
      setTimeout(connect, 1500);
    };
    ws.onmessage = (evt) => {
      const msg = JSON.parse(evt.data);
      if (msg.type === "admin_snapshot") {
        applySnapshot(msg.data);
      } else if (msg.type === "log_line") {
        const l = msg.entry;
        appendLogLine(`[${formatLogTs(l)}] ${l.level} ${l.logger}: ${l.message}`);
      } else if (msg.type === "admin_event") {
        appendLogLine(`[BUS] ${msg.event} prio=${msg.priority ?? "-"} ${JSON.stringify(msg.payload || {})}`);
        refreshOverview();
      } else if (msg.type === "admin_pipeline") {
        const st = msg.status || "";
        const busy = st.includes("…") || st.includes("...");
        if (msg.stage === "ai") {
          if (pipeAiStatus) {
            pipeAiStatus.textContent = st;
            pipeAiStatus.className = `pipe-status ${busy ? "busy" : "ok"}`;
          }
          if (pipeAiBody) {
            pipeAiBody.textContent = msg.response
              ? `REQ: ${msg.request}\nRES: ${msg.response}`
              : `REQ: ${msg.request}`;
          }
        } else if (msg.stage === "surfing") {
          if (pipeSurfStatus) {
            pipeSurfStatus.textContent = st;
            pipeSurfStatus.className = `pipe-status ${busy ? "busy" : "ok"}`;
          }
          if (pipeSurfBody) pipeSurfBody.textContent = msg.detail || "";
        } else if (msg.stage === "tts") {
          if (pipeTtsStatus) {
            pipeTtsStatus.textContent = st;
            pipeTtsStatus.className = `pipe-status ${busy ? "busy" : "ok"}`;
          }
          if (pipeTtsBody) pipeTtsBody.textContent = msg.detail || "";
        }
      } else if (msg.type === "admin_trace") {
        const tr = msg.trace;
        if (tr.kind === "AI_REASONING") {
          pendingTrace = tr;
          if (pipeAiDetail) {
            pipeAiDetail.textContent = JSON.stringify(
              {
                user: tr.user,
                ui_state: tr.ui_state,
                care_mode: tr.care_mode,
                prompt: tr.prompt,
                reasoning_text: tr.reasoning_text || "(none)",
                raw_response: tr.raw_response,
                arm_gesture: tr.arm_gesture,
                eye_expression: tr.eye_expression,
              },
              null,
              2
            );
          }
          if (pipeSurfDetail && tr.search_context) {
            pipeSurfDetail.textContent = `QUERY: ${tr.prompt}\n\nRESULT:\n${tr.search_context}`;
          }
        } else if (tr.kind === "TTS_AND_LIPSYNC") {
          if (pendingTrace) pendingTrace.tts = tr;
          if (pipeTtsDetail) {
            pipeTtsDetail.textContent = JSON.stringify(tr, null, 2);
          }
        }
      } else if (msg.type === "ui_state") {
        if (kpiState && msg.ui_status) kpiState.textContent = msg.ui_status;
      } else if (msg.type === "speak") {
        appendMsgCard("hugo", msg.spoken_text || "", pendingTrace, msg.audio_wav_b64 || null);
        pendingTrace = null;
        if (msg.audio_wav_b64) {
          playAdminAudio(msg.audio_wav_b64, msg.is_final_chunk !== false);
        }
        refreshOverview();
      } else if (msg.type === "speak_chunk") {
        if (msg.audio_wav_b64) {
          enqueueAdminAudioChunk(msg.audio_wav_b64, Boolean(msg.is_final_chunk));
        }
      } else if (msg.type === "session_closed") {
        appendLogLine("[SESSION] Closed via 'I am satisfied with my care'.");
        refreshOverview();
      }
    };
  }

  // Arrow (▸ / ▾) toggles on Pipeline Cards
  document.querySelectorAll(".arrow-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = document.getElementById(btn.dataset.target);
      if (!target) return;
      const hidden = target.classList.toggle("hidden");
      btn.textContent = hidden ? "▸" : "▾";
    });
  });

  // Tabs
  document.querySelectorAll("#right-tabs .tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#right-tabs .tab").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      const target = document.getElementById(btn.dataset.panel);
      if (target) target.classList.add("active");
    });
  });

  document.querySelectorAll("#db-tabs .sub-tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#db-tabs .sub-tab").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      currentDbTab = btn.dataset.tab;
      renderMemoryTab();
    });
  });

  // Chat & Commands
  if (chatForm && chatInput) {
    chatForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const text = chatInput.value.trim();
      if (!text || !ws) return;
      appendMsgCard("user", text, null, null);
      ws.send(JSON.stringify({ type: "user_speech", text }));
      chatInput.value = "";
    });
  }

  document.getElementById("btn-sim-ow")?.addEventListener("click", () => {
    appendMsgCard("user", "Ow! (Distress Signal)", null, null);
    fetch("/api/admin/simulate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "distress", value: "Ow!" }),
    });
  });

  document.getElementById("btn-sim-exit")?.addEventListener("click", () => {
    appendMsgCard("user", "I am satisfied with my care", null, null);
    fetch("/api/admin/simulate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "exit_confirm" }),
    });
  });

  document.querySelectorAll(".btn-sim").forEach((btn) => {
    btn.addEventListener("click", () => {
      const sim = btn.dataset.sim;
      const arm = btn.dataset.arm;
      if (sim === "proximity") {
        fetch("/api/admin/simulate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action: "proximity", value: 55 }) });
      } else if (sim === "sensor_tick_ok") {
        fetch("/api/admin/simulate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action: "sensor_tick", value: { temp_c: 24.0, humidity_pct: 52.0 } }) });
      } else if (sim === "sensor_tick_hot") {
        fetch("/api/admin/simulate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action: "sensor_tick", value: { temp_c: 36.5, humidity_pct: 52.0 } }) });
      } else if (arm) {
        fetch("/api/admin/simulate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action: "arm", value: arm }) });
      }
      setTimeout(refreshOverview, 300);
    });
  });

  document.getElementById("btn-refresh")?.addEventListener("click", refreshOverview);
  document.getElementById("btn-reset-session")?.addEventListener("click", () => fetch("/api/admin/reset-session", { method: "POST" }).then(refreshOverview));
  document.getElementById("btn-interrupt")?.addEventListener("click", () => fetch("/api/admin/interrupt", { method: "POST" }));
  document.getElementById("btn-reconnect-serial")?.addEventListener("click", () => fetch("/api/admin/serial/reconnect", { method: "POST" }).then(refreshOverview));
  document.getElementById("btn-clear-logs")?.addEventListener("click", () => { if (terminalLogs) terminalLogs.textContent = ""; });

  // --- Hands-Free Live Mic & Auto-Play Audio in Admin Dashboard ---
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition || null;
  let recognition = null;
  let shouldListen = false;
  let isSpeaking = false;
  let userPausedMic = false;
  let restartTimer = null;
  let interimTimer = null;
  let pendingInterim = "";

  function submitSpokenText(text) {
    const cleaned = String(text || "").trim();
    if (!cleaned || !ws || ws.readyState !== WebSocket.OPEN) return;
    appendMsgCard("user", cleaned, null, null);
    ws.send(JSON.stringify({ type: "user_speech", text: cleaned }));
  }

  function commitInterimNow() {
    if (interimTimer) { clearTimeout(interimTimer); interimTimer = null; }
    const txt = pendingInterim.trim();
    if (!txt) return;
    pendingInterim = "";
    if (adminInterim) adminInterim.classList.add("hidden");
    submitSpokenText(txt);
  }

  function scheduleRecRestart() {
    if (restartTimer) clearTimeout(restartTimer);
    if (!shouldListen || isSpeaking || !recognition) return;
    restartTimer = setTimeout(() => {
      if (!shouldListen || isSpeaking || !recognition) return;
      try { recognition.start(); } catch (err) {}
    }, 220);
  }

  function ensureAdminRecognition() {
    if (!SpeechRecognition) return null;
    if (recognition) return recognition;
    recognition = new SpeechRecognition();
    recognition.continuous = true;
    recognition.interimResults = true;
    recognition.lang = "en-US";
    recognition.onresult = (event) => {
      if (isSpeaking) return;
      let interim = "";
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const res = event.results[i];
        const t = (res[0] && res[0].transcript ? res[0].transcript : "").trim();
        if (!t) continue;
        if (res.isFinal) {
          if (interimTimer) { clearTimeout(interimTimer); interimTimer = null; }
          pendingInterim = "";
          if (adminInterim) adminInterim.classList.add("hidden");
          submitSpokenText(t);
        } else {
          interim += (interim ? " " : "") + t;
        }
      }
      if (interim) {
        pendingInterim = interim;
        if (adminInterim) {
          adminInterim.textContent = `Hearing: "${interim}"`;
          adminInterim.classList.remove("hidden");
        }
        if (interimTimer) clearTimeout(interimTimer);
        interimTimer = setTimeout(commitInterimNow, 1600);
      }
    };
    recognition.onerror = (ev) => {
      if (ev.error === "not-allowed" || ev.error === "service-not-allowed") {
        shouldListen = false;
        if (btnAdminMic) {
          btnAdminMic.classList.remove("listening");
          btnAdminMic.textContent = "🎙️ Allow Mic";
        }
      }
    };
    recognition.onend = () => {
      if (pendingInterim.trim() && !isSpeaking) commitInterimNow();
      if (shouldListen && !isSpeaking) scheduleRecRestart();
    };
    return recognition;
  }

  function startAdminMic() {
    const rec = ensureAdminRecognition();
    if (!rec) {
      if (btnAdminMic) { btnAdminMic.disabled = true; btnAdminMic.textContent = "No Web Speech"; }
      return;
    }
    shouldListen = true;
    if (btnAdminMic) {
      btnAdminMic.classList.add("listening");
      btnAdminMic.textContent = "🟢 Live Mic";
    }
    if (!isSpeaking) {
      try { rec.start(); } catch (err) {}
    }
  }

  function stopAdminMic() {
    shouldListen = false;
    if (restartTimer) clearTimeout(restartTimer);
    if (interimTimer) clearTimeout(interimTimer);
    pendingInterim = "";
    if (recognition) { try { recognition.stop(); } catch (err) {} }
    if (btnAdminMic) {
      btnAdminMic.classList.remove("listening");
      btnAdminMic.textContent = "🎙️ Mic Paused";
    }
  }

  function _playNextAdminAudio() {
    if (currentAdminAudio || adminAudioQueue.length === 0) return;
    const item = adminAudioQueue.shift();
    if (!item || !item.audioB64) return;
    isSpeaking = true;
    if (recognition) { try { recognition.stop(); } catch (err) {} }
    const audio = new Audio(`data:audio/wav;base64,${item.audioB64}`);
    currentAdminAudio = audio;
    const finish = () => {
      if (currentAdminAudio === audio) currentAdminAudio = null;
      if (adminAudioQueue.length > 0) {
        _playNextAdminAudio();
      } else if (item.isFinal || adminStreamEnded) {
        setTimeout(() => {
          isSpeaking = false;
          if (shouldListen) scheduleRecRestart();
        }, 280);
      }
    };
    audio.addEventListener("ended", finish);
    audio.play().catch(finish);
  }

  function playAdminAudio(audioB64, isFinal = true) {
    if (adminVoiceMode === "off") return;
    const tabletCount = Number(lastSnapshot?.tablet_clients || 0);
    if (adminVoiceMode === "auto" && tabletCount > 0) {
      // /tablet is open and playing audio; avoid playing twice at the same time
      return;
    }
    adminAudioQueue = [];
    if (currentAdminAudio) {
      try {
        currentAdminAudio.pause();
        currentAdminAudio.currentTime = 0;
      } catch (err) {}
      currentAdminAudio = null;
    }
    adminStreamEnded = Boolean(isFinal);
    adminAudioQueue.push({ audioB64, isFinal: Boolean(isFinal) });
    _playNextAdminAudio();
  }

  function enqueueAdminAudioChunk(audioB64, isFinal = true) {
    if (adminVoiceMode === "off") return;
    const tabletCount = Number(lastSnapshot?.tablet_clients || 0);
    if (adminVoiceMode === "auto" && tabletCount > 0) return;
    if (isFinal) adminStreamEnded = true;
    adminAudioQueue.push({ audioB64, isFinal: Boolean(isFinal) });
    _playNextAdminAudio();
  }

  if (btnAdminVoice) {
    btnAdminVoice.addEventListener("click", () => {
      if (adminVoiceMode === "auto") adminVoiceMode = "off";
      else if (adminVoiceMode === "off") adminVoiceMode = "on";
      else adminVoiceMode = "auto";
      const label = adminVoiceMode === "auto" ? "🔊 Admin Voice: Auto" : adminVoiceMode === "on" ? "🔊 Admin Voice: On" : "🔇 Admin Voice: Off";
      btnAdminVoice.textContent = label;
    });
  }

  if (btnAdminMic) {
    btnAdminMic.textContent = "🎙️ Mic Off";
    btnAdminMic.addEventListener("click", () => {
      if (shouldListen) {
        userPausedMic = true;
        stopAdminMic();
      } else {
        userPausedMic = false;
        startAdminMic();
      }
    });
  }

  function updateDriveLabel(drive) {
    const el = document.getElementById("drive-status");
    if (!el || !drive) return;
    const camTxt = drive.person_detected ? `Person dx=${drive.person_dx}` : (drive.cam_obstacle_center ? "Obstacle" : "Clear");
    el.textContent = `Drive: ${drive.mode} · ${drive.cmd}(${drive.speed}) · L=${drive.left_cm}cm R=${drive.right_cm}cm · Cam=${camTxt} [${drive.reason}]`;
  }

  document.querySelectorAll(".drive-mode").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const mode = btn.getAttribute("data-mode");
      const res = await fetch("/api/admin/drive", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode }),
      });
      const data = await res.json();
      updateDriveLabel(data.drive);
    });
  });

  document.querySelectorAll(".drive-cmd").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const cmd = btn.getAttribute("data-cmd");
      const res = await fetch("/api/admin/drive", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode: "MANUAL", cmd, speed: 165 }),
      });
      const data = await res.json();
      updateDriveLabel(data.drive);
    });
  });

  connect();
  setInterval(refreshOverview, 5000);
})();
