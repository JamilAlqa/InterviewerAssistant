// Speech-to-text with the browser's Web Speech API (Chrome, Edge, Safari).
// Chrome ends recognition after a pause, so we restart it until stop() is called.

type SR = {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((e: SREvent) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
};
type SREvent = {
  resultIndex: number;
  results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }>;
};

function ctor(): (new () => SR) | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as { SpeechRecognition?: new () => SR; webkitSpeechRecognition?: new () => SR };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

export function speechRecognitionSupported() {
  return ctor() !== null;
}

export type Recognizer = { start(): void; stop(): void };

export function createRecognizer(handlers: {
  onFinal: (text: string) => void;
  onInterim: (text: string) => void;
  onError: (message: string) => void;
}): Recognizer {
  const Ctor = ctor();
  if (!Ctor) throw new Error("Speech recognition is not supported");
  let active = false;
  let rec: SR | null = null;

  const startOne = () => {
    rec = new Ctor();
    rec.continuous = true;
    rec.interimResults = true;
    rec.lang = "en-US";
    rec.onresult = (e) => {
      let interim = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i];
        const t = r[0].transcript.trim();
        if (!t) continue;
        if (r.isFinal) handlers.onFinal(t);
        else interim += (interim ? " " : "") + t;
      }
      handlers.onInterim(interim);
    };
    rec.onerror = (e) => {
      if (e.error === "no-speech" || e.error === "aborted") return; // harmless; onend restarts
      if (e.error === "not-allowed" || e.error === "service-not-allowed") {
        active = false;
        handlers.onError("Microphone access was blocked. You can type your answer instead, or allow the microphone and reload.");
      } else if (e.error === "network") {
        active = false;
        handlers.onError("Voice recognition lost its connection. You can type your answer instead.");
      }
    };
    rec.onend = () => {
      handlers.onInterim("");
      if (active) {
        try {
          startOne();
        } catch {
          /* ignore */
        }
      }
    };
    rec.start();
  };

  return {
    start() {
      active = true;
      startOne();
    },
    stop() {
      active = false;
      try {
        rec?.stop();
      } catch {
        /* ignore */
      }
    },
  };
}
