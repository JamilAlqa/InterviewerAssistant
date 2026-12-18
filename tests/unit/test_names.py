import pytest

from app.roles.names import names_client, scrub_client_name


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
