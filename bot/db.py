"""SQLite storage. All access goes through one lock; booking a slot is a single
transaction that re-checks overlaps, so two clients can never get the same time."""
from __future__ import annotations

import asyncio
import contextlib
import json
import secrets
import time
from typing import Any, AsyncIterator

import aiosqlite

SCHEMA = """
CREATE TABLE IF NOT EXISTS services (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    title     TEXT NOT NULL,
    emoji     TEXT NOT NULL DEFAULT '✂️',
    price     INTEGER NOT NULL CHECK (price >= 0),
    duration  INTEGER NOT NULL CHECK (duration BETWEEN 10 AND 600),
    active    INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS masters (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    name      TEXT NOT NULL,
    bio       TEXT NOT NULL DEFAULT '',
    user_id   INTEGER UNIQUE,
    token     TEXT NOT NULL,
    schedule  TEXT NOT NULL DEFAULT '{}',
    active    INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS master_services (
    master_id  INTEGER NOT NULL,
    service_id INTEGER NOT NULL,
    PRIMARY KEY (master_id, service_id)
);
CREATE TABLE IF NOT EXISTS days_off (
    master_id INTEGER NOT NULL,
    day       TEXT NOT NULL,          -- YYYY-MM-DD in salon timezone
    PRIMARY KEY (master_id, day)
);
CREATE TABLE IF NOT EXISTS clients (
    user_id    INTEGER PRIMARY KEY,
    name       TEXT,
    username   TEXT,
    phone      TEXT,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS bookings (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id   INTEGER NOT NULL,
    master_id   INTEGER NOT NULL,
    service_id  INTEGER NOT NULL,
    start_ts    INTEGER NOT NULL,
    end_ts      INTEGER NOT NULL,
    price       INTEGER NOT NULL,
    status      TEXT NOT NULL DEFAULT 'active',   -- active | done | cancelled | no_show
    cancelled_by TEXT,                             -- client | master | admin
    reminded    TEXT NOT NULL DEFAULT '',          -- reminder hours already handled, e.g. ",24,2"
    feedback    INTEGER NOT NULL DEFAULT 0,        -- 1 = asked
    rating      INTEGER,
    created_at  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS bookings_master ON bookings(master_id, status, start_ts);
CREATE INDEX IF NOT EXISTS bookings_client ON bookings(client_id, status, start_ts);
"""


def now() -> int:
    return int(time.time())


class SlotTaken(Exception):
    pass


