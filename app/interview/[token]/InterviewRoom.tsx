"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { speak, stopSpeaking, unlockSpeech } from "./speech";
import { createRecognizer, speechRecognitionSupported, type Recognizer } from "./recognition";
import { openMic, type Mic } from "./mic";
import Waveform, { type WaveMode } from "./Waveform";
import ResumeUpload from "./ResumeUpload";

type Speaker = "interviewer" | "candidate";
export type SessionState = {
  candidateName: string;
  roleTitle: string;
  company: string | null;
  hasResume: boolean;
  status: "pending" | "in_progress" | "completed";
  transcript: { speaker: Speaker; text: string }[];
};

type Phase =
  | "loading"
  | "notfound"
  | "resume"
  | "ready"
  | "connecting"
  | "speaking"
  | "listening"
  | "thinking"
  | "error"
  | "done";

const LABELS: Partial<Record<Phase, [string, string]>> = {
  connecting: ["Connecting…", "Getting your interviewer ready"],
  speaking: ["Interviewer is speaking", "Listen to the question"],
  listening: ["Your turn", "Answer out loud, then press Done answering"],
  thinking: ["Interviewer is thinking…", ""],
  error: ["Connection problem", ""],
};

export default function InterviewRoom({ token }: { token: string }) {
  const [state, setState] = useState<SessionState | null>(null);
  const [phase, setPhase] = useState<Phase>("loading");
  const [error, setError] = useState("");
  const [typing, setTyping] = useState(false);
  const [voiceSupported, setVoiceSupported] = useState(true);
  const [showTx, setShowTx] = useState(false);
  const [finalText, setFinalText] = useState("");
  const [interimText, setInterimText] = useState("");
  const [typedText, setTypedText] = useState("");
  const [analyser, setAnalyser] = useState<AnalyserNode | null>(null);
  const recognizer = useRef<Recognizer | null>(null);
  const mic = useRef<Mic | null>(null);
  const phaseRef = useRef<Phase>("loading");
  phaseRef.current = phase;
  const txEnd = useRef<HTMLDivElement | null>(null);

  // ---------- speech recognition ----------

  const stopListening = useCallback(() => {
    recognizer.current?.stop();
    recognizer.current = null;
  }, []);

  const startListening = useCallback(() => {
    setFinalText("");
    setInterimText("");
    setTypedText("");
    setPhase("listening");
    if (!speechRecognitionSupported()) return;
    stopListening();
    recognizer.current = createRecognizer({
      onFinal: (t) => setFinalText((prev) => (prev ? prev + " " : "") + t),
      onInterim: setInterimText,
      onError: (msg) => {
        setError(msg);
        setTyping(true);
      },
    });
    recognizer.current.start();
  }, [stopListening]);

  // ---------- interviewer playback ----------

  const playInterviewer = useCallback(
    async (s: SessionState) => {
      setState(s);
      const last = [...s.transcript].reverse().find((m) => m.speaker === "interviewer");
      setPhase("speaking");
      await speak(last?.text ?? "");
      if (s.status === "completed") {
        setPhase("done");
        mic.current?.close();
        return;
      }
      if (phaseRef.current === "speaking") startListening();
    },
    [startListening],
  );

  // ---------- API ----------

  const call = useCallback(
    async (path: string, body?: unknown): Promise<SessionState | null> => {
      const res = await fetch(`/api/session/${token}${path}`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(body ?? {}),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setError(data.error || "Something went wrong.");
        setPhase("error");
        return null;
      }
      setError("");
      return data as SessionState;
    },
    [token],
  );

  useEffect(() => {
    const supported = speechRecognitionSupported();
    setVoiceSupported(supported);
    setTyping(!supported);
    fetch(`/api/session/${token}`)
      .then(async (res) => {
        if (res.status === 404) return setPhase("notfound");
        const s = (await res.json()) as SessionState;
        setState(s);
        setPhase(s.status === "completed" ? "done" : s.status === "pending" && !s.hasResume ? "resume" : "ready");
      })
      .catch(() => {
        setError("Could not load the interview. Check your connection and reload.");
        setPhase("error");
      });
    return () => {
      stopListening();
      stopSpeaking();
      mic.current?.close();
    };
  }, [token, stopListening]);

  useEffect(() => {
    if (showTx) txEnd.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [showTx, state, finalText, interimText]);

  async function begin() {
    setPhase("connecting");
    unlockSpeech(); // must run inside the click handler for Safari/iOS
    if (speechRecognitionSupported()) {
      try {
        mic.current = await openMic();
        setAnalyser(mic.current.analyser);
      } catch {
        setError("Microphone access was blocked, so you can type your answers. To use your voice, allow the microphone and reload.");
        setTyping(true);
      }
    }
    const s = await call("/start");
    if (s) await playInterviewer(s);
  }

  async function submit() {
    const text = (typing ? typedText : [finalText, interimText].filter(Boolean).join(" ")).trim();
    if (!text) {
      setError(typing ? "Type your answer first." : "We didn't catch anything yet. Try speaking again, or type your answer.");
      return;
    }
    stopListening();
    setError("");
    setPhase("thinking");
    // Show the answer in the transcript right away.
    setState((s) => (s ? { ...s, transcript: [...s.transcript, { speaker: "candidate", text }] } : s));
    const s = await call("/turn", { text });
    if (s) await playInterviewer(s);
  }

  async function retry() {
    setPhase("thinking");
    const s = await call("/start"); // regenerates the interviewer turn if the last one failed
    if (s) await playInterviewer(s);
  }

  function repeatQuestion() {
    stopListening();
    if (state) playInterviewer(state);
  }

  // ---------- render ----------

  const header = state && (
    <header className="stage-header">
      <div className="job">
        {state.roleTitle}
        {state.company && <span className="company"> · {state.company}</span>}
      </div>
      <div className="muted small">Screening interview</div>
    </header>
  );

  if (phase === "loading")
    return <div className="stage"><main className="stage-main"><p className="center muted">Loading…</p></main></div>;

  if (phase === "notfound")
    return (
      <div className="stage">
        <main className="stage-main">
          <div className="panel center">
            <h1>Interview not found</h1>
            <p>This link is not valid. Please check it with your recruiter.</p>
          </div>
        </main>
      </div>
    );

  if (phase === "resume" && state)
    return (
      <div className="stage">
        {header}
        <main className="stage-main">
          <div className="panel">
            <div className="steps"><span className="on" /><span /></div>
            <h1>Hi {state.candidateName}</h1>
            <p>Before we start, upload your resume. The interviewer reads it so the questions fit your experience and this role.</p>
            <ResumeUpload
              token={token}
              onDone={(s) => {
                setState(s);
                setPhase("ready");
              }}
            />
          </div>
        </main>
      </div>
    );

  if (phase === "ready" && state)
    return (
      <div className="stage">
        {header}
        <main className="stage-main">
          <div className="panel">
            <div className="steps"><span className="on" /><span className="on" /></div>
            <h1>{state.transcript.length > 0 ? "Welcome back" : "You're all set"}, {state.candidateName}</h1>
            <p>
              This is a voice conversation of about 15 minutes with an AI interviewer, on behalf of the recruiter. It will ask
              questions about your experience and this role. Take a moment to think before you answer; there&apos;s no timer.
            </p>
            <ul>
              <li>Find a quiet spot. Headphones help.</li>
              <li>Speak your answer, then press <strong>Done answering</strong>.</li>
              <li>You can replay a question, switch to typing, or turn on the transcription at any time.</li>
              <li>Your answers are transcribed and shared with the recruiter.</li>
            </ul>
            {!voiceSupported && (
              <p className="muted small">
                This browser can&apos;t take voice answers, so you&apos;ll type them. You&apos;ll still hear the questions. For voice
                answers, use Chrome, Edge or Safari.
              </p>
            )}
            <p className="center" style={{ marginTop: 24 }}>
              <button onClick={begin}>{state.transcript.length > 0 ? "Continue interview" : "Start interview"}</button>
            </p>
          </div>
        </main>
      </div>
    );

  if (phase === "done")
    return (
      <div className="stage">
        {header}
        <main className="stage-main">
          <div className="wave-wrap">
            <Waveform mode="idle" analyser={null} />
            <div className="panel center" style={{ marginTop: 24 }}>
              <h1>Thank you{state ? `, ${state.candidateName}` : ""}!</h1>
              <p>The interview is complete. The recruiter will review it and be in touch about next steps. You can close this tab.</p>
            </div>
          </div>
        </main>
      </div>
    );

  const waveMode: WaveMode =
    phase === "speaking" ? "ai" : phase === "listening" && !typing ? "user" : phase === "thinking" || phase === "connecting" ? "thinking" : "idle";
  const [label, sub] = LABELS[phase] ?? ["", ""];
  const heard = [finalText, interimText].filter(Boolean).join(" ");

  return (
    <div className="stage">
      {header}
      <main className="stage-main">
        <div className="wave-wrap">
          <Waveform mode={waveMode} analyser={analyser} />
          <div className="wave-label">{label}</div>
          <div className="wave-sub">{phase === "listening" && typing ? "Type your answer, then press Done answering" : sub}</div>

          {phase === "listening" && typing && (
            <textarea
              className="typed"
              value={typedText}
              onChange={(e) => setTypedText(e.target.value)}
              placeholder="Type your answer…"
              autoFocus
            />
          )}

          <div className="controls">
            {phase === "listening" && (
              <button className="done" onClick={submit}>Done answering</button>
            )}
            {phase === "error" && <button onClick={retry}>Try again</button>}
          </div>
          {error && <p className="error center small" style={{ marginTop: 12 }}>{error}</p>}

          <div className="toolbar">
            {(phase === "listening" || phase === "speaking") && (
              <button className="ghost" onClick={repeatQuestion}>Replay question</button>
            )}
            {phase === "listening" && voiceSupported && (
              <button
                className="ghost"
                onClick={() => {
                  if (typing) {
                    setTyping(false);
                    startListening();
                  } else {
                    stopListening();
                    setTypedText(heard);
                    setTyping(true);
                  }
                }}
              >
                {typing ? "Answer by voice" : "Type instead"}
              </button>
            )}
            <button className="ghost" onClick={() => setShowTx((v) => !v)} aria-expanded={showTx}>
              {showTx ? "Hide transcription" : "See transcription"}
            </button>
          </div>
        </div>

        {showTx && state && (
          <section className="panel tx" aria-label="Transcription">
            {state.transcript.length === 0 && <p className="muted small">The conversation will appear here.</p>}
            {state.transcript.map((m, i) => (
              <div key={i} className={`msg ${m.speaker}`}>
                <span className="who">{m.speaker === "interviewer" ? "Interviewer" : "You"}</span>
                {m.text}
              </div>
            ))}
            {phase === "listening" && !typing && heard && (
              <div className="msg candidate live">
                <span className="who">You (live)</span>
                {heard}
              </div>
            )}
            <div ref={txEnd} />
          </section>
        )}
      </main>
    </div>
  );
}
