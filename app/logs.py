"""Logging an error without what it says."""


class MessageLeftOut(Exception):
    """Stands in for an error in a log. Its text is the type of that error."""


def without_messages(err: BaseException) -> MessageLeftOut:
    """The error and those it came from, for `exc_info`: types and tracebacks, no messages.

    Messages quote values: pydantic the input, asyncpg the argument, Postgres the whole row. Any of
    them can be what a candidate said. For a database error the SQLSTATE and constraint are kept.
    """
    said = type(err).__name__
    for name in ("sqlstate", "constraint_name"):
        if value := getattr(err, name, None):
            said += f", {name} {value}"
    safe = MessageLeftOut(said).with_traceback(err.__traceback__)
    before = err.__cause__ or (None if err.__suppress_context__ else err.__context__)
    if before is not None:
        safe.__cause__ = without_messages(before)
    return safe
