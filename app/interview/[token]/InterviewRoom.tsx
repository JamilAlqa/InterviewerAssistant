"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { speak, stopSpeaking, unlockSpeech } from "./speech";
import { createRecognizer, speechRecognitionSupported, type Recognizer } from "./recognition";

type Speaker = "interviewer" | "candidate";
type SessionState = {
  candidateName: string;
  roleTitle: string;
  status: "pending" | "in_progress" | "completed";
  transcript: { speaker: Speaker; text: string }[];
};

type Phase = "loading" | "intro" | "connecting" | "speaking" | "listening" | "thinking" | "error" | "done" | "notfound";

const STATUS_TEXT: Partial<Record<Phase, string>> = {
  connecting: "Connecting…",
  speaking: "Interviewer is speaking…",
  listening: "Listening. Answer out loud, then press “Submit answer”.",
  thinking: "Interviewer is thinking…",
};

function lastInterviewerLine(s: SessionState | null) {
  if (!s) return "";
  for (let i = s.transcript.length - 1; i >= 0; i--) if (s.transcript[i].speaker === "interviewer") return s.transcript[i].text;
  return "";
}

export default function InterviewRoom({ token }: { token: string }) {
  const [state, setState] = useState<SessionState | null>(null);
  const [phase, setPhase] = useState<Phase>("loading");
  const [error, setError] = useState("");
  const [typing, setTyping] = useState(false);
  const [voiceSupported, setVoiceSupported] = useState(true);
  const [finalText, setFinalText] = useState("");
  const [interimText, setInterimText] = useState("");
  const [typedText, setTypedText] = useState("");
  const recognizer = useRef<Recognizer | null>(null);
  const phaseRef = useRef<Phase>("loading");
  phaseRef.current = phase;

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

  // ---------- interviewer turn playback ----------

  const playInterviewer = useCallback(
    async (s: SessionState) => {
      setState(s);
      const line = lastInterviewerLine(s);
      setPhase("speaking");
      await speak(line);
      if (s.status === "completed") {
        setPhase("done");
        return;
      }
      // Only start listening if nothing else changed the phase meanwhile.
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
    setVoiceSupported(speechRecognitionSupported());
    setTyping(!speechRecognitionSupported());
    fetch(`/api/session/${token}`)
      .then(async (res) => {
        if (res.status === 404) return setPhase("notfound");
        const s = (await res.json()) as SessionState;
        setState(s);
        setPhase(s.status === "completed" ? "done" : "intro");
      })
      .catch(() => {
        setError("Could not load the interview. Check your connection and reload.");
        setPhase("error");
      });
    return () => {
      stopListening();
      stopSpeaking();
    };
  }, [token, stopListening]);

  async function begin() {
    setPhase("connecting");
    unlockSpeech(); // must run inside the click handler for Safari/iOS
    if (speechRecognitionSupported()) {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        stream.getTracks().forEach((t) => t.stop());
      } catch {
        setError("Microphone access was blocked, so you can type your answers instead. To use your voice, allow the microphone in your browser and reload.");
        setTyping(true);
      }
    }
    const s = await call("/start");
    if (s) await playInterviewer(s);
  }

  async function submit() {
    const text = (typing ? typedText : [finalText, interimText].filter(Boolean).join(" ")).trim();
    if (!text) {
      setError(typing ? "Type your answer first." : "I didn't catch anything yet. Try speaking again, or type your answer.");
      return;
    }
    stopListening();
    setError("");
    setPhase("thinking");
    const s = await call("/turn", { text });
    if (s) await playInterviewer(s);
  }

  async function retry() {
    setPhase("thinking");
    // /start regenerates the interviewer turn if the last one failed.
    const s = await call("/start");
    if (s) await playInterviewer(s);
  }

  function repeatQuestion() {
    stopListening();
    if (state) playInterviewer(state);
  }

  function switchToTyping() {
    stopListening();
    setTypedText([finalText, interimText].filter(Boolean).join(" "));
    setTyping(true);
  }

  function switchToVoice() {
    setTyping(false);
    startListening();
  }

  // ---------- render ----------

  if (phase === "loading") return <main className="room"><p className="center muted">Loading…</p></main>;

  if (phase === "notfound")
    return (
      <main className="room">
        <h1 className="center">Interview not found</h1>
        <p className="center muted">This link is not valid. Please check it with your recruiter.</p>
      </main>
    );

  const heard = [finalText, interimText].filter(Boolean).join(" ");
  const orbClass = phase === "speaking" ? "speaking" : phase === "listening" ? "listening" : phase === "thinking" || phase === "connecting" ? "thinking" : "";

  return (
    <main className="room">
      <h1 className="center">{state?.roleTitle} screening</h1>

      {phase === "intro" && state && (
        <div className="card">
          <p>Hi {state.candidateName}, thanks for making time.</p>
          <p>
            This is a short screening conversation, about 15 minutes, led by an AI interviewer on behalf of the recruiter.
            The interviewer will ask questions out loud and you answer by speaking. Take a moment to think before you answer;
            there is no timer on each question.
          </p>
          <ul>
            <li>Use a quiet room and Chrome, Edge or Safari. Headphones help.</li>
            <li>When you finish an answer, press <strong>Submit answer</strong>.</li>
            <li>You can ask the interviewer to repeat a question, or switch to typing at any time.</li>
            <li>Your answers are transcribed and shared with the recruiter.</li>
          </ul>
          {!voiceSupported && (
            <p className="notice small">
              Your browser doesn&apos;t support voice answers, so you&apos;ll type your answers. You&apos;ll still hear the questions.
              For voice answers, open this link in Chrome, Edge or Safari.
            </p>
          )}
          <p className="center" style={{ marginTop: 20 }}>
            <button onClick={begin}>{state.transcript.length > 0 ? "Continue interview" : "Start interview"}</button>
          </p>
        </div>
      )}

      {phase !== "intro" && phase !== "done" && (
        <>
          <div className={`orb ${orbClass}`} aria-hidden />
          <p className="status">{STATUS_TEXT[phase] ?? ""}</p>
          <p className="question">{lastInterviewerLine(state)}</p>

          {phase === "listening" && (
            <div className="card">
              {typing ? (
                <>
                  <label htmlFor="answer">Your answer</label>
                  <textarea id="answer" value={typedText} onChange={(e) => setTypedText(e.target.value)} autoFocus />
                </>
              ) : (
                <>
                  <div className="small muted">What we heard</div>
                  <div className="live">
                    {heard || <span className="muted">Start speaking…</span>}
                  </div>
                </>
              )}
              <div className="row" style={{ justifyContent: "space-between" }}>
                <button onClick={submit}>Submit answer</button>
                <span className="row">
                  <button className="secondary" onClick={repeatQuestion}>Repeat question</button>
                  {voiceSupported &&
                    (typing ? (
                      <button className="secondary" onClick={switchToVoice}>Answer by voice</button>
                    ) : (
                      <button className="secondary" onClick={switchToTyping}>Type instead</button>
                    ))}
                </span>
              </div>
            </div>
          )}

          {phase === "error" && (
            <p className="center">
              <button onClick={retry}>Try again</button>
            </p>
          )}
          {error && <p className="center error">{error}</p>}
        </>
      )}

      {phase === "done" && (
        <div className="card center">
          <h2>Thank you{state ? `, ${state.candidateName}` : ""}!</h2>
          <p>The interview is complete. The recruiter will review the conversation and be in touch about next steps.</p>
          <p className="muted small">You can close this tab now.</p>
        </div>
      )}
    </main>
  );
}
