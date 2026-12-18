import pytest

from app.matching.quotes import (
    find_quote,
    find_quote_span,
    has_content,
    line_around,
    locate_quote,
    sentence_around,
    shorten,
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
        "No, not really", "No, I havent.", "I dont", "No we didnt",
        "I have done it before", "Yes, we did", "Yes, it was", "Right, I know",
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


def test_light_words_count_when_the_requirement_is_made_of_them():
    assert not has_content("Yes, I use Go", ["Kafka"])
    assert has_content("Yes, I use Go", ["Go"])


def cut(around, text, quote):
    a, b = around(text, find_quote_span(quote, text))
    return text[a:b]


@pytest.mark.parametrize(
    ("text", "quote", "sentence"),
    [
        ("Sure. I have never managed people. I led projects.", "managed people",
         "I have never managed people."),
        ("Kubernetes I've never touched, sorry.", "Kubernetes",
         "Kubernetes I've never touched, sorry."),
        ("I ran it in the U.S. and Canada. Then I left.", "Canada",
         "I ran it in the U.S. and Canada."),
        ("I used tools, e.g. Spark and Kafka! Daily.", "Kafka",
         "I used tools, e.g. Spark and Kafka!"),
        ("we used node.js 20.1 there. it was fine", "node.js", "we used node.js 20.1 there."),
        ("Did I use dbt? Yes, for years.", "dbt", "Did I use dbt?"),
        ("I used dbt. I used Spark. Done.", "dbt. I used Spark", "I used dbt. I used Spark."),
        ("no stops at all here", "stops", "no stops at all here"),
        ("First line\nI built it\nlast", "built", "I built it"),
    ],
)
def test_the_sentence_around_a_quote(text, quote, sentence):
    assert cut(sentence_around, text, quote) == sentence


@pytest.mark.parametrize(
    ("text", "quote", "line"),
    [
        ("Skills: Python\n- Built Kafka pipelines. Ran them.\nEducation", "Kafka",
         "Built Kafka pipelines. Ran them."),
        ("\u2022  Led a team of six  \n", "team", "Led a team of six"),
        ("- Built pipelines that move\n  four billion rows\n- Other", "pipelines that move four",
         "Built pipelines that move\n  four billion rows"),
    ],
)
def test_the_line_or_bullet_around_a_resume_quote(text, quote, line):
    assert cut(line_around, text, quote) == line


def test_a_very_long_sentence_is_cut_at_words_but_never_past_a_negation():
    filler = "and then we moved the jobs over to the new cluster " * 20

    def short(text, quote):
        span = find_quote_span(quote, text)
        a, b = shorten(text, sentence_around(text, span), span)
        return text[a:b]

    plain = f"So {filler}and I ran the Spark jobs {filler}every day"
    got = short(plain, "I ran the Spark jobs")
    assert got in plain and "I ran the Spark jobs" in got and len(got) < 500
    assert plain[plain.index(got) - 1] == " "  # whole words
    before = f"I have never, {filler}and as I said {filler}managed people"
    assert short(before, "managed people").startswith("I have never")
    after = f"Managing people {filler}is something I haven't done {filler}there"
    got = short(after, "Managing people")
    assert "haven't" in got


@pytest.mark.parametrize("no", ["dont", "havent", "didnt", "wasnt", "cant", "wont", "Havent"])
def test_a_negation_without_its_apostrophe_survives_shortening_too(no):
    filler = "and then we moved the jobs over to the new cluster " * 20
    for text in (f"I {no} say {filler}managed people", f"managed people {filler}that I {no} do"):
        span = find_quote_span("managed people", text)
        a, b = shorten(text, (0, len(text)), span)
        assert no in text[a:b]
