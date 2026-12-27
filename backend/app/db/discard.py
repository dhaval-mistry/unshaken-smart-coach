"""Private, separately provisioned database capability for draft discard."""

import os

from sqlalchemy.engine import make_url

from app.db.config import database_url
from app.db.readiness import DatabaseReadiness


def discard_resource():
    """Create the dedicated one-connection pool only for the approved login and target."""
    try:
        value = os.environ.get('DATABASE_DISCARD_URL')
        if not value:
            return None
        url = make_url(value)
        if url.drivername == 'postgresql':
            url = url.set(drivername='postgresql+psycopg')
        main = database_url()
        if (url.drivername != 'postgresql+psycopg' or url.username != 'usc_discard_executor'
            or (url.host, url.port or 5432, url.database) != (main.host, main.port or 5432, main.database)):
            return None
        return DatabaseReadiness(url, pool_size=1)
    except (TypeError, ValueError):
        return None
