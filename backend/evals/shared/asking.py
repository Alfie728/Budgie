"""Call a judge, with one more try when the call itself failed."""

from collections.abc import Callable

from budgie import llm

WORKERS = 8
# The call failed, so nothing was measured. Any other failure is the model's own (decision 133).
TRANSPORT: set[llm.Failure] = {"timeout", "provider"}


def attempt[T, R](call: Callable[[T], R], item: T) -> R | llm.Failure:
    """Run a transport failure again once, as decision 133 does for the tagger."""
    failure: llm.Failure = "provider"
    for _ in range(2):
        try:
            return call(item)
        except llm.BatchFailure as error:
            failure = error.kind
            if failure not in TRANSPORT:
                break
    return failure
