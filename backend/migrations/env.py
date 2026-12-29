from alembic import context

from tracepilot.db import get_engine
from tracepilot.models import Base

with get_engine().connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
