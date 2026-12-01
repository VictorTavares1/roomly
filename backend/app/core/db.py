import os

from sqlalchemy import create_engine

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://roomly:roomly_dev@localhost:5432/roomly",
)

engine = create_engine(DATABASE_URL)