import { useState, useRef, useEffect } from "react";
import axios from "axios";
import {
  Mic,
  MicOff,
  Volume2,
  Loader2,
  MessageCircle,
  Trash2,
  Bot,
  User,
  Phone,
  Square,
  Send,
  Sparkles,
  Zap,
} from "lucide-react";

import { API_BASE_URL, API_ORIGIN, studentAPI } from "../services/api";

async function convertToWav(webmBlob) {
  const audioContext = new AudioContext();
  try {
    const arrayBuffer = await webmBlob.arrayBuffer();
    const audioBuffer = await audioContext.decodeAudioData(arrayBuffer);
    const sampleRate = 16000;
    const offlineContext = new OfflineAudioContext(
      1,
      Math.max(1, Math.ceil(audioBuffer.duration * sampleRate)),
      sampleRate
    );
    const source = offlineContext.createBufferSource();
    source.buffer = audioBuffer;
    source.connect(offlineContext.destination);
    source.start(0);

    const renderedBuffer = await offlineContext.startRendering();
    const samples = renderedBuffer.getChannelData(0);
    const buffer = new ArrayBuffer(44 + samples.length * 2);
    const view = new DataView(buffer);

    const writeString = (offset, value) => {
      for (let i = 0; i < value.length; i++) {
        view.setUint8(offset + i, value.charCodeAt(i));
      }
    };

    writeString(0, "RIFF");
    view.setUint32(4, 36 + samples.length * 2, true);
    writeString(8, "WAVE");
    writeString(12, "fmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, sampleRate, true);
    view.setUint32(28, sampleRate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    writeString(36, "data");
    view.setUint32(40, samples.length * 2, true);

    let offset = 44;
    for (let i = 0; i < samples.length; i++) {
      const sample = Math.max(-1, Math.min(1, samples[i]));
      view.setInt16(offset, sample < 0 ? sample * 32768 : sample * 32767, true);
      offset += 2;
    }

    return new Blob([buffer], { type: "audio/wav" });
  } finally {
    await audioContext.close();
  }
}

const WAVE_BARS = [0.4, 0.75, 0.55, 0.95, 0.65, 0.85, 0.5, 0.9, 0.6, 0.8, 0.45, 0.7];

export default function VoiceAssistant() {
  const [recording, setRecording] = useState(false);
  const [loading, setLoading] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [interrupted, setInterrupted] = useState(false);
  const [micLevel, setMicLevel] = useState(0);
  const [language, setLanguage] = useState("auto");
  const [selectedStudentId, setSelectedStudentId] = useState("");
  const [students, setStudents] = useState([]);
  const [textPrompt, setTextPrompt] = useState("");
  const [messages, setMessages] = useState([]);
  const [status, setStatus] = useState("Ready");
  const [error, setError] = useState("");

  const mediaRecorder = useRef(null);
  const audioChunks = useRef([]);
  const streamRef = useRef(null);
  const analyserRaf = useRef(null);
  const analyserCtx = useRef(null);
  const audioRef = useRef(null);
  const abortController = useRef(null);
  const playbackTokenRef = useRef(0);
  const sessionId = useRef("");

  const getSessionId = () => {
    if (!sessionId.current) {
      sessionId.current = `voice-ui-${Date.now()}`;
    }
    return sessionId.current;
  };

  useEffect(() => {
    let active = true;
    studentAPI
      .getAll({ limit: 50 })
      .then((res) => {
        if (active) setStudents(res.data.items || []);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  const getAmericanFemaleVoice = () => {
    if (!("speechSynthesis" in window)) return null;
    const voices = window.speechSynthesis.getVoices();
    const usVoices = voices.filter((v) => v.lang?.toLowerCase().startsWith("en-us"));
    const preferred = ["jenny", "aria", "ava", "samantha", "google us english", "zira"];
    for (const name of preferred) {
      const hit = usVoices.find((v) => v.name.toLowerCase().includes(name));
      if (hit) return hit;
    }
    return usVoices[0] || null;
  };

  const stopAnalyser = () => {
    if (analyserRaf.current) {
      cancelAnimationFrame(analyserRaf.current);
      analyserRaf.current = null;
    }
    if (analyserCtx.current) {
      analyserCtx.current.close().catch(() => {});
      analyserCtx.current = null;
    }
    setMicLevel(0);
  };

  const stopAssistantSpeech = (wasInterrupted = false) => {
    playbackTokenRef.current += 1;
    if ("speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current.currentTime = 0;
      audioRef.current.onended = null;
      audioRef.current.onerror = null;
      audioRef.current = null;
    }
    setSpeaking(false);
    if (wasInterrupted) {
      setInterrupted(true);
      setStatus("Interrupted");
      setTimeout(() => setInterrupted(false), 1800);
    } else {
      setStatus("Ready");
    }
  };

  const speakBrowserAmericanFallback = (text, token) =>
    new Promise((resolve) => {
      const voice = getAmericanFemaleVoice();
      if (!voice || playbackTokenRef.current !== token) {
        resolve(false);
        return;
      }
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.voice = voice;
      utterance.lang = "en-US";
      utterance.pitch = 0.88;
      utterance.rate = 0.92;
      utterance.volume = 0.9;
      utterance.onstart = () => {
        if (playbackTokenRef.current !== token) {
          window.speechSynthesis.cancel();
          return;
        }
        setSpeaking(true);
        setStatus("Speaking (US English)");
      };
      utterance.onend = () => {
        setSpeaking(false);
        setStatus("Ready");
        resolve(true);
      };
      utterance.onerror = () => {
        setSpeaking(false);
        resolve(false);
      };
      window.speechSynthesis.cancel();
      window.speechSynthesis.speak(utterance);
    });

  const playAssistantResponse = async (text, audioUrl, detectedLanguage) => {
    const token = ++playbackTokenRef.current;

    if (audioUrl) {
      const played = await new Promise((resolve) => {
        if (playbackTokenRef.current !== token) {
          resolve(true);
          return;
        }
        const audio = new Audio(audioUrl);
        audioRef.current = audio;
        audio.onplay = () => {
          if (playbackTokenRef.current !== token) {
            audio.pause();
            return;
          }
          setSpeaking(true);
          setStatus(detectedLanguage === "English" ? "Speaking (US English)" : `Speaking (${detectedLanguage})`);
        };
        audio.onended = () => {
          audioRef.current = null;
          setSpeaking(false);
          setStatus("Ready");
          resolve(true);
        };
        audio.onerror = () => {
          audioRef.current = null;
          setSpeaking(false);
          resolve(false);
        };
        audio.play().catch(() => {
          audioRef.current = null;
          setSpeaking(false);
          resolve(false);
        });
      });
      if (played) return;
    }

    if (detectedLanguage === "English" && "speechSynthesis" in window) {
      const spoke = await speakBrowserAmericanFallback(text, token);
      if (spoke) return;
    }
    setStatus("Response ready");
  };

  const handleTurnResult = async (data) => {
    if (data.ok === false) {
      throw new Error(data.response_text || data.error_message || "Voice processing failed.");
    }

    const userText = data.transcript || "Voice message";
    const aiText = data.response_text || "No AI response received.";
    setMessages((prev) => [
      ...prev,
      { role: "user", text: userText, language: data.detected_language },
      {
        role: "assistant",
        text: aiText,
        language: data.detected_language,
        timings: data.timings_ms,
        provider: data.ai_provider_status,
      },
    ]);

    if (data.session_id) sessionId.current = data.session_id;

    let audioUrl = null;
    if (data.audio_url) {
      audioUrl = data.audio_url.startsWith("http") ? data.audio_url : `${API_ORIGIN}${data.audio_url}`;
    } else if (data.audio_id) {
      audioUrl = `${API_BASE_URL}/voice/audio/${data.audio_id}`;
    }

    setLoading(false);
    await playAssistantResponse(aiText, audioUrl, data.detected_language);
  };

  const sendAudio = async (audioBlob) => {
    setLoading(true);
    setStatus("Thinking...");
    abortController.current = new AbortController();

    try {
      const formData = new FormData();
      formData.append("file", audioBlob, "recording.wav");
      formData.append("session_id", getSessionId());
      if (selectedStudentId) formData.append("student_id", selectedStudentId);
      if (language !== "auto") formData.append("language_hint", language);

      const response = await axios.post(`${API_BASE_URL}/voice/converse`, formData, {
        params: { include_audio: true },
        timeout: 120000,
        signal: abortController.current.signal,
      });
      await handleTurnResult(response.data);
    } catch (err) {
      if (axios.isCancel(err) || err.code === "ERR_CANCELED") return;
      const msg = err.response?.data?.detail || err.message || "Unable to process voice.";
      setError(typeof msg === "string" ? msg : JSON.stringify(msg));
      setStatus("Error");
    } finally {
      setLoading(false);
      abortController.current = null;
    }
  };

  const sendTextMessage = async (e) => {
    e.preventDefault();
    const cleaned = textPrompt.trim();
    if (!cleaned || loading || recording) return;

    if (speaking) stopAssistantSpeech(true);
    setError("");
    setTextPrompt("");
    setLoading(true);
    setStatus("Thinking...");

    try {
      const response = await axios.post(
        `${API_BASE_URL}/voice/converse-text`,
        {
          text: cleaned,
          session_id: getSessionId(),
          student_id: selectedStudentId || null,
          language_hint: language === "auto" ? null : language,
          include_audio: true,
        },
        { timeout: 60000 }
      );
      await handleTurnResult(response.data);
    } catch (err) {
      const msg = err.response?.data?.detail || err.message || "Unable to send message.";
      setError(typeof msg === "string" ? msg : JSON.stringify(msg));
      setStatus("Error");
    } finally {
      setLoading(false);
    }
  };

  const startRecording = async () => {
    try {
      setError("");
      if (speaking) stopAssistantSpeech(true);
      if (loading && abortController.current) {
        abortController.current.abort();
      }

      if (!navigator.mediaDevices?.getUserMedia) {
        throw new Error("Microphone access requires localhost or HTTPS.");
      }

      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;

      // Live Web Audio level monitor for reactive waveform
      try {
        const ctx = new AudioContext();
        analyserCtx.current = ctx;
        const src = ctx.createMediaStreamSource(stream);
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 64;
        src.connect(analyser);
        const dataArray = new Uint8Array(analyser.frequencyBinCount);
        const tick = () => {
          analyser.getByteFrequencyData(dataArray);
          const avg = dataArray.reduce((a, b) => a + b, 0) / dataArray.length;
          setMicLevel(Math.min(1, avg / 90));
          analyserRaf.current = requestAnimationFrame(tick);
        };
        tick();
      } catch {
        setMicLevel(0.4);
      }

      const mimeType = MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
        ? "audio/webm;codecs=opus"
        : "audio/webm";
      const recorder = new MediaRecorder(stream, { mimeType });
      mediaRecorder.current = recorder;
      audioChunks.current = [];

      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) audioChunks.current.push(event.data);
      };

      recorder.onstop = async () => {
        stopAnalyser();
        try {
          const audioBlob = new Blob(audioChunks.current, { type: recorder.mimeType });
          stream.getTracks().forEach((track) => track.stop());
          streamRef.current = null;
          if (audioBlob.size === 0) throw new Error("No audio recorded. Please try again.");
          setStatus("Converting audio...");
          const wavBlob = await convertToWav(audioBlob);
          await sendAudio(wavBlob);
        } catch (err) {
          setError(err.message || "Unable to process recorded audio.");
          setStatus("Ready");
        }
      };

      recorder.start();
      setRecording(true);
      setStatus("Listening...");
    } catch (err) {
      stopAnalyser();
      setError(err.message || "Microphone permission denied.");
      setStatus("Ready");
    }
  };

  const stopRecording = () => {
    if (mediaRecorder.current && mediaRecorder.current.state !== "inactive") {
      mediaRecorder.current.stop();
    }
    setRecording(false);
    setStatus("Thinking...");
  };

  const clearConversation = () => {
    const oldSession = sessionId.current;
    stopAssistantSpeech(false);
    if (recording) stopRecording();
    if (oldSession) {
      axios.delete(`${API_BASE_URL}/career-guidance/sessions/${oldSession}`).catch(() => {});
    }
    setMessages([]);
    sessionId.current = `voice-ui-${Date.now()}`;
    setError("");
    setStatus("Ready");
  };

  useEffect(() => {
    return () => {
      playbackTokenRef.current += 1;
      stopAnalyser();
      window.speechSynthesis?.cancel();
      if (audioRef.current) {
        audioRef.current.pause();
        audioRef.current = null;
      }
      if (mediaRecorder.current?.state && mediaRecorder.current.state !== "inactive") {
        mediaRecorder.current.stop();
      }
      streamRef.current?.getTracks().forEach((track) => track.stop());
      abortController.current?.abort();
    };
  }, []);

  const orbState = recording
    ? "listening"
    : loading
    ? "thinking"
    : speaking
    ? "speaking"
    : interrupted
    ? "interrupted"
    : "idle";

  return (
    <div className="voice-page">
      <div className="voice-header">
        <div>
          <span className="welcome-label"><Sparkles size={12} /> BILINGUAL CONVERSATIONAL AI</span>
          <h2>CareerConnect AI Voice Assistant</h2>
          <p>
            Natural two-way guidance & live placement database retrieval in American English, Hindi, and Hinglish.
          </p>
        </div>

        <div className={`voice-status-badge state-${orbState}`}>
          <span className="status-dot" />
          <span>{status}</span>
        </div>
      </div>

      <div className="voice-grid">
        {/* Interactive AI Voice Orb Card */}
        <div className="glass-card voice-stage">
          <div className="voice-selectors">
            <label>
              <span>Language</span>
              <select
                className="form-control"
                value={language}
                onChange={(e) => setLanguage(e.target.value)}
                disabled={recording || loading}
              >
                <option value="auto">Automatic Detection</option>
                <option value="English">English (US Female)</option>
                <option value="Hindi">Hindi (Sarvam)</option>
                <option value="Hinglish">Hinglish</option>
              </select>
            </label>

            <label>
              <span>Student Context</span>
              <select
                className="form-control"
                value={selectedStudentId}
                onChange={(e) => setSelectedStudentId(e.target.value)}
                disabled={recording || loading}
              >
                <option value="">Guest Caller (General)</option>
                {students.map((s) => (
                  <option key={s.student_id} value={s.student_id}>
                    {s.full_name} ({s.student_id} · {s.branch} {s.cgpa})
                  </option>
                ))}
              </select>
            </label>
          </div>

          <div className="orb-wrapper">
            <div className={`ai-orb orb-${orbState}`}>
              <div className="ai-orb-ring" />
              <div className="ai-orb-core">
                {loading ? (
                  <Loader2 className="spin" size={38} />
                ) : recording ? (
                  <Mic size={38} />
                ) : speaking ? (
                  <Volume2 size={38} />
                ) : interrupted ? (
                  <Zap size={38} />
                ) : (
                  <Bot size={38} />
                )}
              </div>
            </div>

            <div className={`waveform-bars wave-${orbState}`} aria-hidden="true">
              {WAVE_BARS.map((factor, idx) => {
                const heightPct = recording
                  ? Math.max(18, Math.round((0.25 + micLevel * 0.85) * factor * 100))
                  : speaking
                  ? Math.round(factor * 100)
                  : 22;
                return (
                  <span
                    key={idx}
                    style={{
                      height: `${heightPct}%`,
                      animationDelay: `${idx * 0.08}s`,
                    }}
                  />
                );
              })}
            </div>
          </div>

          <p className="voice-prompt-caption">
            {loading
              ? "Thinking with Gemini & checking placement database..."
              : recording
              ? "Listening... Click microphone to send"
              : speaking
              ? "Speaking... Click microphone or Stop anytime to interrupt"
              : interrupted
              ? "Playback interrupted — ready for your question"
              : "Tap the microphone to speak, or type a message below"}
          </p>

          <div className="voice-action-row">
            <button
              className={`mic-button ${recording ? "recording" : ""}`}
              onClick={recording ? stopRecording : startRecording}
              disabled={loading}
              aria-label={recording ? "Stop recording" : "Start recording"}
              title={speaking ? "Interrupt assistant and speak" : recording ? "Stop recording" : "Start recording"}
            >
              {recording ? <MicOff size={26} /> : <Mic size={26} />}
            </button>

            {speaking && (
              <button
                className="danger-button"
                onClick={() => stopAssistantSpeech(true)}
                type="button"
              >
                <Square size={15} />
                <span>Stop Speaking</span>
              </button>
            )}

            <button
              className="secondary-button"
              onClick={clearConversation}
              disabled={loading || recording}
              type="button"
            >
              <Trash2 size={15} />
              <span>Reset Session</span>
            </button>
          </div>

          {error && <div className="voice-error">{error}</div>}
        </div>

        {/* Live Conversation Panel */}
        <div className="glass-card conversation-panel">
          <div className="conversation-heading">
            <MessageCircle size={19} />
            <h3>Live Conversation</h3>
            <span className="pill">{messages.length} messages</span>
          </div>

          <div className="conversation-scroll">
            {messages.length === 0 ? (
              <div className="empty-conversation">
                <Phone size={30} />
                <p>Ask naturally—for example: &ldquo;What should I study?&rdquo;, &ldquo;Which companies are coming to college?&rdquo;, or speak in Hindi/Hinglish.</p>
              </div>
            ) : (
              messages.map((message, index) => (
                <div key={index} className={`chat-message ${message.role}`}>
                  <div className="message-icon">
                    {message.role === "user" ? <User size={18} /> : <Bot size={18} />}
                  </div>

                  <div className="message-content">
                    <div className="message-meta">
                      <strong>{message.role === "user" ? "You" : "CareerConnect AI"}</strong>
                      {message.language && <span className="pill">{message.language}</span>}
                      {message.timings?.total_ms !== undefined && (
                        <span className="pill pill-cyan">{Math.round(message.timings.total_ms)} ms</span>
                      )}
                    </div>
                    <p>{message.text}</p>
                  </div>
                </div>
              ))
            )}
          </div>

          <form className="voice-text-form" onSubmit={sendTextMessage}>
            <input
              className="form-control"
              placeholder="Or type a message to test multi-turn conversation..."
              value={textPrompt}
              onChange={(e) => setTextPrompt(e.target.value)}
              disabled={loading || recording}
            />
            <button
              className="primary-button"
              type="submit"
              disabled={loading || recording || !textPrompt.trim()}
            >
              <Send size={15} />
              <span>Send</span>
            </button>
          </form>
        </div>
      </div>

      <div className="voice-footer">
        English voice: gentle female American English (`en-US-JennyNeural` / browser `en-US` fallback) · Hindi/Hinglish: Sarvam AI (`saaras:v4` & `bulbul:v3`) · Intelligence: Gemini + SQLite Placement DB
      </div>
    </div>
  );
}
