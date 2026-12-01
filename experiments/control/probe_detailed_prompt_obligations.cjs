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

    // 12306 SCN-REQ-7.2-01 checks passport count but not its associated name.
    // Keep the archived post-add result checks, with a successful reload mocked
    // by resetting the same fixture. This does not test real persistence.
    const passengerFixture = '<p>Passenger added successfully.</p><table><tr><td>Wrong Passenger</td><td>P20269996</td></tr></table>';
    await page.setContent(passengerFixture);
    await page.getByText('Passenger added successfully.').waitFor();
    assert.equal(await page.getByText('P20269996', { exact: true }).count(), 1);
    await page.setContent(passengerFixture);
    assert.equal(await page.getByText('P20269996', { exact: true }).count(), 1);
    const targetRow = page.getByRole('row').filter({ hasText: 'P20269996' });
    assert.equal(await targetRow.getByText('Added Passenger', { exact: true }).count(), 0);
    console.log(JSON.stringify({
      scope: 'Synthetic 12306 post-add assertion counterexample; no app or persistence replay',
      scenario: 'SCN-REQ-7.2-01',
      generated_result_assertions_accept_wrong_passenger_name: true,
      source_name_and_passport_obligation_would_reject: true,
      limitation: 'Does not establish that the archived app stores an incorrect name',
    }));
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
