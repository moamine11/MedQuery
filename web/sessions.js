// Zero-dependency persistent conversation store backed by Node's built-in node:sqlite.
// Set DALIL_DB_PATH to a writable path outside Git for persistence across restarts;
// defaults to ':memory:' when unset (or if the filesystem is read-only).

import { DatabaseSync } from 'node:sqlite';

const MAX_CONVERSATIONS = 30;
const MAX_MESSAGES = 80;

export function createSessionStore(dbPath = process.env.DALIL_DB_PATH || ':memory:') {
  let db;
  let persistent = false;
  try {
    db = new DatabaseSync(dbPath);
    persistent = dbPath !== ':memory:';
  } catch (err) {
    console.warn(`[dalil] SQLite path "${dbPath}" unavailable (${err.message}); using in-memory store`);
    db = new DatabaseSync(':memory:');
  }

  db.exec(`
    PRAGMA journal_mode = WAL;
    CREATE TABLE IF NOT EXISTS conversations (
      session_id TEXT NOT NULL,
      id TEXT NOT NULL,
      title TEXT NOT NULL,
      topic TEXT,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      messages_json TEXT NOT NULL,
      PRIMARY KEY (session_id, id)
    );
    CREATE INDEX IF NOT EXISTS idx_conv_session_updated
      ON conversations (session_id, updated_at DESC);
  `);

  const stmtList = db.prepare(
    'SELECT id, title, created_at, updated_at, messages_json FROM conversations WHERE session_id = ? ORDER BY updated_at DESC'
  );
  const stmtGet = db.prepare(
    'SELECT id, title, topic, created_at, updated_at, messages_json FROM conversations WHERE session_id = ? AND id = ?'
  );
  const stmtUpsert = db.prepare(`
    INSERT INTO conversations (session_id, id, title, topic, created_at, updated_at, messages_json)
    VALUES (?, ?, ?, ?, ?, ?, ?)
    ON CONFLICT(session_id, id) DO UPDATE SET
      title = excluded.title,
      topic = excluded.topic,
      updated_at = excluded.updated_at,
      messages_json = excluded.messages_json
  `);
  const stmtTrim = db.prepare(`
    DELETE FROM conversations
    WHERE session_id = ? AND id NOT IN (
      SELECT id FROM conversations WHERE session_id = ? ORDER BY updated_at DESC LIMIT ?
    )
  `);
  const stmtDelete = db.prepare('DELETE FROM conversations WHERE session_id = ? AND id = ?');

  return {
    persistent,
    path: persistent ? dbPath : ':memory:',

    list(sid) {
      return stmtList.all(sid).map((r) => ({
        id: r.id,
        title: r.title,
        created_at: r.created_at,
        updated_at: r.updated_at,
        message_count: JSON.parse(r.messages_json).length,
      }));
    },

    get(sid, id) {
      const r = stmtGet.get(sid, id);
      if (!r) return null;
      return {
        id: r.id,
        title: r.title,
        topic: r.topic || null,
        created_at: r.created_at,
        updated_at: r.updated_at,
        messages: JSON.parse(r.messages_json),
      };
    },

    save(sid, conv) {
      const msgs = conv.messages.length > MAX_MESSAGES ? conv.messages.slice(-MAX_MESSAGES) : conv.messages;
      stmtUpsert.run(sid, conv.id, conv.title, conv.topic || null, conv.created_at, conv.updated_at, JSON.stringify(msgs));
      stmtTrim.run(sid, sid, MAX_CONVERSATIONS);
    },

    remove(sid, id) {
      const info = stmtDelete.run(sid, id);
      return info.changes > 0;
    },
  };
}
