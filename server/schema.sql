PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS reservations(
 id INTEGER PRIMARY KEY, seat_id INTEGER DEFAULT 1 CHECK(seat_id=1),
 card_uid TEXT NOT NULL, start REAL NOT NULL, end REAL NOT NULL CHECK(end>start),
 status TEXT DEFAULT 'pending' CHECK(status IN ('pending','used','expired')));
CREATE TABLE IF NOT EXISTS sessions(
 id INTEGER PRIMARY KEY, seat_id INTEGER DEFAULT 1 CHECK(seat_id=1),
 card_uid TEXT NOT NULL, reservation_id INTEGER REFERENCES reservations(id),
 start REAL NOT NULL, deadline REAL NOT NULL, seated INTEGER DEFAULT 0, away_since REAL, end REAL, reason TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS one_active ON sessions(seat_id) WHERE end IS NULL;
CREATE TABLE IF NOT EXISTS seat_readings(
 id INTEGER PRIMARY KEY, seat_id INTEGER DEFAULT 1, ts REAL NOT NULL,
 distance_cm REAL, valid INTEGER, occupied INTEGER, online INTEGER, uptime_ms INTEGER, indicator TEXT);
CREATE TABLE IF NOT EXISTS events(
 id INTEGER PRIMARY KEY, seat_id INTEGER DEFAULT 1, ts REAL NOT NULL,
 old_state TEXT, new_state TEXT, reason TEXT, event_id TEXT UNIQUE, card_uid TEXT, ack TEXT);
CREATE TABLE IF NOT EXISTS seat(
 id INTEGER PRIMARY KEY CHECK(id=1), state TEXT DEFAULT 'VERIFY', online INTEGER DEFAULT 0,
 failures INTEGER DEFAULT 0, last_sample REAL, uptime INTEGER, physical INTEGER,
 candidate INTEGER, streak INTEGER DEFAULT 0, valid INTEGER DEFAULT 0, actual TEXT,
 a TEXT DEFAULT 'A001', b TEXT DEFAULT 'B002');
INSERT OR IGNORE INTO seat(id) VALUES(1);
