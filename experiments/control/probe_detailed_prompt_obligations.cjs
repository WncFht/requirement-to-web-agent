// Synthetic counterexample for one generated check; not a formal benchmark replay.
// PLAYWRIGHT_MODULE may point at an already installed Playwright package.
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');

(async () => {
  const browser = await chromium.launch({ headless: true });
  try {
    const page = await browser.newPage();
    await page.setContent('<main><h1>Improve onboarding</h1><p>Describe the onboarding improvement.</p><span>Open</span></main>');
    // Actual post-entry assertions from the archived SCN-REQ-5-1-2-01 check.
    await page.getByRole('heading', { name: 'Improve onboarding', exact: true }).waitFor();
    await page.getByText('Describe the onboarding improvement.', { exact: true }).waitFor();
    await page.getByText('Open', { exact: true }).first().waitFor();

    let missingObligationRejected = false;
    try {
      assert.ok(await page.getByRole('heading', { name: /^(Comments?|Activity)$/ }).count() > 0,
        'The source also requires visible Comment or Activity content');
    } catch {
      missingObligationRejected = true;
    }
    assert.equal(missingObligationRejected, true);
    console.log(JSON.stringify({
      scope: 'Synthetic assertion-strength counterexample; not an app replay or formal score',
      scenario: 'SCN-REQ-5-1-2-01',
      generated_assertions_accept_missing_obligation: true,
      explicit_obligation_assertion_rejects: true,
      limitation: 'This chosen fixture removes all discussion content; heading presence is not a universal translation of the source clause',
    }));
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
