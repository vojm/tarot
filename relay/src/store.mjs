import { DatabaseSync } from 'node:sqlite';
import fs from 'node:fs';
import path from 'node:path';
import { id, redact } from './util.mjs';

export class Store {
  constructor(directory) {
    this.directory = path.resolve(directory);
    fs.mkdirSync(this.directory, { recursive: true, mode: 0o700 });
    this.lock = path.join(this.directory, 'runtime.lock');
    try { this.fd = fs.openSync(this.lock, 'wx', 0o600); }
    catch (error) {
      if (error.code !== 'EEXIST') throw error;
      let pid;
      try { pid = JSON.parse(fs.readFileSync(this.lock, 'utf8')).pid; } catch { throw new Error('Unreadable runtime lock. Inspect it manually before starting another runtime.'); }
      if (!Number.isInteger(pid) || pid < 1) throw new Error('Invalid runtime lock. Inspect it manually.');
      let alive = true;
      try { process.kill(pid, 0); } catch (e) { if (e.code === 'ESRCH') alive = false; }
      if (alive) throw new Error('This state directory already has a running owner. Stop it before starting another runtime.');
      fs.unlinkSync(this.lock);
      this.fd = fs.openSync(this.lock, 'wx', 0o600);
    }
    fs.writeFileSync(this.fd, JSON.stringify({ pid: process.pid, started: new Date().toISOString() }));
    try {
      this.db = new DatabaseSync(path.join(this.directory, 'relay.sqlite'));
      this.db.exec('PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL; PRAGMA busy_timeout=5000; CREATE TABLE IF NOT EXISTS records (kind TEXT, id TEXT, value TEXT NOT NULL, PRIMARY KEY(kind,id)); CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY AUTOINCREMENT, time TEXT NOT NULL, task TEXT, type TEXT NOT NULL, data TEXT NOT NULL);');
    } catch (error) { fs.closeSync(this.fd); fs.unlinkSync(this.lock); throw error; }
  }
  all(kind) { return this.db.prepare('SELECT value FROM records WHERE kind=? ORDER BY rowid').all(kind).map(r => JSON.parse(r.value)); }
  get(kind, key) { const row = this.db.prepare('SELECT value FROM records WHERE kind=? AND id=?').get(kind, key); return row ? JSON.parse(row.value) : null; }
  put(kind, value) { this.db.prepare('INSERT INTO records(kind,id,value) VALUES(?,?,?) ON CONFLICT(kind,id) DO UPDATE SET value=excluded.value').run(kind, value.id, JSON.stringify(value)); return value; }
  event(type, data = {}, task = null) {
    const time = new Date().toISOString();
    const clean = v => typeof v === 'string' ? redact(v) : Array.isArray(v) ? v.map(clean) : v && typeof v === 'object' ? Object.fromEntries(Object.entries(v).map(([k,x]) => [k,clean(x)])) : v;
    const safe = clean(data);
    const r = this.db.prepare('INSERT INTO events(time,task,type,data) VALUES(?,?,?,?)').run(time, task, type, JSON.stringify(safe));
    return { seq: Number(r.lastInsertRowid), time, task, type, data: safe };
  }
  events(after = 0, task = null) {
    const sql = task ? 'SELECT * FROM events WHERE seq>? AND task=? ORDER BY seq LIMIT 500' : 'SELECT * FROM events WHERE seq>? ORDER BY seq LIMIT 500';
    const rows = task ? this.db.prepare(sql).all(after, task) : this.db.prepare(sql).all(after);
    return rows.map(row => ({ ...row, data: JSON.parse(row.data) }));
  }
  transaction(fn) { this.db.exec('BEGIN IMMEDIATE'); try { const result = fn(); this.db.exec('COMMIT'); return result; } catch (e) { this.db.exec('ROLLBACK'); throw e; } }
  close() { this.db.close(); fs.closeSync(this.fd); fs.unlinkSync(this.lock); }
}
