"""Create tables if they don't exist. Safe to run on every deploy."""

from app.config import get_settings
from app.db import make_engine
from app.models import Base


def main() -> None:
    engine = make_engine(get_settings().database_url)
    Base.metadata.create_all(engine)
    print("tables ready:", ", ".join(sorted(Base.metadata.tables)))


if __name__ == "__main__":
    main()
