import threading
import time
from collections.abc import Callable
from typing import Any

import jwt

from app.config import settings

USER = "00000000-0000-0000-0000-000000000001"
FAMILY = "00000000-0000-0000-0000-0000000000f1"


def make_token(secret: str | None = None, algorithm: str = "HS256", **claims: Any) -> str:
    """A token like user-service's create_access_token(). A claim set to None is left out."""
    now = int(time.time())
    payload = {
        "sub": USER, "family_id": FAMILY, "role": "admin",
        "typ": "access", "iat": now, "exp": now + 3600,
    } | claims
    payload = {name: value for name, value in payload.items() if value is not None}
    key = settings.jwt_secret.get_secret_value() if secret is None else secret
    return jwt.encode(payload, key, algorithm=algorithm)


def auth(**claims: Any) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_token(**claims)}"}


# The `client` fixture sends DEFAULT_USER unless a request passes other headers.
DEFAULT_USER = auth()
OTHER_FAMILY = auth(family_id="00000000-0000-0000-0000-0000000000f2")
ALICE_ID = "00000000-0000-0000-0000-0000000000a1"
ALICE = auth(sub=ALICE_ID, role="member")  # the same family as the default user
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
