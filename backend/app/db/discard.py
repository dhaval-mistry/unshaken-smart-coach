"""Private connections for separately provisioned database capabilities."""

import os

from sqlalchemy.engine import make_url

from app.db.config import database_url
from app.db.readiness import DatabaseReadiness


def discard_resource():
    """Build the dedicated workout Discard pool."""
    return _restricted_resource('DATABASE_DISCARD_URL', 'usc_discard_executor')


def template_delete_resource():
    """Build the dedicated personal template deletion pool."""
    return _restricted_resource('DATABASE_TEMPLATE_DELETE_URL', 'usc_template_delete_executor')


def _restricted_resource(setting, login):
    """Create a one-connection pool for the named login on the application target."""
    try:
        value = os.environ.get(setting)
        if not value:
            return None
        url = make_url(value)
        if url.drivername == 'postgresql':
            url = url.set(drivername='postgresql+psycopg')
        main = database_url()
        if (url.drivername != 'postgresql+psycopg' or url.username != login
            or (url.host, url.port or 5432, url.database) != (main.host, main.port or 5432, main.database)):
            return None
        return DatabaseReadiness(url, pool_size=1)
    except (TypeError, ValueError):
        return None
