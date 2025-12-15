import json
import asyncio
from abc import ABC, abstractmethod
from typing import Any
from concurrent.futures import ThreadPoolExecutor
import logging

from src.config import DATABASE_URL, STATE_VERSION, get_default_state

logger = logging.getLogger(__name__)

_executor = ThreadPoolExecutor(max_workers=4)

_user_locks: dict[int, asyncio.Lock] = {}


def get_user_lock(user_id: int) -> asyncio.Lock:
    if user_id not in _user_locks:
        _user_locks[user_id] = asyncio.Lock()
    return _user_locks[user_id]


def migrate_state(state: dict) -> dict:
    current_version = state.get("state_version", 0)
    
    if current_version < 1:
        if "dedupe" not in state:
            state["dedupe"] = {
                "processed_message_ids": [],
                "processed_voice_file_ids": []
            }
        if "snooze_until_iso" not in state:
            state["snooze_until_iso"] = None
        state["state_version"] = 1
    
    return state


class StorageBackend(ABC):
    @abstractmethod
    async def get_state(self, user_id: int) -> dict | None:
        pass
    
    @abstractmethod
    async def save_state(self, user_id: int, state: dict) -> bool:
        pass
    
    @abstractmethod
    async def delete_state(self, user_id: int) -> bool:
        pass
    
    @abstractmethod
    async def list_users(self) -> list[int]:
        pass


