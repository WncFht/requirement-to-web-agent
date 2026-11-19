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

function publicLocator(page, target) {
  const root = target.scope ? publicLocator(page, target.scope) : page;
  if (target.role) return root.getByRole(target.role, { name: target.name, exact: true });
  if (target.label) return root.getByLabel(target.label, { exact: true });
  return root.getByText(target.text, { exact: true });
}

async function perform(page, base, expect, operation) {
  const { op, target, value, attribute } = operation;
  if (op === 'goto') {
    const url = new URL(value, base);
    assert.equal(url.origin, base);
    const response = await page.goto(url.href);
    assert.ok(response?.ok(), `Navigation to ${value} returned ${response?.status()}`);
    return;
  }
  if (op === 'reload') {
    await page.reload();
    return;
  }
  const locator = publicLocator(page, target);
  switch (op) {
    case 'click': return locator.click();
    case 'hover': return locator.hover();
    case 'fill': return locator.fill(value);
    case 'check': return locator.check();
    case 'select': return locator.selectOption({ label: value });
    case 'visible': return expect(locator).toBeVisible();
    case 'hidden': return expect(locator).toBeHidden();
    case 'count': return expect(locator).toHaveCount(value);
    case 'text': return expect(locator).toHaveText(value);
    case 'contains': return expect(locator).toContainText(value);
    case 'value': return expect(locator).toHaveValue(value);
    case 'attribute': return expect(locator).toHaveAttribute(attribute, value);
    default: throw new Error(`Unsupported operation ${op}`);
  }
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

async function main(plans) {
  let browser;
  let tools;
  try {
    for (const [id, operations] of Object.entries(plans)) {
      const folder = mkdtempSync(join(tmpdir(), 'arc-acceptance-'));
      const server = spawn(process.execPath, ['backend/dist/server.js'], {
        env: { ...process.env, PORT: '0', DATABASE_URL: join(folder, 'state.sqlite') },
        stdio: ['ignore', 'pipe', 'pipe'],
      });
      const serverReady = startServer(server);
      let context;
      let page;
      let base;
      try {
        await scenario(id, async () => {
          for (const operation of operations) {
            try {
              await perform(page, base, tools.expect, operation);
            } catch (error) {
              throw new Error(`${operation.step} ${operation.phase} ${operation.op}`
                + ` at ${page.url()} (${operation.source})\n${error.message}`, { cause: error });
            }
          }
        }, async () => {
          base = await serverReady;
          tools ??= browserTools();
          browser ??= await tools.chromium.launch();
          context = await browser.newContext();
          page = await context.newPage();
          page.setDefaultTimeout(2500);
        });
      } finally {
        try {
          await context?.close();
        } finally {
          await stopServer(server);
          rmSync(folder, { recursive: true, force: true });
        }
      }
    }
  } finally {
    await browser?.close();
  }
}

main(JSON.parse(process.env.ARC_ACCEPTANCE_PLAN)).catch(error => {
  console.error(error);
  process.exitCode = 1;
});
