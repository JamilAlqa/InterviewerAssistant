// Text-to-speech with the browser's built-in speechSynthesis.
// Chrome cuts off long utterances, so text is spoken sentence by sentence.

let chosenVoice: SpeechSynthesisVoice | null = null;

function pickVoice(): SpeechSynthesisVoice | null {
  if (chosenVoice) return chosenVoice;
  const voices = window.speechSynthesis?.getVoices() ?? [];
  const english = voices.filter((v) => v.lang.toLowerCase().startsWith("en"));
  const preferred = ["Google US English", "Samantha", "Microsoft Aria", "Microsoft Jenny", "Daniel", "Karen"];
  chosenVoice =
    preferred.map((n) => english.find((v) => v.name.includes(n))).find(Boolean) ??
    english.find((v) => v.localService) ??
    english[0] ??
    null;
  return chosenVoice;
}

/** Call inside a click handler so Safari/iOS allow speech later. */
export function unlockSpeech() {
  if (!("speechSynthesis" in window)) return;
  const u = new SpeechSynthesisUtterance("");
  u.volume = 0;
  window.speechSynthesis.speak(u);
}

export function stopSpeaking() {
  if ("speechSynthesis" in window) window.speechSynthesis.cancel();
}

function splitSentences(text: string): string[] {
  return (text.match(/[^.!?]+[.!?]+["')\]]*\s*|[^.!?]+$/g) ?? [text]).map((s) => s.trim()).filter(Boolean);
}

/** Speaks the text and resolves when finished (or immediately if TTS is unavailable). */
export function speak(text: string): Promise<void> {
  if (!text || !("speechSynthesis" in window)) return Promise.resolve();
  const synth = window.speechSynthesis;
  synth.cancel();
  const parts = splitSentences(text);
  return new Promise((resolve) => {
    let i = 0;
    // Safety net: never leave the candidate stuck if an "end" event never fires.
    const words = text.split(/\s+/).length;
    const timeout = setTimeout(resolve, 4000 + words * 600);
    const next = () => {
      if (i >= parts.length) {
        clearTimeout(timeout);
        resolve();
        return;
      }
      const u = new SpeechSynthesisUtterance(parts[i++]);
      const v = pickVoice();
      if (v) u.voice = v;
      u.lang = v?.lang ?? "en-US";
      u.rate = 1;
      u.onend = next;
      u.onerror = next;
      synth.speak(u);
    };
    next();
  });
}
