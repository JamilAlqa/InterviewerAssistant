import pytest

from app.matching.quotes import (
    find_quote,
    has_content,
    is_bare_answer,
    locate_quote,
    negated_before,
    verify_quote,
)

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
    assert locate_quote("I ran Terraform for two years", turns, wanted_turn=3) == (
        2, "I ran Terraform for two years")  # fmt: skip
    assert locate_quote("terraform", turns, wanted_turn=3) == (3, "Terraform")  # the model's turn
    assert locate_quote("Terraform", turns, wanted_turn=99) == (2, "Terraform")  # else the first


@pytest.mark.parametrize(
    "text", ["Yes", "no.", "Sure!", "yeah, sure", "Of course", "Okay", "I did"]
)
def test_bare_answers(text):
    assert is_bare_answer(text)


@pytest.mark.parametrize("text", ["Yes, I used Kafka", "Kafka", "I did Kafka", "no sponsorship"])
def test_not_bare(text):
    assert not is_bare_answer(text)


def test_find_quote_returns_the_exact_slice_of_the_source():
    assert find_quote("i BUILT   the kafka\npipelines.", SOURCE) == "I built the Kafka pipelines"
    assert find_quote("we didn't use flink", SOURCE) == "We didn\u2019t use Flink"
    assert find_quote("about 4 billion rows - a month", "about 4 billion rows \u2014 a month!") == (
        "about 4 billion rows \u2014 a month"
    )
    assert find_quote("nothing like it", SOURCE) is None


# Quotes that carry nothing without the question they answer: the interviewer's words, agreed to.
@pytest.mark.parametrize(
    "quote",
    [
        "Yes, I have.", "Yes, I have done that.", "Yep, for sure", "That's right", "No, I haven't.",
        "Yes I did", "I do", "Of course I have", "Absolutely, I've done it", "Sure, that's correct",
        "Yeah, exactly", "I have, yes", "I did that", "Uh, yes, definitely", "That is true",
        "No, not really", "I have done it before", "Yes, we did", "Yes, it was", "Right, I know",
    ],
)
def test_no_content_is_not_evidence(quote):
    assert not has_content(quote, ["kafka", "streaming"])


@pytest.mark.parametrize(
    "quote",
    [
        "I ran Terraform for two years",
        "I used Kafka",
        "Wrote the Spark jobs myself",
        "Yes, Kafka",  # short, but it holds a term of the requirement
        "dbt",
    ],
)
def test_real_content_is_evidence(quote):
    assert has_content(quote, ["Kafka", "Spark", "dbt", "Terraform"])


def test_two_words_without_a_requirement_term_are_not_enough():
    assert not has_content("Led migrations", ["Kafka"])
    assert has_content("Led migrations", ["migrations"])
    assert has_content("Led Kafka migrations", [])  # three words


@pytest.mark.parametrize(
    ("source", "quote", "negated"),
    [
        ("I have never managed people.", "managed people", True),
        ("I've not used Airflow in production.", "used Airflow in production", True),
        ("I never used Spark and Kafka.", "Kafka", True),
        ("We didn't ship it without tests.", "ship it", True),
        ("I have never managed people, but I led projects.", "led projects", False),
        ("I never managed people. I led projects.", "led projects", False),
        ("I managed people for years.", "managed people", False),
        ("No, I haven't used Terraform.", "I haven't used Terraform", False),
        ("Honestly, I used Kafka daily.", "used Kafka daily", False),
        ("Not only Kafka but Spark too, I used both.", "used both", False),
    ],
)
def test_negation_before_the_quote_in_its_clause(source, quote, negated):
    from app.matching.quotes import find_quote_span

    span = find_quote_span(quote, source)
    assert span is not None
    assert negated_before(source, span) is negated
