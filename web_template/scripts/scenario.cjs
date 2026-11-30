// Run assertions inside the check runner; emit evidence only for executed cases.
const { appendFileSync } = require('node:fs');
const blockedPrerequisites = new Map();
const prerequisiteFailure = Symbol('prerequisite failure');
let interruptedWait;

// Recheck successful setup for each fresh session; remember only failures in this process.
async function prerequisite(name, setup) {
  if (typeof name !== 'string' || !name.trim() || typeof setup !== 'function') {
    throw new TypeError('prerequisite requires a stable name and an async setup callback');
  }
  if (!blockedPrerequisites.has(name)) {
    try {
      return await setup();
    } catch (error) {
      const blocked = new Error(`Shared prerequisite "${name}" failed; repair it and rerun this group.\n${error?.stack || error}`);
      blocked[prerequisiteFailure] = true;
      blockedPrerequisites.set(name, blocked);
    }
  }
  throw blockedPrerequisites.get(name);
}

async function scenario(id, run, setup) {
  // Generated wrappers may catch our rethrow. Do not execute later cases in
  // this process after an exhausted wait, even if that wrapper continues.
  if (process.env.ARC_STOP_ON_TIMEOUT === '1' && interruptedWait) throw interruptedWait;
  const path = process.env.ARC_CHECK_RESULTS;
  if (!path) throw new Error('Run scenarios through scripts/run_check.py --case ID -- ...');
  const emit = (status, error) => appendFileSync(path, JSON.stringify({ case: id, status, ...(error ? { error } : {}) }) + '\n');
  emit('started');
  let phase = 'setup';
  try {
    if (setup) await setup();
    phase = 'assertions';
    await run();
  } catch (error) {
    const status = phase === 'setup' || error?.[prerequisiteFailure] ? 'blocked' : 'failed';
    emit(status, String(error?.stack || error));
    console.error(`${status.toUpperCase()} ${id}`, error);
    process.exitCode = 1;
    // Return control for repair instead of repeating a browser timeout in every
    // dependent case. The runner leaves all unexecuted cases not_run.
    // Playwright's retrying expect(locator) assertions use Error rather than
    // TimeoutError; matcherResult.timeout records an exhausted browser wait.
    const assertionTimeout = error?.matcherResult?.timeout;
    const timedOut = error?.name === 'TimeoutError' ||
      (Number.isFinite(assertionTimeout) && assertionTimeout > 0);
    if (process.env.ARC_STOP_ON_TIMEOUT === '1' && timedOut) {
      interruptedWait = error;
      throw error;
    }
    return;
  }
  emit('passed');
  console.log(`PASS ${id}`);
}

module.exports = { scenario, prerequisite };
