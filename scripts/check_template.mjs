// Run after installing/building a clean template: node scripts/check_template.mjs APP_DIR
import assert from 'node:assert/strict';
import { spawn, spawnSync } from 'node:child_process';
import { once } from 'node:events';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const project = resolve(process.argv[2]);
const { createApp, createDatabase } = await import(pathToFileURL(join(project, 'server.mjs')));
const scratch = mkdtempSync(join(tmpdir(), 'arc-template-runtime-'));
let db;
let server;
let processServer;
const probes = ['template-runtime-a.test.mjs', 'template-runtime-b.test.mjs'].map(name => join(project, 'tests', name));
const createdProbes = [];
try {
  const backendCheck = () => spawnSync('npm', ['run', 'test:backend'], { cwd: project, encoding: 'utf8' });
  assert.notEqual(backendCheck().status, 0, 'Missing backend tests must fail');
  mkdirSync(join(project, 'tests'), { recursive: true });
  for (const probe of probes) {
    writeFileSync(probe, "import { createDatabase } from '../server.mjs'; const db = createDatabase(':memory:'); db.close();\n", { flag: 'wx' });
    createdProbes.push(probe);
  }
  assert.equal(backendCheck().status, 0, 'Multiple backend test files must run');
  writeFileSync(probes[1], "throw new Error('Deliberately failing harness probe');\n");
  assert.notEqual(backendCheck().status, 0, 'A failed backend test must fail the command');
  assert.throws(() => createDatabase(''), /must not be empty/);
  db = createDatabase(join(scratch, 'nested/state.sqlite'));
  assert.equal(db.pragma('foreign_keys', { simple: true }), 1);
  db.exec('CREATE TABLE records (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE)');
  db.prepare('INSERT INTO records (name) VALUES (?)').run('Saved record');
  assert.throws(() => db.prepare('INSERT INTO records (name) VALUES (?)').run('Saved record'));
  db.close();
  db = createDatabase(join(scratch, 'nested/state.sqlite'));
  assert.equal(db.prepare('SELECT name FROM records').get().name, 'Saved record');
  assert.equal(db.prepare('SELECT count(*) AS total FROM records').get().total, 1);
  const isolated = createDatabase(':memory:');
  assert.equal(isolated.prepare("SELECT count(*) AS total FROM sqlite_master WHERE name='records'").get().total, 0);
  isolated.close();

  server = createApp(db).listen(0, '127.0.0.1');
  await once(server, 'listening');
  const base = `http://127.0.0.1:${server.address().port}`;
  assert.deepEqual(await (await fetch(base + '/api/health')).json(), { status: 'ok' });
  const missingApi = await fetch(base + '/api/missing');
  assert.equal(missingApi.status, 404);
  assert.deepEqual(await missingApi.json(), { error: 'Unknown API route' });
  const nestedPage = await fetch(base + '/nested/page');
  assert.equal(nestedPage.status, 200);
  assert.match(nestedPage.headers.get('content-type'), /text\/html/);
  assert.match(await nestedPage.text(), /src="\/dist\/app.js"/);
  for (const path of ['/dist/app.js', '/dist/app.css']) {
    const response = await fetch(base + path);
    assert.equal(response.status, 200, path);
    assert.ok((await response.text()).length > 10);
  }
  for (const path of ['/dist/missing.js', '/assets/missing.png']) {
    assert.equal((await fetch(base + path)).status, 404, path);
  }
  await new Promise(resolve => server.close(resolve));
  server = undefined;
  db.close();
  db = undefined;

  // Start from a different cwd and shut down the actual CLI with a real signal.
  processServer = spawn(process.execPath, [join(project, 'server.mjs')], {
    cwd: scratch, env: { ...process.env, PORT: '0', DATABASE_URL: join(scratch, 'cli.sqlite') },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  const baseCli = await new Promise((resolve, reject) => {
    const timeout = setTimeout(() => reject(new Error('CLI startup timeout')), 10000);
    let output = '';
    processServer.once('error', error => { clearTimeout(timeout); reject(error); });
    processServer.once('exit', code => { clearTimeout(timeout); reject(new Error(`CLI exited ${code}: ${output}`)); });
    processServer.stdout.on('data', chunk => {
      output += chunk;
      const match = output.match(/Application listening at http:\/\/localhost:(\d+)/);
      if (match) { clearTimeout(timeout); resolve(`http://127.0.0.1:${match[1]}`); }
    });
    processServer.stderr.on('data', chunk => { output += chunk; });
  });
  assert.equal((await fetch(baseCli + '/dist/app.js')).status, 200);
  const exited = once(processServer, 'exit');
  processServer.kill('SIGTERM');
  assert.deepEqual(await exited, [0, null]);
  processServer = undefined;
  console.log('PASS template HTTP, assets, database durability/isolation, CLI lifecycle and backend test exit statuses');
} finally {
  if (processServer) processServer.kill('SIGKILL');
  if (server) await new Promise(resolve => server.close(resolve));
  db?.close();
  for (const probe of createdProbes) rmSync(probe, { force: true });
  rmSync(scratch, { recursive: true, force: true });
}
