from collections import Counter

import pytest
from pydantic import ValidationError

from app.cli import main
from app.evals.embedding_eval import (
    EvalSet,
    auc,
    evaluate,
    format_details,
    format_reports,
    load_set,
    role_of,
    run_eval,
)
from app.simulate.embed import WordEmbedder


def test_auc_is_one_when_every_positive_beats_every_negative():
    assert auc([0.9, 0.8], [0.1, 0.2]) == 1.0


def test_auc_is_zero_when_order_is_reversed_and_half_on_ties():
    assert auc([0.1], [0.9]) == 0.0
    assert auc([0.5], [0.5]) == 0.5
    assert auc([0.9, 0.1], [0.5]) == 0.5


def test_auc_refuses_empty_sides():
    with pytest.raises(ValueError):
        auc([], [0.1])


def test_the_labelled_set_loads_and_covers_every_requirement():
    s = load_set()
    assert len(s.requirements) == 24
    assert Counter(role_of(r.id) for r in s.requirements) == {
        "fd": 4, "pe": 4, "se": 4, "de": 4, "ml": 4, "am": 4,
    }  # fmt: skip
    paraphrased = {m for line in s.lines if line.kind == "paraphrase" for m in line.matches}
    assert paraphrased == {r.id for r in s.requirements}
    assert Counter(line.kind for line in s.lines) == {
        "paraphrase": 24, "keyword": 12, "near_miss": 10, "negation": 8, "unrelated": 6,
    }  # fmt: skip


def _set(lines: list[dict]) -> dict:
    return {"requirements": [{"id": "a.x", "text": "x"}, {"id": "b.y", "text": "y"}],
            "lines": lines}  # fmt: skip


@pytest.mark.parametrize(
    "line",
    [
        {"kind": "paraphrase", "text": "t"},  # no matches
        {"kind": "paraphrase", "text": "t", "matches": ["zz.q"]},  # unknown id
        {"kind": "negation", "text": "t"},  # no about
        {"kind": "unrelated", "text": "t", "about": "a.x"},  # about on unrelated
        {"kind": "near_miss", "text": "t", "about": "a.x", "matches": ["a.x"]},
        {"kind": "keyword", "text": "  ", "matches": ["a.x"]},  # blank
    ],
)
def test_malformed_lines_are_refused(line):
    with pytest.raises(ValidationError):
        EvalSet.model_validate(_set([line]))


def test_evaluate_counts_hits_misses_and_look_alikes():
    s = EvalSet.model_validate(_set([
        {"kind": "paraphrase", "text": "meets x", "matches": ["a.x"]},
        {"kind": "keyword", "text": "meets y but looks like x", "matches": ["b.y"]},
        {"kind": "negation", "text": "denies x", "about": "a.x"},
        {"kind": "near_miss", "text": "sounds like y", "about": "b.y"},
        {"kind": "unrelated", "text": "nothing"},
    ]))  # fmt: skip
    reqs = [[1.0, 0.0], [0.0, 1.0]]
    lines = [[1.0, 0.1], [1.0, 0.5], [1.0, 0.2], [1.0, 0.0], [0.3, 0.3]]
    r = evaluate(s, reqs, lines, embedder="t")
    assert r.top1 == 0.5 and r.role_top1 == 0.5
    assert r.top1_by_kind == {"paraphrase": 1.0, "keyword": 0.0}
    assert [m.got for m in r.misses] == ["a.x"]
    assert r.fooled == 0.5 and [m.line for m in r.fooled_lines] == ["denies x"]
    assert 0.0 <= r.auc <= 1.0 and 0.0 <= r.hard_auc <= 1.0
    assert r.mean_by_kind["unrelated"] == pytest.approx(0.7071, abs=1e-3)
    text = format_reports([r]) + format_details(r)
    assert "AUC" in text and "denies x" in text


def test_evaluate_refuses_wrong_vector_counts():
    s = EvalSet.model_validate(_set([{"kind": "unrelated", "text": "n"}]))
    with pytest.raises(ValueError):
        evaluate(s, [[1.0, 0.0]], [[1.0, 0.0]], embedder="t")


async def test_the_word_embedder_runs_on_the_real_set():
    r = await run_eval(WordEmbedder(), "word")
    assert r.n_lines == 60 and 0.5 < r.auc <= 1.0


def test_cli_runs_offline_with_the_word_embedder(capsys, tmp_path, monkeypatch):
    monkeypatch.setattr("app.evals.embedding_eval.RESULTS_DIR", tmp_path)
    monkeypatch.setattr(
        "app.evals.embedding_eval.save_report",
        lambda report, directory=tmp_path: tmp_path / "r.json",
    )
    assert main(["eval-embeddings", "--embedder", "word", "--details"]) == 0
    out = capsys.readouterr().out
    assert "AUC, all pairs" in out and "look-alikes it fell for" in out