class Database:
    def __init__(self, path: str) -> None:
        self.path = path
        self.conn: aiosqlite.Connection | None = None
        self.lock = asyncio.Lock()

    async def connect(self) -> None:
        self.conn = await aiosqlite.connect(self.path, isolation_level=None)
        self.conn.row_factory = aiosqlite.Row
        await self.conn.execute("PRAGMA journal_mode=WAL")
        await self.conn.executescript(SCHEMA)

    async def close(self) -> None:
        if self.conn:
            await self.conn.close()
            self.conn = None

    async def _exec(self, sql: str, args: tuple = ()):
        async with self.lock:
            return await self.conn.execute(sql, args)

    async def _all(self, sql: str, args: tuple = ()):
        async with self.lock:
            return list(await (await self.conn.execute(sql, args)).fetchall())

    async def _one(self, sql: str, args: tuple = ()):
        async with self.lock:
            return await (await self.conn.execute(sql, args)).fetchone()

    @contextlib.asynccontextmanager
    async def tx(self) -> AsyncIterator[aiosqlite.Connection]:
        async with self.lock:
            await self.conn.execute("BEGIN IMMEDIATE")
            try:
                yield self.conn
            except BaseException:
                await self.conn.execute("ROLLBACK")
                raise
            else:
                await self.conn.execute("COMMIT")

    # ---- services ------------------------------------------------------------
    async def services(self, only_active: bool = True):
        where = "WHERE active = 1" if only_active else ""
        return await self._all(f"SELECT * FROM services {where} ORDER BY id")

    async def get_service(self, sid: int):
        return await self._one("SELECT * FROM services WHERE id = ?", (sid,))

    async def add_service(self, title: str, emoji: str, price: int, duration: int) -> int:
        async with self.tx() as c:
            cur = await c.execute("INSERT INTO services (title, emoji, price, duration) VALUES (?, ?, ?, ?)",
                                  (title, emoji, price, duration))
            sid = cur.lastrowid
            # a new service is offered by every master by default
            await c.execute("INSERT INTO master_services SELECT id, ? FROM masters", (sid,))
        return sid

    async def update_service(self, sid: int, **f: Any) -> None:
        keys = [k for k in f if k in {"title", "price", "duration", "active"}]
        if keys:
            await self._exec(f"UPDATE services SET {', '.join(k + ' = ?' for k in keys)} WHERE id = ?",
                             (*[f[k] for k in keys], sid))

    # ---- masters ---------------------------------------------------------------
    async def masters(self, only_active: bool = True, service_id: int | None = None):
        cond, args = [], []
        if only_active:
            cond.append("m.active = 1")
        if service_id is not None:
            cond.append("EXISTS (SELECT 1 FROM master_services ms WHERE ms.master_id = m.id AND ms.service_id = ?)")
            args.append(service_id)
        where = ("WHERE " + " AND ".join(cond)) if cond else ""
        return await self._all(f"SELECT m.* FROM masters m {where} ORDER BY m.id", tuple(args))

    async def get_master(self, mid: int):
        return await self._one("SELECT * FROM masters WHERE id = ?", (mid,))

    async def master_by_user(self, user_id: int):
        return await self._one("SELECT * FROM masters WHERE user_id = ? AND active = 1", (user_id,))

    async def add_master(self, name: str, bio: str, schedule: dict) -> int:
        async with self.tx() as c:
            cur = await c.execute("INSERT INTO masters (name, bio, token, schedule) VALUES (?, ?, ?, ?)",
                                  (name, bio, secrets.token_urlsafe(12), json.dumps(schedule)))
            mid = cur.lastrowid
            await c.execute("INSERT INTO master_services SELECT ?, id FROM services", (mid,))
        return mid

    async def update_master(self, mid: int, **f: Any) -> None:
        if "schedule" in f:
            f["schedule"] = json.dumps(f["schedule"])
        keys = [k for k in f if k in {"name", "bio", "schedule", "active", "user_id"}]
        if keys:
            await self._exec(f"UPDATE masters SET {', '.join(k + ' = ?' for k in keys)} WHERE id = ?",
                             (*[f[k] for k in keys], mid))

    async def link_master(self, token: str, user_id: int):
        """Bind a Telegram account to a master by the one-time invite token."""
        async with self.tx() as c:
            m = await (await c.execute("SELECT * FROM masters WHERE token = ? AND active = 1", (token,))).fetchone()
            if not m:
                return None
            await c.execute("UPDATE masters SET user_id = NULL WHERE user_id = ?", (user_id,))
            await c.execute("UPDATE masters SET user_id = ?, token = ? WHERE id = ?",
                            (user_id, secrets.token_urlsafe(12), m["id"]))  # token is single-use
        return m

    async def master_services(self, mid: int) -> set[int]:
        rows = await self._all("SELECT service_id FROM master_services WHERE master_id = ?", (mid,))
        return {r["service_id"] for r in rows}

    async def toggle_master_service(self, mid: int, sid: int) -> None:
        async with self.tx() as c:
            cur = await c.execute("DELETE FROM master_services WHERE master_id = ? AND service_id = ?", (mid, sid))
            if not cur.rowcount:
                await c.execute("INSERT INTO master_services VALUES (?, ?)", (mid, sid))

    async def days_off(self, mid: int) -> set[str]:
        return {r["day"] for r in await self._all("SELECT day FROM days_off WHERE master_id = ?", (mid,))}

    async def toggle_day_off(self, mid: int, day: str) -> bool:
        async with self.tx() as c:
            cur = await c.execute("DELETE FROM days_off WHERE master_id = ? AND day = ?", (mid, day))
            if cur.rowcount:
                return False
            await c.execute("INSERT INTO days_off VALUES (?, ?)", (mid, day))
            return True

    # ---- clients ---------------------------------------------------------------
    async def upsert_client(self, user_id: int, name: str | None, username: str | None) -> None:
        await self._exec(
            "INSERT INTO clients (user_id, name, username, created_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET name = COALESCE(clients.name, excluded.name), "
            "username = excluded.username", (user_id, name, username, now()))

    async def get_client(self, user_id: int):
        return await self._one("SELECT * FROM clients WHERE user_id = ?", (user_id,))

    async def set_phone(self, user_id: int, phone: str) -> None:
        await self._exec("UPDATE clients SET phone = ? WHERE user_id = ?", (phone, user_id))

    # ---- bookings ----------------------------------------------------------------
    async def busy(self, mid: int, from_ts: int, to_ts: int, exclude: int | None = None) -> list[tuple[int, int]]:
        rows = await self._all(
            "SELECT start_ts, end_ts FROM bookings WHERE master_id = ? AND status = 'active' "
            "AND start_ts < ? AND end_ts > ? AND id IS NOT ?", (mid, to_ts, from_ts, exclude))
        return [(r["start_ts"], r["end_ts"]) for r in rows]

    async def book(self, client_id: int, mid: int, sid: int, start: int, end: int, price: int,
                   max_active: int, replace_id: int | None = None) -> int:
        """Atomically create a booking (optionally replacing an old one = reschedule).
        Raises SlotTaken if the time overlaps another active booking of the master
        or the client already has too many active bookings."""
        async with self.tx() as c:
            clash = await (await c.execute(
                "SELECT 1 FROM bookings WHERE master_id = ? AND status = 'active' AND start_ts < ? AND end_ts > ? "
                "AND id IS NOT ?", (mid, end, start, replace_id))).fetchone()
            if clash:
                raise SlotTaken("slot")
            n = (await (await c.execute(
                "SELECT COUNT(*) FROM bookings WHERE client_id = ? AND status = 'active' AND start_ts > ? "
                "AND id IS NOT ?", (client_id, now(), replace_id))).fetchone())[0]
            if n >= max_active:
                raise SlotTaken("limit")
            if replace_id:
                cur = await c.execute("UPDATE bookings SET status = 'cancelled', cancelled_by = 'reschedule' "
                                      "WHERE id = ? AND client_id = ? AND status = 'active'", (replace_id, client_id))
                if not cur.rowcount:
                    raise SlotTaken("gone")
            cur = await c.execute(
                "INSERT INTO bookings (client_id, master_id, service_id, start_ts, end_ts, price, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)", (client_id, mid, sid, start, end, price, now()))
            return cur.lastrowid

    _B = """SELECT b.*, s.title AS service, s.emoji AS service_emoji, m.name AS master, m.user_id AS master_user,
                   c.name AS client_name, c.username AS client_username, c.phone AS client_phone
            FROM bookings b JOIN services s ON s.id = b.service_id JOIN masters m ON m.id = b.master_id
            LEFT JOIN clients c ON c.user_id = b.client_id"""

    async def get_booking(self, bid: int):
        return await self._one(f"{self._B} WHERE b.id = ?", (bid,))

    async def client_bookings(self, user_id: int):
        return await self._all(f"{self._B} WHERE b.client_id = ? AND b.status = 'active' AND b.end_ts > ? "
                               "ORDER BY b.start_ts", (user_id, now()))

    async def master_bookings(self, mid: int, from_ts: int, to_ts: int):
        return await self._all(f"{self._B} WHERE b.master_id = ? AND b.status IN ('active', 'done', 'no_show') "
                               "AND b.start_ts >= ? AND b.start_ts < ? ORDER BY b.start_ts", (mid, from_ts, to_ts))

    async def all_bookings(self, from_ts: int, to_ts: int):
        return await self._all(f"{self._B} WHERE b.status IN ('active', 'done', 'no_show') "
                               "AND b.start_ts >= ? AND b.start_ts < ? ORDER BY b.start_ts, m.id", (from_ts, to_ts))

    async def cancel(self, bid: int, by: str) -> bool:
        cur = await self._exec("UPDATE bookings SET status = 'cancelled', cancelled_by = ? "
                               "WHERE id = ? AND status = 'active'", (by, bid))
        return bool(cur.rowcount)

    async def set_status(self, bid: int, status: str) -> bool:
        cur = await self._exec("UPDATE bookings SET status = ? WHERE id = ? AND status IN ('active', 'done', 'no_show')",
                               (status, bid))
        return bool(cur.rowcount)

    async def upcoming(self, until_ts: int):
        return await self._all(f"{self._B} WHERE b.status = 'active' AND b.start_ts > ? AND b.start_ts <= ?",
                               (now(), until_ts))

    async def mark_reminded(self, bid: int, hours: int) -> bool:
        """True only for the first caller (no duplicate reminders)."""
        tag = f",{hours},"
        cur = await self._exec(
            "UPDATE bookings SET reminded = reminded || ? WHERE id = ? AND instr(reminded || ',', ?) = 0",
            (tag.rstrip(","), bid, tag))
        return bool(cur.rowcount)

    async def finished(self):
        """Visits that ended over an hour ago and haven't been closed yet."""
        return await self._all(f"{self._B} WHERE b.status = 'active' AND b.end_ts < ?", (now() - 3600,))

    async def close_visit(self, bid: int) -> bool:
        cur = await self._exec("UPDATE bookings SET status = 'done', feedback = 1 WHERE id = ? AND status = 'active'",
                               (bid,))
        return bool(cur.rowcount)

    async def rate(self, bid: int, client_id: int, rating: int) -> bool:
        cur = await self._exec("UPDATE bookings SET rating = ? WHERE id = ? AND client_id = ? AND status = 'done' "
                               "AND rating IS NULL", (rating, bid, client_id))
        return bool(cur.rowcount)

    async def stats(self, from_ts: int):
        rows = await self._all(
            "SELECT status, COUNT(*) AS n, COALESCE(SUM(price), 0) AS sum FROM bookings WHERE created_at >= ? "
            "GROUP BY status", (from_ts,))
        by = {r["status"]: (r["n"], r["sum"]) for r in rows}
        masters = await self._all(
            "SELECT m.name, COUNT(b.id) AS n, ROUND(AVG(b.rating), 1) AS rating FROM masters m "
            "LEFT JOIN bookings b ON b.master_id = m.id AND b.status IN ('active', 'done') AND b.created_at >= ? "
            "WHERE m.active = 1 GROUP BY m.id ORDER BY n DESC", (from_ts,))
        clients = await self._one("SELECT COUNT(*) AS n FROM clients")
        return {"by": by, "masters": masters, "clients": clients["n"]}
