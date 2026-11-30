const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { mkdtempSync, rmSync } = require('node:fs');
const { createRequire } = require('node:module');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const { scenario } = require('../web_template/scripts/scenario.cjs');

const projectRequire = createRequire(join(process.cwd(), 'package.json'));

function browserTools() {
  const packages = [process.env.ARC_PLAYWRIGHT_PATH, 'playwright', '/opt/arcbench/node_modules/playwright'];
  for (const name of packages.filter(Boolean)) {
    try {
      return { chromium: projectRequire(name).chromium, expect: projectRequire(name + '/test').expect };
    } catch (error) {
      if (error.code !== 'MODULE_NOT_FOUND') throw error;
    }
  }
  throw new Error('Playwright unavailable. Install playwright or set ARC_PLAYWRIGHT_PATH.');
}

async function checkPage(page, expect, rule) {
  const options = { name: rule.name, exact: true };
  if (rule.kind === 'dialog') {
    await page.getByRole(rule.trigger_role, { name: rule.trigger, exact: true }).click();
    const dialog = page.getByRole('dialog', options);
    await expect(dialog).toBeVisible();
    for (const [name, role] of rule.fields) {
      await expect(dialog.getByRole(role, { name, exact: true })).toBeVisible();
    }
    return;
  }
  if (rule.kind === 'current') {
    const nav = page.getByRole('navigation', { name: rule.navigation, exact: true });
    await expect(nav.getByRole(rule.role, options)).toHaveAttribute('aria-current', rule.value);
    return;
  }
  assert.equal(rule.kind, 'visible');
  await expect(page.getByRole(rule.role, options)).toBeVisible();
}

async function startServer(server) {
  return new Promise((resolve, reject) => {
    let log = '';
    const onData = chunk => {
      log = (log + chunk).slice(-4000);
      const match = log.match(/Application listening at http:\/\/localhost:(\d+)/);
      if (match) finish(null, `http://127.0.0.1:${match[1]}`);
    };
    const onExit = code => finish(new Error(`Test server exited (${code}): ${log}`));
    const onError = error => finish(error);
    const timer = setTimeout(() => finish(new Error(`Test server did not start: ${log}`)), 8000);
    function finish(error, url) {
      clearTimeout(timer);
      server.off('exit', onExit);
      server.off('error', onError);
      server.stdout.off('data', onData);
      server.stderr.off('data', onData);
      if (error) reject(error);
      else resolve(url);
    }
    server.once('exit', onExit);
    server.once('error', onError);
    server.stdout.on('data', onData);
    server.stderr.on('data', onData);
  });
}

async function stopServer(server) {
  if (server.pid && server.exitCode === null && server.signalCode === null) {
    const exited = once(server, 'exit');
    server.kill('SIGKILL');
    await exited;
  }
}

async function main(checks) {
  const folder = mkdtempSync(join(tmpdir(), 'arc-acceptance-'));
  const server = spawn(process.execPath, ['backend/dist/server.js'], {
    env: { ...process.env, PORT: '0', DATABASE_URL: join(folder, 'state.sqlite') },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  // Drain startup output for the lifetime of the process.
  server.stdout.resume();
  server.stderr.resume();
  let browser;
  try {
    const base = await startServer(server);
    const tools = browserTools();
    browser = await tools.chromium.launch();
    const expect = tools.expect.configure({ timeout: 2500 });
    for (const [id, rules] of Object.entries(checks)) {
      const context = await browser.newContext();
      try {
        const page = await context.newPage();
        page.setDefaultTimeout(2500);
        const failures = [];
        await scenario(id, async () => {
          for (const rule of rules) {
            try {
              await checkPage(page, expect, rule);
            } catch (error) {
              failures.push(error.message);
            }
          }
          if (failures.length) throw new Error(failures.join('\n'));
        }, async () => {
          const response = await page.goto(base, { timeout: 5000 });
          assert.ok(response?.ok(), `Application entry returned ${response?.status()}`);
        });
      } finally {
        await context.close();
      }
    }
  } finally {
    try {
      await browser?.close();
    } finally {
      await stopServer(server);
      rmSync(folder, { recursive: true, force: true });
    }
  }
}

main(JSON.parse(process.env.ARC_BROWSER_CHECKS)).catch(error => {
  console.error(error);
  process.exitCode = 1;
});
