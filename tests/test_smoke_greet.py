from worker.smoke_greet import greet


def test_greet_named() -> None:
    assert greet("Grok") == "Hello, Grok!"


def test_greet_empty() -> None:
    assert greet("") == "Hello, !"


def test_greet_prefix() -> None:
    assert greet("Grok").startswith("Hello, ")
