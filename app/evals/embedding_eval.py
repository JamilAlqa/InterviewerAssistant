"""Compare embedders on a labelled set of candidate lines and role requirements.

Metrics (all depend only on the order of the similarities, so models whose cosines sit on
different scales can be compared fairly):

- auc: pick a random matching pair and a random non-matching pair; how often does the
  matching pair score higher? 0.5 is a coin flip, 1.0 is perfect.
- hard_auc: the same, but the non-matching pairs are only the look-alikes (near misses and
  denials scored against the requirement they sound like).
- top1: for lines that meet a requirement, how often the closest requirement is one they meet.
- role_top1: the same, counting it right when the closest requirement belongs to the right role.
- fooled: for look-alike lines, how often the closest requirement is the one they only sound like.
"""

import json
import math
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, model_validator

from app.embeddings.base import Embedder

SET_PATH = Path(__file__).resolve().parents[2] / "evals" / "embedding_set.yaml"
RESULTS_DIR = Path(__file__).resolve().parents[2] / ".superpowers" / "evals"

Kind = Literal["paraphrase", "keyword", "near_miss", "negation", "unrelated"]
MATCHING: tuple[str, ...] = ("paraphrase", "keyword")
LOOK_ALIKE: tuple[str, ...] = ("near_miss", "negation")
KINDS: tuple[str, ...] = ("paraphrase", "keyword", "near_miss", "negation", "unrelated")


class Requirement(BaseModel):
    id: str
    text: str


class Line(BaseModel):
    kind: Kind
    text: str
    matches: list[str] = []
    about: str | None = None

    @model_validator(mode="after")
    def _shape(self) -> "Line":
        if not self.text.strip():
            raise ValueError("a line needs text")
        if (self.kind in MATCHING) != bool(self.matches):
            raise ValueError(f"{self.kind} line must{'' if self.kind in MATCHING else ' not'} "
                             f"list matches: {self.text!r}")  # fmt: skip
        if (self.kind in LOOK_ALIKE) != (self.about is not None):
            raise ValueError(f"{self.kind} line must{'' if self.kind in LOOK_ALIKE else ' not'} "
                             f"name `about`: {self.text!r}")  # fmt: skip
        return self


class EvalSet(BaseModel):
    requirements: list[Requirement]
    lines: list[Line]

    @model_validator(mode="after")
    def _references(self) -> "EvalSet":
        ids = [r.id for r in self.requirements]
        if len(ids) != len(set(ids)):
            raise ValueError("requirement ids must be unique")
        known = set(ids)
        for line in self.lines:
            for ref in [*line.matches, *([line.about] if line.about else [])]:
                if ref not in known:
                    raise ValueError(f"unknown requirement {ref!r} in line {line.text!r}")
        return self


def load_set(path: Path = SET_PATH) -> EvalSet:
    return EvalSet.model_validate(yaml.safe_load(path.read_text()))


def role_of(requirement_id: str) -> str:
    return requirement_id.split(".")[0]


def cosine(a: list[float], b: list[float]) -> float:
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return sum(x * y for x, y in zip(a, b, strict=True)) / (na * nb)


def auc(positives: list[float], negatives: list[float]) -> float:
    """Share of (positive, negative) pairs where the positive scores higher; ties count half."""
    if not positives or not negatives:
        raise ValueError("auc needs at least one positive and one negative")
    wins = 0.0
    for p in positives:
        for n in negatives:
            wins += 1.0 if p > n else 0.5 if p == n else 0.0
    return wins / (len(positives) * len(negatives))


@dataclass
class Miss:
    line: str
    expected: list[str]
    got: str
    score: float


@dataclass
class Report:
    embedder: str
    n_requirements: int
    n_lines: int
    auc: float
    hard_auc: float
    top1: float
    role_top1: float
    fooled: float
    # mean cosine per kind: to the requirement met (best one), to `about`, or the max (unrelated)
    mean_by_kind: dict[str, float] = field(default_factory=dict)
    top1_by_kind: dict[str, float] = field(default_factory=dict)
    misses: list[Miss] = field(default_factory=list)
    fooled_lines: list[Miss] = field(default_factory=list)


