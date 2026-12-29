from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Header, Query
from sqlalchemy.orm import Session

from tracepilot import db
from tracepilot.auth import Principal, authenticate
from tracepilot.config import Settings, get_settings


def _session() -> Iterator[Session]:
    with db.transaction() as session:
        yield session


# scope="function" commits before the response is sent, so a client never sees a success status
# for a transaction that then fails to commit.
SessionDep = Annotated[Session, Depends(_session, scope="function")]
SettingsDep = Annotated[Settings, Depends(get_settings)]


def _principal(
    session: SessionDep, authorization: Annotated[str | None, Header()] = None
) -> Principal:
    return authenticate(session, authorization)


PrincipalDep = Annotated[Principal, Depends(_principal)]
LimitDep = Annotated[int, Query(ge=1, le=100)]
OffsetDep = Annotated[int, Query(ge=0)]
