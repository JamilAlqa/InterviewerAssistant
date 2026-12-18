import pytest

from app.matching.quotes import is_bare_answer, locate_quote, verify_quote

SOURCE = "I built the Kafka pipelines — about 4 billion rows a month.\nWe didn’t use Flink."


@pytest.mark.parametrize(
    "quote",
    [
        "I built the Kafka pipelines",
        "i BUILT   the kafka\npipelines",
        "I built the Kafka pipelines - about 4 billion rows a month",  # dash kinds
        'We didn\'t use Flink',  # straight vs curly apostrophe
        "built the Kafka pipelines.",  # edge punctuation
    ],
)
def test_verify_quote_accepts(quote):
    assert verify_quote(quote, SOURCE)


@pytest.mark.parametrize(
    "quote",
    [
        "",
        "   ",
        "I built the Kafka pipeline",  # word boundary: pipeline is not pipelines
        "uilt the Kafka",  # starts mid-word
        "I built ... a month",  # no ellipsis joins
        "I built the Kafka pipelines about 4 billion rows a month",  # a missing dash: no fuzz
        "I built the Spark pipelines",
    ],
)
def test_verify_quote_rejects(quote):
    assert not verify_quote(quote, SOURCE)


def test_locate_quote_finds_candidate_turn_only():
    turns = [(1, "interviewer", "Have you used Terraform at scale?"),
             (2, "candidate", "Yes, I ran Terraform for two years."),
             (3, "candidate", "Terraform again later")]  # fmt: skip
    assert locate_quote("Terraform at scale", turns, wanted_turn=2) is None  # interviewer words
    assert locate_quote("I ran Terraform for two years", turns, wanted_turn=3) == 2
    assert locate_quote("Terraform", turns, wanted_turn=3) == 3  # the model's turn, if it has it
    assert locate_quote("Terraform", turns, wanted_turn=99) == 2  # else the first that has it


@pytest.mark.parametrize(
    "text", ["Yes", "no.", "Sure!", "yeah, sure", "Of course", "Okay", "I did"]
)
def test_bare_answers(text):
    assert is_bare_answer(text)


@pytest.mark.parametrize("text", ["Yes, I used Kafka", "Kafka", "I did Kafka", "no sponsorship"])
def test_not_bare(text):
    assert not is_bare_answer(text)
