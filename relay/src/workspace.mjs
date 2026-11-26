import fs from 'node:fs';
import path from 'node:path';
import { hash, RelayError } from './util.mjs';

const excludedDirs = new Set(['.git', '.codex', '.claude', '.ssh', '.aws', '.azure', '.config', 'node_modules', '.venv', 'venv', '__pycache__', '.cache', 'coverage', 'dist', 'build', '.next']);
const forbidden = /(^|\/)(\.git|\.codex|\.claude|\.ssh|\.aws|\.azure|\.config)(\/|$)|(^|\/)(\.env(?:\..*)?|\.mcp\.json|credentials(?:\..*)?|auth\.json|id_rsa|id_ed25519)$/i;
const windowsReserved = /^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?$/i;

export function relativePath(name) {
  if (typeof name !== 'string' || !name || name.length > 220 || name.normalize('NFC') !== name
    || name.includes('\\') || /[\x00-\x1f\x7f<>:"|?*]/.test(name) || path.posix.isAbsolute(name)) throw new RelayError('Invalid project-relative path.', 'policy');
  const segments = name.split('/');
  if (segments.some(p => !p || p === '.' || p === '..' || /[ .]$/.test(p) || windowsReserved.test(p))) throw new RelayError('Unsafe or Windows-incompatible path.', 'policy');
  if (forbidden.test(name)) throw new RelayError('Credentials and agent configuration paths are outside the workflow write surface.', 'policy');
  return name;
}
export function safePath(root, relative) {
  relativePath(relative);
  const resolvedRoot = fs.realpathSync(root);
  const dest = path.join(resolvedRoot, ...relative.split('/'));
  let cursor = resolvedRoot;
  for (const part of relative.split('/')) {
    cursor = path.join(cursor, part);
    try { if (fs.lstatSync(cursor).isSymbolicLink()) throw new RelayError('Symbolic links and junctions are not supported.', 'policy'); }
    catch(error) { if (error.code!=='ENOENT') throw error; }
  }
  const inside = path.relative(resolvedRoot, dest);
  if (inside.startsWith('..') || path.isAbsolute(inside)) throw new RelayError('Path leaves the workspace.', 'policy');
  return dest;
}
export function files(root, { includeGenerated = false } = {}) {
  const result = [];
  let bytes = 0;
  const names = new Set();
  function visit(dir, prefix = '') {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true }).sort((a,b) => a.name.localeCompare(b.name))) {
      const relative = prefix + entry.name;
      if (forbidden.test(relative)) continue;
      if (entry.isSymbolicLink()) throw new RelayError('Project contains a symbolic link or junction. Use a plain-file project for this prototype.', 'policy');
      if (entry.isDirectory()) {
        if (!excludedDirs.has(entry.name) && !entry.name.startsWith('.')) visit(path.join(dir, entry.name), relative + '/');
      } else if (entry.isFile()) {
        relativePath(relative);
        const folded = relative.toLowerCase();
        if (names.has(folded)) throw new RelayError('Case-colliding filenames cannot be used in the Windows workflow.', 'policy');
        names.add(folded);
        const full = path.join(dir, entry.name), stat = fs.statSync(full);
        if (stat.size > 1_000_000) throw new RelayError(`File exceeds the prototype's 1 MB limit: ${relative}`, 'workspace');
        bytes += stat.size;
        if (result.length >= 1000 || bytes > 20_000_000) throw new RelayError('Project exceeds the prototype snapshot limit (1,000 files / 20 MB).', 'workspace');
        const content = fs.readFileSync(full);
        result.push({ path: relative, hash: hash(content), bytes: stat.size, binary: content.includes(0) });
      }
    }
  }
  visit(root);
  return result;
}
export function fingerprint(root) { return hash(files(root).map(x => [x.path, x.hash])); }
export function snapshot(source, destination) {
  const manifest = files(source);
  fs.mkdirSync(destination, { recursive: true });
  for (const file of manifest) {
    const dest = safePath(destination, file.path);
    fs.mkdirSync(path.dirname(dest), { recursive: true });
    const bytes = fs.readFileSync(safePath(source, file.path));
    if (hash(bytes) !== file.hash) throw new RelayError('Source changed during snapshot. Pause local editing and retry.', 'workspace');
    fs.writeFileSync(dest, bytes);
  }
  return { manifest, fingerprint: fingerprint(destination) };
}
export function contextPacket(root, preferred = [], maxChars = 160_000) {
  const manifest = files(root);
  const ordered = [...manifest].sort((a,b) => Number(preferred.includes(b.path)) - Number(preferred.includes(a.path)) || a.path.localeCompare(b.path));
  const selected = [], omitted = [];
  let used = 0;
  for (const entry of ordered) {
    if (entry.binary || entry.bytes > 80_000 || used + entry.bytes > maxChars) { omitted.push(entry.path); continue; }
    const content = fs.readFileSync(safePath(root, entry.path), 'utf8');
    selected.push({ path: entry.path, content }); used += content.length;
  }
  return { files: selected, omitted, manifest: manifest.map(x => ({ path: x.path, bytes: x.bytes })) };
}
export function riskOf(change, project) {
  relativePath(change.path);
  const p = change.path.toLowerCase();
  if (change.op === 'delete') return 'Deletion requires owner approval.';
  if (/(^|\/)(tests?|__tests__|migrations?|deploy|infra|scripts|bin)(\/|$)|(^|\/)(package(?:-lock)?\.json|.*lock.*|pyproject\.toml|requirements.*\.txt|dockerfile|compose.*|.*\.config\..*)$|\.(test|spec)\./.test(p)) return 'Tests, dependencies, infrastructure, or operational configuration.';
  if (p.split('/').some(s => s.startsWith('.')) || /\.(ps1|cmd|bat|sh|exe|dll|pem|key)$/i.test(p)) return 'Hidden or executable configuration.';
  if ((project.protectedPaths || []).some(prefix => p === prefix.toLowerCase() || p.startsWith(prefix.toLowerCase().replace(/\/$/, '') + '/'))) return 'Project-protected path.';
  if (!/\.(js|mjs|cjs|ts|tsx|jsx|py|rs|go|java|c|h|cpp|css|html|md|txt|json|yml|yaml|toml|sql)$/i.test(p)) return 'Unrecognized file type.';
  return null;
}
export function prepareProposal(root, reply, project) {
  const seen = new Set();
  const changes = reply.changes.map(change => {
    const target = safePath(root, change.path);
    const key = change.path.toLowerCase();
    if (seen.has(key)) throw new RelayError('Duplicate proposal path.', 'policy');
    seen.add(key);
    const old = fs.existsSync(target) ? fs.readFileSync(target) : null;
    if (old?.includes(0)) throw new RelayError('Binary file changes are unsupported.', 'policy');
    const reason = riskOf(change, project);
    return { ...change, oldHash: old ? hash(old) : null, before: old ? old.toString('utf8') : null, reason };
  });
  return { changes, treeHash: fingerprint(root), digest: hash(changes), needsApproval: changes.some(x => x.reason) };
}
export function applyProposal(root, proposal) {
  if (hash(proposal.changes) !== proposal.digest || fingerprint(root) !== proposal.treeHash) throw new RelayError('Approval is stale: workspace or proposed action changed. No approval was reused.', 'stale');
  for (const change of proposal.changes) {
    const target = safePath(root, change.path);
    const current = fs.existsSync(target) ? hash(fs.readFileSync(target)) : null;
    if (current !== change.oldHash) throw new RelayError('File changed before apply.', 'stale');
  }
  for (const change of proposal.changes) {
    const target = safePath(root, change.path);
    if (change.op === 'delete') { if (fs.existsSync(target)) fs.unlinkSync(target); }
    else { fs.mkdirSync(path.dirname(target), { recursive: true }); fs.writeFileSync(target, change.content, 'utf8'); }
  }
  return fingerprint(root);
}
