/**
 * Couche de persistance des documents compatible Render Free.
 *
 * - Si DATABASE_URL est défini : utilise PostgreSQL (Neon, Supabase, Render Postgres).
 * - Sinon : utilise un stockage en mémoire (idéal en local sans base externe).
 */

import pg from "pg";

const { Pool } = pg;

export class DocumentStore {
  constructor({ databaseUrl = process.env.DATABASE_URL } = {}) {
    this.databaseUrl = databaseUrl ? databaseUrl.trim() : "";
    this.mode = this.databaseUrl ? "postgres" : "memory";
    this.pool = null;
    this.memoryMap = new Map();
  }

  async init() {
    if (this.mode !== "postgres") {
      return;
    }

    const useSsl =
      !this.databaseUrl.includes("localhost") &&
      !this.databaseUrl.includes("127.0.0.1");

    this.pool = new Pool({
      connectionString: this.databaseUrl,
      ssl: useSsl ? { rejectUnauthorized: false } : false,
      max: 5,
      idleTimeoutMillis: 30_000,
      connectionTimeoutMillis: 10_000,
    });

    await this.pool.query(`
      CREATE TABLE IF NOT EXISTS documents (
        id TEXT PRIMARY KEY,
        content TEXT NOT NULL DEFAULT '',
        history JSONB NOT NULL DEFAULT '[]'::jsonb,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
      );
    `);
  }

  async getDocument(docId) {
    if (this.mode === "postgres") {
      const res = await this.pool.query(
        "SELECT id, content, history, updated_at FROM documents WHERE id = $1",
        [docId]
      );
      if (res.rowCount === 0) return null;
      const row = res.rows[0];
      return {
        id: row.id,
        content: row.content,
        history: Array.isArray(row.history) ? row.history : [],
        updatedAt: row.updated_at,
      };
    }

    return this.memoryMap.get(docId) || null;
  }

  async createDocument(docId, initialContent = "") {
    const existing = await this.getDocument(docId);
    if (existing) return existing;

    const record = {
      id: docId,
      content: initialContent,
      history: [],
      updatedAt: new Date().toISOString(),
    };

    if (this.mode === "postgres") {
      await this.pool.query(
        `INSERT INTO documents (id, content, history)
         VALUES ($1, $2, $3::jsonb)
         ON CONFLICT (id) DO NOTHING`,
        [docId, initialContent, JSON.stringify([])]
      );
      return (await this.getDocument(docId)) || record;
    }

    this.memoryMap.set(docId, record);
    return record;
  }

  async getOrCreateDocument(docId) {
    const existing = await this.getDocument(docId);
    if (existing) return existing;
    return this.createDocument(docId, "");
  }

  async saveDocument(docId, content, history) {
    if (this.mode === "postgres") {
      await this.pool.query(
        `INSERT INTO documents (id, content, history, updated_at)
         VALUES ($1, $2, $3::jsonb, NOW())
         ON CONFLICT (id) DO UPDATE SET
           content = EXCLUDED.content,
           history = EXCLUDED.history,
           updated_at = NOW()`,
        [docId, content, JSON.stringify(history)]
      );
      return;
    }

    this.memoryMap.set(docId, {
      id: docId,
      content,
      history: [...history],
      updatedAt: new Date().toISOString(),
    });
  }

  async close() {
    if (this.pool) {
      await this.pool.end();
      this.pool = null;
    }
  }
}
