import os
import logging
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker
from app.config import settings  # read env via pydantic

# Ensure data folder exists
db_path = settings.database_url.replace("sqlite:///", "")
data_dir = os.path.dirname(db_path)
if not os.path.exists(data_dir):
    os.makedirs(data_dir, exist_ok=True)
    logging.info(f"Created data directory at {data_dir}")

# Create engine
engine = create_engine(
    settings.database_url,
    connect_args={"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# FastAPI dependency
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# Create tables at startup
def init_db():
    from app.models import Base
    Base.metadata.create_all(bind=engine)
    inspector = inspect(engine)
    logging.info(f"Tables in DB after init: {inspector.get_table_names()}")

init_db()
