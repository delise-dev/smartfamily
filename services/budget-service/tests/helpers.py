import threading
from collections.abc import Callable
from typing import Any

from app.auth import DEV_FAMILY_ID, DEV_USER_ID

USER = str(DEV_USER_ID)
FAMILY = str(DEV_FAMILY_ID)
OTHER_FAMILY = {"X-Family-Id": "00000000-0000-0000-0000-0000000000f2"}
ALICE_ID = "00000000-0000-0000-0000-0000000000a1"
ALICE = {"X-User-Id": ALICE_ID}
MISSING_ID = "00000000-0000-0000-0000-000000000099"


def at_once(*calls: Callable[[], Any]) -> list[Any]:
    """Run the calls in parallel threads, starting together; return their results in order."""
    barrier = threading.Barrier(len(calls))
    results: list[Any] = [None] * len(calls)

    def run(i: int, call: Callable[[], Any]) -> None:
        barrier.wait()
        results[i] = call()

    threads = [threading.Thread(target=run, args=(i, call)) for i, call in enumerate(calls)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results
