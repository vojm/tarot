import { EventEmitter } from 'node:events';
import { launch } from './process.mjs';
import { RelayError, limitError } from './util.mjs';

export class CodexConnection extends EventEmitter {
  constructor(executable, args, options) {
    super(); this.nextId = 1; this.pending = new Map(); this.dead = false;
    this.running = launch(executable, args, { ...options, onLine:line => this.line(line) });
    this.running.done.then(result => this.fail(new RelayError('Codex app-server exited: ' + result.stderr.slice(0,2000), 'process')), error => this.fail(error));
  }
  send(value) { if (this.dead) throw new RelayError('Codex transport closed.', 'process'); this.running.child.stdin.write(JSON.stringify(value)+'\n'); }
  line(line) {
    let value;
    try { value = JSON.parse(line); } catch { throw new RelayError('Codex wrote a non-JSON protocol frame.', 'protocol'); }
    if (value.id !== undefined && !value.method) {
      const request = this.pending.get(value.id);
      if (!request) return;
      clearTimeout(request.timer); this.pending.delete(value.id);
      if (value.error) request.reject(new RelayError(JSON.stringify(value.error), limitError(value.error) ? 'quota' : 'protocol'));
      else request.resolve(value.result);
    } else if (value.id !== undefined && value.method) {
      // The proposal-only adapter never grants escalation, app, MCP, or dynamic-tool requests.
      this.send({ id:value.id, error:{ code:-32601, message:'Relay does not grant agent tool/permission escalation in proposal-only mode.' } });
      this.emit('blockedRequest', { method:value.method });
    } else if (value.method) this.emit('notification', value);
  }
  request(method, params = {}, timeout = 30_000) {
    if (this.dead) return Promise.reject(new RelayError('Codex transport closed.', 'process'));
    const key = this.nextId++;
    return new Promise((resolve,reject) => {
      const timer = setTimeout(() => { this.pending.delete(key); reject(new RelayError('Codex request timed out: '+method, 'timeout')); this.running.stop(); }, timeout);
      this.pending.set(key, {resolve,reject,timer});
      try { this.send({ id:key, method, params }); } catch(error) { clearTimeout(timer); this.pending.delete(key); reject(error); }
    });
  }
  fail(error) {
    if (this.dead) return; this.dead = true;
    for (const request of this.pending.values()) { clearTimeout(request.timer); request.reject(error); }
    this.pending.clear(); this.emit('ended', error);
  }
  async close() { this.running.stop(); try { await this.running.done; } catch {} }
}
