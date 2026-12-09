"""Imports every ORM model module so `Base.metadata` lists all tables.

Alembic's environment and the migration drift test import this module; add each
new module's `models` here when it is created.
"""

import app.modules.identity.models
import app.modules.reporting.models  # noqa: F401
