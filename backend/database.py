"""Database layer (SQLAlchemy).

Uses PostgreSQL when DATABASE_URL is set, e.g.
    postgresql+psycopg2://user:password@localhost:5432/retirewise
    (or a Supabase "Session pooler" connection string)
and falls back to a local SQLite file so the prototype runs with zero setup.
"""
import os
from datetime import datetime, timezone

from dotenv import load_dotenv
from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, String, create_engine, text
from sqlalchemy.orm import declarative_base, relationship, sessionmaker

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL") or "sqlite:///./retirewise.db"
# Hosts like Render give URLs such as "postgres://..." or "postgresql://..."
# with no driver named. Point them at psycopg2, the driver in requirements.txt.
for prefix in ("postgres://", "postgresql://"):
    if DATABASE_URL.startswith(prefix):
        DATABASE_URL = "postgresql+psycopg2://" + DATABASE_URL[len(prefix):]
IS_SQLITE = DATABASE_URL.startswith("sqlite")

if IS_SQLITE:
    engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
else:
    engine = create_engine(
        DATABASE_URL,
        pool_pre_ping=True,   # replace connections the server closed (e.g. while the app slept)
        pool_recycle=300,     # and don't keep any connection longer than 5 minutes
        pool_size=3,          # stay well under hosted databases' connection limits
        max_overflow=2,
    )
SessionLocal = sessionmaker(bind=engine, autoflush=False)
Base = declarative_base()


def utcnow():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(30), unique=True, nullable=False, index=True)  # stored lowercase
    password_hash = Column(String(255), nullable=False)                     # never the real password
    plan = Column(String(20), nullable=False, default="free")               # "free" or "premium"
    created_at = Column(DateTime, default=utcnow)

    scenarios = relationship("Scenario", back_populates="user", cascade="all, delete-orphan")


class AuthSession(Base):
    """A logged-in session. Only a hash of the token is stored."""
    __tablename__ = "auth_sessions"
    id = Column(Integer, primary_key=True)
    token_hash = Column(String(64), unique=True, nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    expires_at = Column(DateTime, nullable=False)

    user = relationship("User")


class Scenario(Base):
    # New table name: scenarios now belong to a user. (The older "scenarios"
    # table, from before accounts existed, is simply no longer used.)
    __tablename__ = "saved_scenarios"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    inputs = Column(JSON, nullable=False)
    created_at = Column(DateTime, default=utcnow)

    user = relationship("User", back_populates="scenarios")


def init_db():
    Base.metadata.create_all(bind=engine)
    if engine.dialect.name == "postgresql":
        # Supabase publishes tables in the "public" schema through its web API.
        # Row Level Security with no policies blocks that API from reading them,
        # while this app (which connects as the tables' owner) is unaffected.
        with engine.begin() as conn:
            for table in Base.metadata.sorted_tables:
                conn.execute(text(f'ALTER TABLE "{table.name}" ENABLE ROW LEVEL SECURITY'))


def get_db():
    """FastAPI dependency: one session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
