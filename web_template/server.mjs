import express from 'express';
import Database from 'better-sqlite3';
import { mkdirSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = dirname(fileURLToPath(import.meta.url));

export function createDatabase(filename = process.env.DATABASE_URL ?? resolve(root, 'data/app.db')) {
  if (!filename.trim()) throw new Error('DATABASE_URL must not be empty');
  // Resolve relative paths from the application directory, independently of cwd.
  const path = filename === ':memory:' ? filename : resolve(root, filename);
  if (path !== ':memory:') mkdirSync(dirname(path), { recursive: true });
  const db = new Database(path);
  db.pragma('foreign_keys = ON');
  return db;
}

export function createApp(db) {
  const app = express();
  app.locals.db = db;
  app.use(express.json());
  app.get('/api/health', (_req, res) => res.json({ status: 'ok' }));

  // Add idempotent schema/seed initialization and business routes here.
  // Keep existing records on restart; validate ownership and writes on the server.

  app.use('/api', (_req, res) => res.status(404).json({ error: 'Unknown API route' }));
  app.use('/assets', express.static(resolve(root, 'public/assets')));
  app.use('/dist', express.static(resolve(root, 'dist')));
  app.use(['/assets', '/dist'], (_req, res) => res.sendStatus(404));
  app.get('/{*path}', (_req, res) => res.type('html').send(`<!doctype html>
<html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Application</title><link rel="stylesheet" href="/dist/app.css"></head>
<body><div id="root"></div><script type="module" src="/dist/app.js"></script></body></html>`));
  return app;
}

// Importing createApp in tests does not open a database or listen on a port.
if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const port = Number(process.env.PORT ?? '3000');
  if (!Number.isInteger(port) || port < 0 || port > 65535) throw new Error('Invalid PORT');
  const db = createDatabase();
  let server;
  try {
    server = createApp(db).listen(port);
  } catch (error) {
    db.close();
    throw error;
  }
  server.once('error', error => {
    db.close();
    console.error(error);
    process.exitCode = 1;
  });
  server.once('listening', () => {
    console.log(`Application listening at http://localhost:${server.address().port}`);
  });
  for (const signal of ['SIGINT', 'SIGTERM']) {
    process.once(signal, () => server.close(() => { db.close(); process.exit(0); }));
  }
}