class PostgresBackend(StorageBackend):
    def __init__(self, database_url: str):
        self.database_url = database_url
        self._initialized = False
        self._init_lock = asyncio.Lock()
    
    def _sync_ensure_table(self):
        if self._initialized:
            return
        
        import psycopg2
        conn = None
        cur = None
        try:
            conn = psycopg2.connect(self.database_url)
            cur = conn.cursor()
            cur.execute("""
                CREATE TABLE IF NOT EXISTS user_states (
                    user_id BIGINT PRIMARY KEY,
                    state_json JSONB NOT NULL,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            conn.commit()
            self._initialized = True
            logger.info("PostgreSQL table initialized")
        except Exception as e:
            logger.error(f"Failed to initialize PostgreSQL: {e}")
            raise
        finally:
            if cur:
                cur.close()
            if conn:
                conn.close()
    
    async def _ensure_table(self):
        if self._initialized:
            return
        async with self._init_lock:
            if self._initialized:
                return
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(_executor, self._sync_ensure_table)
    
    def _sync_get_state(self, user_id: int) -> dict | None:
        import psycopg2
        conn = None
        cur = None
        try:
            conn = psycopg2.connect(self.database_url)
            cur = conn.cursor()
            cur.execute("SELECT state_json FROM user_states WHERE user_id = %s", (user_id,))
            row = cur.fetchone()
            
            if row:
                state = row[0] if isinstance(row[0], dict) else json.loads(row[0])
                return migrate_state(state)
            return None
        except Exception as e:
            logger.error(f"Failed to get state for user {user_id}: {e}")
            return None
        finally:
            if cur:
                cur.close()
            if conn:
                conn.close()
    
    async def get_state(self, user_id: int) -> dict | None:
        await self._ensure_table()
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(_executor, self._sync_get_state, user_id)
    
    def _sync_save_state(self, user_id: int, state: dict) -> bool:
        import psycopg2
        conn = None
        cur = None
        try:
            conn = psycopg2.connect(self.database_url)
            cur = conn.cursor()
            cur.execute("""
                INSERT INTO user_states (user_id, state_json, updated_at)
                VALUES (%s, %s, CURRENT_TIMESTAMP)
                ON CONFLICT (user_id) 
                DO UPDATE SET state_json = EXCLUDED.state_json, updated_at = CURRENT_TIMESTAMP
            """, (user_id, json.dumps(state)))
            conn.commit()
            return True
        except Exception as e:
            logger.error(f"Failed to save state for user {user_id}: {e}")
            return False
        finally:
            if cur:
                cur.close()
            if conn:
                conn.close()
    
    async def save_state(self, user_id: int, state: dict) -> bool:
        await self._ensure_table()
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(_executor, self._sync_save_state, user_id, state)
    
    def _sync_delete_state(self, user_id: int) -> bool:
        import psycopg2
        conn = None
        cur = None
        try:
            conn = psycopg2.connect(self.database_url)
            cur = conn.cursor()
            cur.execute("DELETE FROM user_states WHERE user_id = %s", (user_id,))
            conn.commit()
            return True
        except Exception as e:
            logger.error(f"Failed to delete state for user {user_id}: {e}")
            return False
        finally:
            if cur:
                cur.close()
            if conn:
                conn.close()
    
    async def delete_state(self, user_id: int) -> bool:
        await self._ensure_table()
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(_executor, self._sync_delete_state, user_id)
    
    def _sync_list_users(self) -> list[int]:
        import psycopg2
        conn = None
        cur = None
        try:
            conn = psycopg2.connect(self.database_url)
            cur = conn.cursor()
            cur.execute("SELECT user_id FROM user_states")
            rows = cur.fetchall()
            return [row[0] for row in rows]
        except Exception as e:
            logger.error(f"Failed to list users: {e}")
            return []
        finally:
            if cur:
                cur.close()
            if conn:
                conn.close()
    
    async def list_users(self) -> list[int]:
        await self._ensure_table()
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(_executor, self._sync_list_users)


class KVBackend(StorageBackend):
    def __init__(self):
        self._db = None
    
    def _get_db(self):
        if self._db is None:
            try:
                from replit import db
                self._db = db
            except ImportError:
                logger.warning("Replit KV not available, using in-memory dict")
                self._db = {}
        return self._db
    
    def _key(self, user_id: int) -> str:
        return f"user_state_{user_id}"
    
    async def get_state(self, user_id: int) -> dict | None:
        db = self._get_db()
        key = self._key(user_id)
        try:
            if key in db:
                data = db[key]
                state = json.loads(data) if isinstance(data, str) else dict(data)
                return migrate_state(state)
            return None
        except Exception as e:
            logger.error(f"KV get failed for user {user_id}: {e}")
            return None
    
    async def save_state(self, user_id: int, state: dict) -> bool:
        db = self._get_db()
        key = self._key(user_id)
        try:
            db[key] = json.dumps(state)
            return True
        except Exception as e:
            logger.error(f"KV save failed for user {user_id}: {e}")
            return False
    
    async def delete_state(self, user_id: int) -> bool:
        db = self._get_db()
        key = self._key(user_id)
        try:
            if key in db:
                del db[key]
            return True
        except Exception as e:
            logger.error(f"KV delete failed for user {user_id}: {e}")
            return False
    
    async def list_users(self) -> list[int]:
        db = self._get_db()
        try:
            users = []
            prefix = "user_state_"
            for key in db.keys():
                if key.startswith(prefix):
                    try:
                        user_id = int(key[len(prefix):])
                        users.append(user_id)
                    except ValueError:
                        pass
            return users
        except Exception as e:
            logger.error(f"KV list users failed: {e}")
            return []


class Storage:
    def __init__(self):
        if DATABASE_URL:
            logger.info("Using PostgreSQL backend")
            self._backend: StorageBackend = PostgresBackend(DATABASE_URL)
        else:
            logger.info("Using Replit KV backend (DATABASE_URL not set)")
            self._backend: StorageBackend = KVBackend()
    
    async def get_state(self, user_id: int, chat_id: int | None = None) -> dict:
        async with get_user_lock(user_id):
            state = await self._backend.get_state(user_id)
            if state is None:
                state = get_default_state(user_id, chat_id or user_id)
                await self._backend.save_state(user_id, state)
            return state
    
    async def save_state(self, user_id: int, state: dict) -> bool:
        async with get_user_lock(user_id):
            return await self._backend.save_state(user_id, state)
    
    async def update_state(self, user_id: int, chat_id: int | None, updater: callable) -> dict:
        async with get_user_lock(user_id):
            state = await self._backend.get_state(user_id)
            if state is None:
                state = get_default_state(user_id, chat_id or user_id)
            
            state = updater(state)
            await self._backend.save_state(user_id, state)
            return state
    
    async def is_message_processed(self, user_id: int, message_id: int) -> bool:
        state = await self.get_state(user_id)
        return message_id in state.get("dedupe", {}).get("processed_message_ids", [])
    
    async def is_voice_processed(self, user_id: int, file_unique_id: str) -> bool:
        state = await self.get_state(user_id)
        return file_unique_id in state.get("dedupe", {}).get("processed_voice_file_ids", [])
    
    async def mark_message_processed(self, user_id: int, message_id: int, chat_id: int | None = None) -> None:
        def updater(state: dict) -> dict:
            if "dedupe" not in state:
                state["dedupe"] = {"processed_message_ids": [], "processed_voice_file_ids": []}
            ids = state["dedupe"]["processed_message_ids"]
            if message_id not in ids:
                ids.append(message_id)
                if len(ids) > 1000:
                    state["dedupe"]["processed_message_ids"] = ids[-500:]
            return state
        await self.update_state(user_id, chat_id, updater)
    
    async def mark_voice_processed(self, user_id: int, file_unique_id: str, chat_id: int | None = None) -> None:
        def updater(state: dict) -> dict:
            if "dedupe" not in state:
                state["dedupe"] = {"processed_message_ids": [], "processed_voice_file_ids": []}
            ids = state["dedupe"]["processed_voice_file_ids"]
            if file_unique_id not in ids:
                ids.append(file_unique_id)
                if len(ids) > 500:
                    state["dedupe"]["processed_voice_file_ids"] = ids[-250:]
            return state
        await self.update_state(user_id, chat_id, updater)
    
    async def list_users(self) -> list[int]:
        return await self._backend.list_users()
    
    async def delete_state(self, user_id: int) -> bool:
        async with get_user_lock(user_id):
            return await self._backend.delete_state(user_id)


storage = Storage()
