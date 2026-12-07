"use client";

import { useEffect, useRef } from "react";

export type WaveMode = "idle" | "ai" | "user" | "thinking";

const BARS = 56;
const COLORS: Record<WaveMode, [string, string]> = {
  ai: ["#8ea2ff", "#c08bff"],
  user: ["#5ee3a1", "#3bc9db"],
  thinking: ["#7f88aa", "#a5adcf"],
  idle: ["#5c6488", "#5c6488"],
};

/**
 * Animated sound wave. In "user" mode it follows the microphone level (via the analyser);
 * in "ai" mode it is synthesized, because browsers don't expose text-to-speech audio for analysis.
 */
export default function Waveform({ mode, analyser }: { mode: WaveMode; analyser: AnalyserNode | null }) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const modeRef = useRef(mode);
  const analyserRef = useRef(analyser);
  modeRef.current = mode;
  analyserRef.current = analyser;

  useEffect(() => {
    const canvas = canvasRef.current!;
    const ctx = canvas.getContext("2d")!;
    const levels = new Float32Array(BARS);
    let freq: Uint8Array<ArrayBuffer> | null = null;
    let raf = 0;
    let energy = 0.5;

    const draw = (tMs: number) => {
      const t = tMs / 1000;
      const dpr = window.devicePixelRatio || 1;
      const w = canvas.clientWidth;
      const h = canvas.clientHeight;
      if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
        canvas.width = Math.round(w * dpr);
        canvas.height = Math.round(h * dpr);
      }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, w, h);

      const m = modeRef.current;
      const an = analyserRef.current;
      if (m === "user" && an) {
        if (!freq || freq.length !== an.frequencyBinCount) freq = new Uint8Array(new ArrayBuffer(an.frequencyBinCount));
        an.getByteFrequencyData(freq);
      }
      // Slowly wandering "speech energy" for the synthesized interviewer voice.
      energy += (0.35 + 0.65 * Math.abs(Math.sin(t * 2.3) * Math.sin(t * 0.9 + 1)) - energy) * 0.08;

      const half = BARS / 2;
      for (let i = 0; i < BARS; i++) {
        const d = Math.abs(i - (half - 0.5)) / half; // 0 center .. 1 edge
        const envelope = Math.exp(-d * d * 2.2);
        let target: number;
        if (m === "user") {
          if (an && freq) {
            const bin = 2 + Math.floor(d * 48);
            target = Math.min(1, (freq[bin] / 255) * 1.5) * (0.55 + 0.45 * envelope);
          } else {
            target = 0.25 * envelope * (0.6 + 0.4 * Math.sin(t * 6 + i));
          }
        } else if (m === "ai") {
          const wobble = 0.5 + 0.5 * Math.sin(t * 9 + i * 0.55) * Math.sin(t * 4.1 - i * 0.31);
          target = envelope * energy * (0.35 + 0.65 * wobble);
        } else if (m === "thinking") {
          target = 0.06 + 0.12 * Math.max(0, Math.sin(t * 3 - i * 0.35)) * envelope;
        } else {
          target = 0.03 + 0.02 * Math.sin(t * 1.5 + i * 0.2);
        }
        levels[i] += (target - levels[i]) * 0.22;
      }

      const [c1, c2] = COLORS[m];
      const grad = ctx.createLinearGradient(0, 0, w, 0);
      grad.addColorStop(0, c1);
      grad.addColorStop(1, c2);
      ctx.fillStyle = grad;
      ctx.shadowColor = c1;
      ctx.shadowBlur = m === "idle" ? 0 : 18;
      const gap = w / BARS;
      const barW = Math.max(2, gap * 0.55);
      for (let i = 0; i < BARS; i++) {
        const bh = Math.max(4, levels[i] * h * 0.92);
        const x = i * gap + (gap - barW) / 2;
        const y = (h - bh) / 2;
        ctx.beginPath();
        ctx.roundRect(x, y, barW, bh, barW / 2);
        ctx.fill();
      }
      raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, []);

  return <canvas ref={canvasRef} className="wave" aria-hidden />;
}
