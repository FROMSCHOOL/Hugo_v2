/**
 * Tablet WebSocket client, camera/mic streamer, and synchronized WAV audio player.
 */
(function () {
  const connStatus = document.getElementById("conn-status");
  const cameraVideo = document.getElementById("tablet-camera");

  let ws = null;
  let audioCtx = null;
  let mediaStream = null;
  let camInterval = null;
  let lipsyncTimers = [];
  let messageHandler = null;

  function setConnected(ok) {
    if (!connStatus) return;
    connStatus.textContent = ok ? "Connected" : "Reconnecting…";
    connStatus.classList.toggle("connected", ok);
  }

  function connect() {
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    ws = new WebSocket(`${proto}//${location.host}/ws/tablet`);

    ws.addEventListener("open", () => setConnected(true));
    ws.addEventListener("close", () => {
      setConnected(false);
      setTimeout(connect, 2000);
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
    }
  }

  async function enableCameraAndMic() {
    if (mediaStream) return;
    mediaStream = await navigator.mediaDevices.getUserMedia({
      video: { width: 320, height: 240, facingMode: "user" },
      audio: { echoCancellation: true, noiseSuppression: true },
    });

    if (cameraVideo) {
      cameraVideo.srcObject = mediaStream;
    }

    // Stream camera snapshots every 1.5s for person recognition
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
    }, 1500);

    // Stream mic PCM16 chunks for distress / speech detection
    audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
    const source = audioCtx.createMediaStreamSource(mediaStream);
    const processor = audioCtx.createScriptProcessor(4096, 1, 1);
    source.connect(processor);
    processor.connect(audioCtx.destination);

    processor.onaudioprocess = (event) => {
      const floatData = event.inputBuffer.getChannelData(0);
      const pcm16 = new Int16Array(floatData.length);
      let peak = 0;
      for (let i = 0; i < floatData.length; i++) {
        const s = Math.max(-1, Math.min(1, floatData[i]));
        if (Math.abs(s) > peak) peak = Math.abs(s);
        pcm16[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
      }
      if (peak > 0.08) {
        const bytes = new Uint8Array(pcm16.buffer);
        let bin = "";
        for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
        sendJson({
          type: "audio_chunk",
          pcm16_b64: btoa(bin),
          distress_hint: peak > 0.88,
        });
      }
    };
  }

  function clearLipSyncTimers() {
    lipsyncTimers.forEach((id) => clearTimeout(id));
    lipsyncTimers = [];
    if (window.BaymaxOrb) window.BaymaxOrb.setVocalAmplitude(0);
  }

  function playSpeechAudio(wavB64, lipsyncFrames, onFinished) {
    clearLipSyncTimers();
    if (!wavB64) {
      if (onFinished) onFinished();
      return;
    }

    const binStr = atob(wavB64);
    const bytes = new Uint8Array(binStr.length);
    for (let i = 0; i < binStr.length; i++) bytes[i] = binStr.charCodeAt(i);
    const blob = new Blob([bytes], { type: "audio/wav" });
    const url = URL.createObjectURL(blob);
    const audio = new Audio(url);

    if (Array.isArray(lipsyncFrames)) {
      lipsyncFrames.forEach((frame) => {
        const id = setTimeout(() => {
          if (window.BaymaxOrb) window.BaymaxOrb.setVocalAmplitude(frame.amp);
        }, frame.t || 0);
        lipsyncTimers.push(id);
      });
    }

    audio.addEventListener("ended", () => {
      clearLipSyncTimers();
      URL.revokeObjectURL(url);
      if (onFinished) onFinished();
    });
    audio.play().catch((err) => {
      console.warn("Audio autoplay blocked until user gesture:", err);
      clearLipSyncTimers();
      if (onFinished) onFinished();
    });
  }

  window.BaymaxMedia = {
    connect,
    sendJson,
    enableCameraAndMic,
    playSpeechAudio,
    onMessage(fn) {
      messageHandler = fn;
    },
  };
})();
