import pytest

from app.roles.names import drop_client_keywords, names_client, scrub_client_name


@pytest.mark.parametrize("client", ["&", "And", "  "])
def test_a_name_without_distinctive_words_scrubs_nothing(client):
    assert scrub_client_name("Build and run pipelines.", client) == "Build and run pipelines."


@pytest.mark.parametrize(
    ("client", "text", "expected"),
    [
        ("The Home Depot", "Build for Home Depot stores.", "Build for the client stores."),
        ("The Home Depot", "Build for The Home Depot.", "Build for The client."),
        ("Johnson & Johnson", "Join Johnson and Johnson today.", "Join the client today."),
        ("Johnson and Johnson", "Join Johnson & Johnson today.", "Join the client today."),
        ("Smith & Co", "Join Smith today.", "Join the client today."),
        ("AT&T", "Join AT&T today.", "Join the client today."),
    ],
)  # fmt: skip
def test_the_and_ampersand_do_not_hide_the_client(client, text, expected):
    assert names_client(text, client)
    assert scrub_client_name(text, client) == expected


@pytest.mark.parametrize(
    ("client", "keywords", "kept"),
    [
        ("Halcyon Mutual", ["Halcyon Mutual claims", "halcyon", "HALCYON", "Spark"], ["Spark"]),
        ("Halcyon Mutual", ["halcyonmutual.com", "halcyon_dw", "myHalcyon", "mutual funds"],
         ["mutual funds"]),
        ("The Arc Group", ["arc", "ARC platform", "arc-flow", "search", "architecture"],
         ["search", "architecture"]),
        ("J.P. Morgan Chase",
         ["jpmorgan", "JPMorgan APIs", "JP Morgan", "j.p. morgan", "jpmorgan_dw", "JPMORGANCHASE",
          "Java", "jpeg", "job runs"], ["Java", "jpeg", "job runs"]),
        ("JP Morgan", ["JPMorgan", "jpmorgan.com", "J.P. Morgan", "j p morgan", "Spark", "JPEG"],
         ["Spark", "JPEG"]),
        ("J.D. Power", ["jdpower", "J. D. Power", "Power BI"], ["Power BI"]),
        ("AT&T", ["AT&T billing", "att", "data", "battery"], ["data", "battery"]),
        ("J. Crew", ["jcrew", "J.Crew", "crew scheduling"], ["crew scheduling"]),
        (None, ["halcyon"], ["halcyon"]),
        ("&", ["and", "Spark"], ["and", "Spark"]),
    ],
)  # fmt: skip
def test_keywords_that_hold_the_clients_first_word_are_dropped(client, keywords, kept):
    assert drop_client_keywords(keywords, client) == kept
