from alembic import context

from apihub.db import Base
from apihub import models  # noqa: F401  注册所有表

connection = context.config.attributes["connection"]
context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
with context.begin_transaction():
    context.run_migrations()
