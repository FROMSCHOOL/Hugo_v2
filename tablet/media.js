/**
 * Tablet WebSocket client, camera/mic streamer, Web Speech API (Hands-Free Live Mode),
 * and synchronized WAV audio player with barge-in support.
 */
(function () {
  const connStatus = document.getElementById("conn-status");
  const cameraVideo = document.getElementById("tablet-camera");

  let ws = null;
  let reconnectDelay = 1000;
  let audioCtx = null;
  let audioUnlocked = false;
  let muted = false;
  let mediaStream = null;
  let mediaStreamPromise = null;
  let camInterval = null;
  let micMeterRaf = null;
  let lipsyncTimers = [];
  let currentAudio = null;
  let currentUtterance = null;
  let currentAudioUrl = null;
  let currentOnFinished = null;
  let audioQueue = [];
  let streamEnded = true;
  let activeSpeechId = null;
  let messageHandler = null;
  let audioBlockedHandler = null;

  function setConnected(ok) {
    if (!connStatus) return;
    connStatus.textContent = ok ? "Connected" : "Reconnecting…";
    connStatus.classList.toggle("connected", ok);
  }

  function unlockAudio(fromGesture = false) {
    try {
      audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
      if (audioCtx.state === "suspended") {
        audioCtx.resume().catch(() => {});
      }
      if (fromGesture || audioCtx.state === "running") {
        audioUnlocked = true;
      }
      if (fromGesture && currentAudio && currentAudio.paused) {
        currentAudio.play().catch(() => {});
      }
    } catch (err) {
      // Ignore if AudioContext is unavailable
    }
  }

  function connect() {
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    ws = new WebSocket(`${proto}//${location.host}/ws/tablet`);

    ws.addEventListener("open", () => {
      reconnectDelay = 1000;
      setConnected(true);
    });
    ws.addEventListener("close", () => {
      setConnected(false);
      setTimeout(connect, reconnectDelay);
      reconnectDelay = Math.min(6000, Math.round(reconnectDelay * 1.5));
    });
    ws.addEventListener("message", (evt) => {
      try {
        const data = JSON.parse(evt.data);
        if (messageHandler) messageHandler(data);
      } catch (err) {
        console.error("Invalid WS message:", err);
      }
    });
  }

  function sendJson(obj) {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify(obj));
      return true;
    }
    return false;
  }

  function startMicVisualizer(stream) {
    try {
      unlockAudio();
      if (!audioCtx) return;
      const source = audioCtx.createMediaStreamSource(stream);
      const analyser = audioCtx.createAnalyser();
      analyser.fftSize = 256;
      source.connect(analyser);
      const data = new Uint8Array(analyser.frequencyBinCount);

      const tick = () => {
        if (!isSpeaking && shouldListen && window.HugoOrb) {
          analyser.getByteTimeDomainData(data);
          let sum = 0;
          for (let i = 0; i < data.length; i++) {
            const v = (data[i] - 128) / 128;
            sum += v * v;
          }
          const rms = Math.sqrt(sum / data.length);
          window.HugoOrb.setVocalAmplitude(Math.min(1, rms * 3.5));
        }
        micMeterRaf = requestAnimationFrame(tick);
      };
      if (!micMeterRaf) micMeterRaf = requestAnimationFrame(tick);
    } catch (err) {
      // Ignore visualizer errors
    }
  }

  async function enableCameraAndMic() {
    unlockAudio(false);
    if (mediaStream) return mediaStream;
    if (mediaStreamPromise) return mediaStreamPromise;
    mediaStreamPromise = (async () => {
      try {
        mediaStream = await navigator.mediaDevices.getUserMedia({
          video: { width: 320, height: 240, facingMode: "user" },
          audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
        });
      } catch (err) {
        // Fallback to audio-only if camera is unavailable
        mediaStream = await navigator.mediaDevices.getUserMedia({
          audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
        });
      }
      if (cameraVideo) {
        cameraVideo.srcObject = mediaStream;
      }
      startMicVisualizer(mediaStream);
      if (shouldListen) {
        ensureOfflineVadPipeline();
      }
      return mediaStream;
    })();
    try {
      await mediaStreamPromise;
    } finally {
      mediaStreamPromise = null;
    }

    // Stream camera snapshots every 2s for person recognition
    const offscreen = document.createElement("canvas");
    offscreen.width = 320;
    offscreen.height = 240;
    const octx = offscreen.getContext("2d");

    camInterval = setInterval(() => {
      if (!cameraVideo || cameraVideo.readyState < 2) return;
      octx.drawImage(cameraVideo, 0, 0, offscreen.width, offscreen.height);
      const dataUrl = offscreen.toDataURL("image/jpeg", 0.6);
      const b64 = dataUrl.split(",")[1] || "";
      sendJson({ type: "camera_frame", frame_b64: b64 });
    }, 2000);
  }

  // --- 100% Offline Speech Recognition (Web Audio VAD -> 16kHz WAV -> faster-whisper) ---
  let shouldListen = false;
  let isSpeaking = false;
  let isAwaitingReply = false;
  let awaitingReplyTimer = null;
  let vadProcessor = null;
  let vadSource = null;
  let vadZeroGain = null;
  let vadRecording = false;
  let vadChunks = [];
  let vadPreRoll = [];
  let vadLastVoiceMs = 0;
  let vadSpeechStartMs = 0;
  let listenCallbacks = {
    onInterim: null,
    onFinal: null,
    onStatusChange: null,
    onHearing: null,
  };

  function notifyListenStatus(active, errorMsg) {
    if (listenCallbacks.onStatusChange) {
      listenCallbacks.onStatusChange(active, errorMsg || null);
    }
  }

  function encodeWav16k(floatChunks, inputRate) {
    let totalLen = 0;
    for (let i = 0; i < floatChunks.length; i++) totalLen += floatChunks[i].length;
    const merged = new Float32Array(totalLen);
    let offset = 0;
    for (let i = 0; i < floatChunks.length; i++) {
      merged.set(floatChunks[i], offset);
      offset += floatChunks[i].length;
    }

    const targetRate = 16000;
    let resampled = merged;
    if (inputRate !== targetRate && merged.length > 0) {
      const outLen = Math.max(1, Math.round((merged.length * targetRate) / inputRate));
      resampled = new Float32Array(outLen);
      const ratio = (merged.length - 1) / Math.max(1, outLen - 1);
      for (let i = 0; i < outLen; i++) {
        const pos = i * ratio;
        const idx = Math.floor(pos);
        const frac = pos - idx;
        const s0 = merged[idx] || 0;
        const s1 = merged[Math.min(merged.length - 1, idx + 1)] || s0;
        resampled[i] = s0 + (s1 - s0) * frac;
      }
    }

    const buffer = new ArrayBuffer(44 + resampled.length * 2);
    const view = new DataView(buffer);
    const writeStr = (off, str) => {
      for (let i = 0; i < str.length; i++) view.setUint8(off + i, str.charCodeAt(i));
    };
    writeStr(0, "RIFF");
    view.setUint32(4, 36 + resampled.length * 2, true);
    writeStr(8, "WAVE");
    writeStr(12, "fmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true); // PCM
    view.setUint16(22, 1, true); // Mono
    view.setUint32(24, targetRate, true);
    view.setUint32(28, targetRate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    writeStr(36, "data");
    view.setUint32(40, resampled.length * 2, true);

    let byteOff = 44;
    for (let i = 0; i < resampled.length; i++) {
      const clamped = Math.max(-1, Math.min(1, resampled[i]));
      view.setInt16(byteOff, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true);
      byteOff += 2;
    }

    const bytes = new Uint8Array(buffer);
    let bin = "";
    const chunkSize = 0x8000;
    for (let i = 0; i < bytes.length; i += chunkSize) {
      bin += String.fromCharCode.apply(null, bytes.subarray(i, i + chunkSize));
    }
    return btoa(bin);
  }

  function setAwaitingReply(flag) {
    isAwaitingReply = Boolean(flag);
    if (awaitingReplyTimer) {
      clearTimeout(awaitingReplyTimer);
      awaitingReplyTimer = null;
    }
    if (isAwaitingReply) {
      vadRecording = false;
      vadChunks = [];
      vadPreRoll = [];
      awaitingReplyTimer = setTimeout(() => {
        isAwaitingReply = false;
        awaitingReplyTimer = null;
      }, 25000);
    }
  }

  function flushVadUtterance() {
    if (!vadRecording) return;
    vadRecording = false;
    const durationMs = performance.now() - vadSpeechStartMs;
    const chunks = vadChunks;
    vadChunks = [];
    if (durationMs < 300 || chunks.length === 0) {
      if (listenCallbacks.onHearing) listenCallbacks.onHearing(false);
      if (listenCallbacks.onInterim) listenCallbacks.onInterim("");
      return;
    }
    if (listenCallbacks.onHearing) listenCallbacks.onHearing(false);
    if (listenCallbacks.onInterim) listenCallbacks.onInterim("Transcribing…");
    const rate = audioCtx ? audioCtx.sampleRate : 48000;
    const wavB64 = encodeWav16k(chunks, rate);
    setAwaitingReply(true);
    sendJson({ type: "user_audio", audio_wav_b64: wavB64 });
  }

  function ensureOfflineVadPipeline() {
    if (vadProcessor || !mediaStream) return;
    unlockAudio(true);
    if (!audioCtx) return;

    vadSource = audioCtx.createMediaStreamSource(mediaStream);
    vadProcessor = audioCtx.createScriptProcessor(2048, 1, 1);
    vadZeroGain = audioCtx.createGain();
    vadZeroGain.gain.value = 0;

    const maxPreRollChunks = 6; // ~250ms pre-roll
    vadProcessor.onaudioprocess = (evt) => {
      if (!shouldListen || isSpeaking || isAwaitingReply) {
        vadRecording = false;
        vadChunks = [];
        return;
      }
      const input = evt.inputBuffer.getChannelData(0);
      let sum = 0;
      for (let i = 0; i < input.length; i++) sum += input[i] * input[i];
      const rms = Math.sqrt(sum / input.length);

      if (window.HugoOrb) {
        window.HugoOrb.setVocalAmplitude(Math.min(1, rms * 3.5));
      }

      const copy = new Float32Array(input.length);
      copy.set(input);
      const now = performance.now();

      if (!vadRecording) {
        vadPreRoll.push(copy);
        if (vadPreRoll.length > maxPreRollChunks) vadPreRoll.shift();
        if (rms > 0.018) {
          vadRecording = true;
          vadSpeechStartMs = now;
          vadLastVoiceMs = now;
          vadChunks = vadPreRoll.slice();
          vadPreRoll = [];
          if (listenCallbacks.onHearing) listenCallbacks.onHearing(true);
          if (listenCallbacks.onInterim) listenCallbacks.onInterim("Listening…");
        }
      } else {
        vadChunks.push(copy);
        if (rms > 0.012) {
          vadLastVoiceMs = now;
        }
        if (now - vadLastVoiceMs > 700 || now - vadSpeechStartMs > 12000) {
          flushVadUtterance();
        }
      }
    };

    vadSource.connect(vadProcessor);
    vadProcessor.connect(vadZeroGain);
    vadZeroGain.connect(audioCtx.destination);
  }

  function startListening(callbacks) {
    unlockAudio(true);
    if (callbacks) {
      listenCallbacks = Object.assign({}, listenCallbacks, callbacks);
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      notifyListenStatus(false, "Microphone API unavailable in this browser.");
      return false;
    }
    shouldListen = true;
    notifyListenStatus(true);
    if (mediaStream) {
      ensureOfflineVadPipeline();
    } else {
      enableCameraAndMic()
        .then(() => {
          if (shouldListen) ensureOfflineVadPipeline();
        })
        .catch((err) => {
          shouldListen = false;
          const msg =
            err && err.name === "NotAllowedError"
              ? "Microphone permission needed — tap to allow."
              : "Microphone unavailable — check your mic input.";
          notifyListenStatus(false, msg);
        });
    }
    return true;
  }

  function stopListening() {
    shouldListen = false;
    vadRecording = false;
    vadChunks = [];
    vadPreRoll = [];
    if (listenCallbacks.onInterim) listenCallbacks.onInterim("");
    notifyListenStatus(false);
  }

  function pauseRecognitionForSpeech() {
    setAwaitingReply(false);
    isSpeaking = true;
    vadRecording = false;
    vadChunks = [];
    vadPreRoll = [];
  }

  function resumeRecognitionAfterSpeech() {
    setTimeout(() => {
      vadRecording = false;
      vadChunks = [];
      vadPreRoll = [];
      isSpeaking = false;
      setAwaitingReply(false);
    }, 250);
  }

  function clearLipSyncTimers() {
    lipsyncTimers.forEach((id) => clearTimeout(id));
    lipsyncTimers = [];
    if (window.HugoOrb) window.HugoOrb.setVocalAmplitude(0);
  }

  function stopSpeechAudio() {
    clearLipSyncTimers();
    audioQueue = [];
    streamEnded = true;
    activeSpeechId = null;
    if (currentAudio) {
      try {
        currentAudio.pause();
        currentAudio.currentTime = 0;
      } catch (err) {
        // Ignore
      }
      currentAudio = null;
    }
    if (currentUtterance) {
      currentUtterance = null;
      if (window.speechSynthesis) window.speechSynthesis.cancel();
    }
    if (currentAudioUrl) {
      URL.revokeObjectURL(currentAudioUrl);
      currentAudioUrl = null;
    }
    const cb = currentOnFinished;
    currentOnFinished = null;
    resumeRecognitionAfterSpeech();
    if (cb) cb();
  }

  function _playNextQueuedChunk() {
    if (currentAudio || currentUtterance || audioQueue.length === 0) return;
    const item = audioQueue.shift();
    if (!item || (!item.wavB64 && !item.text)) {
      if (item && item.isFinal) {
        const cb = currentOnFinished;
        currentOnFinished = null;
        resumeRecognitionAfterSpeech();
        if (cb) cb();
      } else {
        _playNextQueuedChunk();
      }
      return;
    }

    if (item.text) {
      if (!window.speechSynthesis || !window.SpeechSynthesisUtterance) {
        if (item.isFinal) {
          const cb = currentOnFinished;
          currentOnFinished = null;
          resumeRecognitionAfterSpeech();
          if (cb) cb();
        }
        return;
      }
      clearLipSyncTimers();
      if (Array.isArray(item.lipsyncFrames)) {
        item.lipsyncFrames.forEach((frame) => {
          const id = setTimeout(() => {
            if (window.HugoOrb) window.HugoOrb.setVocalAmplitude(frame.amp);
          }, frame.t || 0);
          lipsyncTimers.push(id);
        });
      }
      const utterance = new SpeechSynthesisUtterance(item.text);
      currentUtterance = utterance;
      const finishText = () => {
        if (currentUtterance !== utterance) return;
        currentUtterance = null;
        clearLipSyncTimers();
        if (audioQueue.length > 0) {
          _playNextQueuedChunk();
        } else if (item.isFinal || streamEnded) {
          const cb = currentOnFinished;
          currentOnFinished = null;
          resumeRecognitionAfterSpeech();
          if (cb) cb();
        }
      };
      utterance.onend = finishText;
      utterance.onerror = finishText;
      window.speechSynthesis.speak(utterance);
      return;
    }

    const binStr = atob(item.wavB64);
    const bytes = new Uint8Array(binStr.length);
    for (let i = 0; i < binStr.length; i++) bytes[i] = binStr.charCodeAt(i);
    const blob = new Blob([bytes], { type: "audio/wav" });
    const url = URL.createObjectURL(blob);
    const audio = new Audio(url);
    currentAudio = audio;
    currentAudioUrl = url;

    clearLipSyncTimers();
    if (Array.isArray(item.lipsyncFrames)) {
      item.lipsyncFrames.forEach((frame) => {
        const id = setTimeout(() => {
          if (window.HugoOrb) window.HugoOrb.setVocalAmplitude(frame.amp);
        }, frame.t || 0);
        lipsyncTimers.push(id);
      });
    }

    let chunkFinished = false;
    const finishChunk = () => {
      if (chunkFinished) return;
      chunkFinished = true;
      clearLipSyncTimers();
      if (currentAudioUrl === url) {
        URL.revokeObjectURL(url);
        currentAudioUrl = null;
      }
      if (currentAudio === audio) {
        currentAudio = null;
      }
      if (audioQueue.length > 0) {
        _playNextQueuedChunk();
      } else if (item.isFinal || streamEnded) {
        const cb = currentOnFinished;
        currentOnFinished = null;
        resumeRecognitionAfterSpeech();
        if (cb) cb();
      }
    };

    audio.addEventListener("ended", finishChunk);
    audio.play().catch((err) => {
      console.warn("Audio autoplay blocked until user gesture:", err);
      const blocked = err.name === "NotAllowedError" || !audioUnlocked;
      if (audioBlockedHandler && blocked) {
        audioBlockedHandler();
      }
      // Keep blocked audio pending so a user gesture can retry this sentence.
      if (!blocked) finishChunk();
    });
  }

  function playSpeechAudio(wavB64, lipsyncFrames, onFinished, isFinalChunk = true, speechId = null) {
    clearLipSyncTimers();
    audioQueue = [];
    activeSpeechId = speechId;
    if (currentAudio) {
      try { currentAudio.pause(); } catch (err) {}
      currentAudio = null;
    }
    if (currentUtterance) {
      currentUtterance = null;
      if (window.speechSynthesis) window.speechSynthesis.cancel();
    }
    if (currentAudioUrl) {
      URL.revokeObjectURL(currentAudioUrl);
      currentAudioUrl = null;
    }

    if (!wavB64 || muted) {
      if (isFinalChunk && onFinished) onFinished();
      return;
    }

    pauseRecognitionForSpeech();
    streamEnded = Boolean(isFinalChunk);
    currentOnFinished = onFinished || null;
    audioQueue.push({ wavB64, lipsyncFrames, isFinal: Boolean(isFinalChunk) });
    _playNextQueuedChunk();
  }

  function enqueueSpeechChunk(wavB64, lipsyncFrames, isFinalChunk, onFinished, speechId = null) {
    if (speechId != null && speechId !== activeSpeechId) {
      return;
    }
    if (muted) {
      if (isFinalChunk && onFinished) onFinished();
      return;
    }
    if (onFinished) currentOnFinished = onFinished;
    if (isFinalChunk) streamEnded = true;
    audioQueue.push({ wavB64, lipsyncFrames, isFinal: Boolean(isFinalChunk) });
    _playNextQueuedChunk();
  }

  function playSpeechText(text, lipsyncFrames, onFinished, isFinalChunk = true, speechId = null) {
    clearLipSyncTimers();
    audioQueue = [];
    activeSpeechId = speechId;
    if (currentAudio) {
      try { currentAudio.pause(); } catch (err) {}
      currentAudio = null;
    }
    if (currentAudioUrl) {
      URL.revokeObjectURL(currentAudioUrl);
      currentAudioUrl = null;
    }
    if (currentUtterance && window.speechSynthesis) {
      window.speechSynthesis.cancel();
      currentUtterance = null;
    }
    if (!text || muted) {
      if (isFinalChunk && onFinished) onFinished();
      return;
    }
    pauseRecognitionForSpeech();
    streamEnded = Boolean(isFinalChunk);
    currentOnFinished = onFinished || null;
    const cleanText = String(text).replace(/\[(?:chuckle|sigh|laugh|gasp|cough|groan|sniff|shush|clear throat)\]/gi, "").replace(/\s+/g, " ").trim();
    audioQueue.push({ text: cleanText, lipsyncFrames, isFinal: Boolean(isFinalChunk) });
    _playNextQueuedChunk();
  }

  function enqueueSpeechText(text, lipsyncFrames, isFinalChunk, onFinished, speechId = null) {
    if (speechId != null && speechId !== activeSpeechId) return;
    if (muted) {
      if (isFinalChunk && onFinished) onFinished();
      return;
    }
    if (onFinished) currentOnFinished = onFinished;
    if (isFinalChunk) streamEnded = true;
    const cleanText = String(text || "").replace(/\[(?:chuckle|sigh|laugh|gasp|cough|groan|sniff|shush|clear throat)\]/gi, "").replace(/\s+/g, " ").trim();
    audioQueue.push({ text: cleanText, lipsyncFrames, isFinal: Boolean(isFinalChunk) });
    _playNextQueuedChunk();
  }

  window.HugoMedia = {
    connect,
    sendJson,
    enableCameraAndMic,
    unlockAudio,
    setMuted(val) {
      muted = Boolean(val);
    },
    isMuted: () => muted,
    isSpeakingNow: () => isSpeaking,
    setAwaitingReply,
    startListening,
    stopListening,
    isListening: () => shouldListen,
    isSpeechRecognitionSupported: () => Boolean(navigator.mediaDevices && navigator.mediaDevices.getUserMedia),
    playSpeechAudio,
    enqueueSpeechChunk,
    playSpeechText,
    enqueueSpeechText,
    stopSpeechAudio,
    onAudioBlocked(fn) {
      audioBlockedHandler = fn;
    },
    onMessage(fn) {
      messageHandler = fn;
    },
  };
})();
