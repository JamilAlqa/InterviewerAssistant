/** A 1 to 5 score as a number plus a small bar. Null means "not assessed". */
export default function ScoreBar({ score, label }: { score: number | null; label?: string }) {
  if (score == null) return <span className="score na" title="Not enough evidence">n/a</span>;
  const level = score >= 4 ? "high" : score >= 3 ? "mid" : "low";
  return (
    <span className={`score ${level}`} title={label ? `${label}: ${score} of 5` : `${score} of 5`}>
      <span className="score-num">{score.toFixed(1).replace(/\.0$/, "")}</span>
      <span className="score-track" aria-hidden>
        <span className="score-fill" style={{ width: `${(score / 5) * 100}%` }} />
      </span>
    </span>
  );
}
