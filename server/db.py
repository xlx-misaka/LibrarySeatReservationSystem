import sqlite3
from contextlib import contextmanager, closing
from pathlib import Path
import config


def connect():
    conn = sqlite3.connect(config.DB, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init():
    with closing(connect()) as conn:
        conn.executescript(Path(__file__).with_name("schema.sql").read_text())


@contextmanager
def transaction():
    with closing(connect()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
