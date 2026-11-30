// Check source-derived entry contracts without deriving expectations from the DOM.
const assert = require('node:assert/strict');

async function checkControls(page, contracts) {
  assert.ok(Array.isArray(contracts) && contracts.length, 'Supply nonempty entry contracts');
  const failures = [];
  for (const contract of contracts) {
    const { source, quote, name, roles, scope, navigation = false } = contract;
    for (const [key, value] of Object.entries({ source, quote, name })) {
      assert.ok(typeof value === 'string' && value.trim(), `Contract requires ${key}`);
    }
    assert.ok(Array.isArray(roles) && roles.length &&
      roles.every(role => typeof role === 'string' && role.trim()), `${source}: supply allowed roles`);
    assert.equal(new Set(roles).size, roles.length, `${source}: duplicate roles`);
    try {
      let root = page;
      if (scope) {
        assert.ok(scope.role && scope.name, 'Scope requires role and name');
        root = page.getByRole(scope.role, { name: scope.name, exact: true });
        assert.equal(await root.count(), 1, 'Expected one scope');
        await root.waitFor({ state: 'visible' });
      }
      const matches = [];
      for (const role of roles) {
        const locator = root.getByRole(role, { name, exact: true });
        for (let i = 0; i < await locator.count(); i++) {
          if (await locator.nth(i).isVisible()) matches.push({ role, locator: locator.nth(i) });
        }
      }
      assert.equal(matches.length, 1, `Expected one visible control; found ${matches.length}`);
      const match = matches[0];
      if (navigation && match.role === 'link') {
        const valid = await match.locator.evaluate(element => {
          const href = element.getAttribute('href')?.trim();
          return element.tagName === 'A' && !!href && href !== '#' &&
            !/^(javascript|data):/i.test(href);
        });
        assert.ok(valid, 'Navigation link needs a native anchor and meaningful href');
      }
    } catch (error) {
      failures.push(`${source}: ${JSON.stringify(name)} [${roles.join('|')}]: ${error.message}\nSource: ${quote}`);
    }
  }
  assert.equal(failures.length, 0, failures.join('\n'));
}

module.exports = { checkControls };