def _mean(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else float("nan")


def evaluate(
    s: EvalSet, req_vecs: list[list[float]], line_vecs: list[list[float]], *, embedder: str
) -> Report:
    if len(req_vecs) != len(s.requirements) or len(line_vecs) != len(s.lines):
        raise ValueError("one vector per requirement and per line is needed")
    ids = [r.id for r in s.requirements]
    index = {rid: i for i, rid in enumerate(ids)}
    sims = [[cosine(lv, rv) for rv in req_vecs] for lv in line_vecs]

    positives: list[float] = []
    negatives: list[float] = []
    hard_negatives: list[float] = []
    hits: dict[str, list[bool]] = {k: [] for k in MATCHING}
    role_hits: list[bool] = []
    fooled: list[bool] = []
    by_kind: dict[str, list[float]] = {k: [] for k in KINDS}
    misses: list[Miss] = []
    fooled_lines: list[Miss] = []

    for line, row in zip(s.lines, sims, strict=True):
        best_j = max(range(len(ids)), key=lambda j: row[j])
        best_id = ids[best_j]
        for j, rid in enumerate(ids):
            (positives if rid in line.matches else negatives).append(row[j])
        if line.kind in MATCHING:
            hit = best_id in line.matches
            hits[line.kind].append(hit)
            role_hits.append(role_of(best_id) in {role_of(m) for m in line.matches})
            by_kind[line.kind].append(max(row[index[m]] for m in line.matches))
            if not hit:
                misses.append(Miss(line.text, line.matches, best_id, round(row[best_j], 3)))
        elif line.kind in LOOK_ALIKE:
            assert line.about is not None
            score = row[index[line.about]]
            hard_negatives.append(score)
            by_kind[line.kind].append(score)
            fooled.append(best_id == line.about)
            if best_id == line.about:
                fooled_lines.append(Miss(line.text, [line.about], best_id, round(score, 3)))
        else:
            by_kind[line.kind].append(row[best_j])

    all_hits = [h for k in MATCHING for h in hits[k]]
    return Report(
        embedder=embedder,
        n_requirements=len(ids),
        n_lines=len(s.lines),
        auc=auc(positives, negatives),
        hard_auc=auc(positives, hard_negatives) if hard_negatives else float("nan"),
        top1=_mean([float(h) for h in all_hits]),
        role_top1=_mean([float(h) for h in role_hits]),
        fooled=_mean([float(f) for f in fooled]),
        mean_by_kind={k: _mean(v) for k, v in by_kind.items() if v},
        top1_by_kind={k: _mean([float(h) for h in v]) for k, v in hits.items() if v},
        misses=misses,
        fooled_lines=fooled_lines,
    )


async def run_eval(embedder: Embedder, name: str, s: EvalSet | None = None) -> Report:
    s = s or load_set()
    texts = [r.text for r in s.requirements] + [line.text for line in s.lines]
    vecs = await embedder.embed(texts)
    n = len(s.requirements)
    return evaluate(s, vecs[:n], vecs[n:], embedder=name)


def save_report(report: Report, directory: Path = RESULTS_DIR) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    path = directory / f"{stamp}-{report.embedder}.json"
    path.write_text(json.dumps(asdict(report), indent=2))
    return path


def format_reports(reports: list[Report]) -> str:
    """Side by side: one column per embedder."""
    def row(label: str, values: list[str]) -> str:
        return f"{label:<38}" + "".join(f"{v:>14}" for v in values)

    def pct(x: float) -> str:
        return "-" if math.isnan(x) else f"{x:.0%}"

    def num(x: float) -> str:
        return "-" if math.isnan(x) else f"{x:.2f}"

    out = [row("", [r.embedder for r in reports])]
    out.append(row("AUC, all pairs (0.5 = coin flip)", [num(r.auc) for r in reports]))
    out.append(row("AUC, real match vs look-alike", [num(r.hard_auc) for r in reports]))
    out.append(row("Closest requirement is right", [pct(r.top1) for r in reports]))
    for k in MATCHING:
        out.append(row(f"  {k} lines", [pct(r.top1_by_kind.get(k, math.nan)) for r in reports]))
    out.append(row("Closest requirement in right role", [pct(r.role_top1) for r in reports]))
    out.append(row("Look-alikes that fool it", [pct(r.fooled) for r in reports]))
    out.append(row("Mean cosine by kind:", ["" for _ in reports]))
    for k in KINDS:
        out.append(row(f"  {k}", [num(r.mean_by_kind.get(k, math.nan)) for r in reports]))
    return "\n".join(out)


def format_details(report: Report) -> str:
    lines = [f"\n{report.embedder}: lines whose closest requirement was wrong"]
    lines += [f"  [{m.score:.2f}] {m.line}\n         expected {', '.join(m.expected)}; "
              f"got {m.got}" for m in report.misses] or ["  none"]  # fmt: skip
    lines.append(f"{report.embedder}: look-alikes it fell for")
    lines += [f"  [{m.score:.2f}] {m.line}  -> {m.got}" for m in report.fooled_lines] or ["  none"]
    return "\n".join(lines)
