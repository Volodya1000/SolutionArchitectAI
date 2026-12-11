from sqlalchemy import URL

from solution_architect_ai.config.models import DatabaseSettings
from solution_architect_ai.config.settings import Settings


def database_url(settings: Settings) -> URL:
    db: DatabaseSettings = settings.database
    return URL.create(
        "postgresql+psycopg",
        username=db.user,
        password=db.credentials.password.get_secret_value(),
        host=db.host,
        port=db.port,
        database=db.database,
    )
