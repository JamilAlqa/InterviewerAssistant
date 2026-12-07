// Keeps the microphone open during the interview so the wave can follow the candidate's voice.

export type Mic = { analyser: AnalyserNode; close(): void };

/** Must be called from a click handler (browsers require a user gesture for audio). */
export async function openMic(): Promise<Mic> {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
  const Ctx = window.AudioContext ?? (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
  const audio = new Ctx();
  await audio.resume().catch(() => {});
  const source = audio.createMediaStreamSource(stream);
  const analyser = audio.createAnalyser();
  analyser.fftSize = 256;
  analyser.smoothingTimeConstant = 0.7;
  source.connect(analyser);
  return {
    analyser,
    close() {
      stream.getTracks().forEach((t) => t.stop());
      audio.close().catch(() => {});
    },
  };
}
