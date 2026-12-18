import uuid

import pytest

from app.interview.trend import trend_scores

A, B = uuid.uuid4(), uuid.uuid4()


def test_identical_vectors_score_one():
    assert trend_scores({A: [[1.0, 0.0]]}, [[1.0, 0.0]])[A] == pytest.approx(1.0)


def test_role_with_no_matching_chunks_scores_lowest():
    reqs = {A: [[1.0, 0.0, 0.0]], B: [[0.0, 1.0, 0.0]]}
    scores = trend_scores(reqs, [[1.0, 0.0, 0.0]])
    assert scores[A] == pytest.approx(1.0)
    assert scores[B] == pytest.approx(0.0)
    assert scores[B] < scores[A]


def test_empty_chunks_returns_zero_for_every_role():
    assert trend_scores({A: [[1.0, 0.0]], B: [[0.0, 1.0]]}, []) == {A: 0.0, B: 0.0}


def test_mean_over_requirements_of_best_chunk():
    reqs = {A: [[1.0, 0.0], [0.0, 1.0]]}
    chunks = [[1.0, 0.0], [1.0, 1.0]]
    # req 1 best = 1.0, req 2 best = cos 45 degrees
    assert trend_scores(reqs, chunks)[A] == pytest.approx((1.0 + 2**-0.5) / 2)


def test_role_without_requirement_vectors_scores_zero():
    assert trend_scores({A: []}, [[1.0, 0.0]]) == {A: 0.0}


def test_zero_length_vectors_do_not_crash():
    assert trend_scores({A: [[0.0, 0.0]]}, [[1.0, 0.0]]) == {A: 0.0}
    assert trend_scores({A: [[1.0, 0.0]]}, [[0.0, 0.0]]) == {A: 0.0}
