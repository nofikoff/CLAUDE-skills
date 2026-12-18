// Seeds the persistent profile of the shared server from a Playwright storageState file.
// Run only while the server is stopped: Chrome locks the profile directory.
// Usage: node seed-profile.mjs <storage-state.json> <user-data-dir>
import { readFileSync } from 'node:fs';
import { chromium } from 'playwright-core';

const [statePath, profileDir] = process.argv.slice(2);
if (!statePath || !profileDir) {
  console.error('usage: node seed-profile.mjs <storage-state.json> <user-data-dir>');
  process.exit(1);
}

const state = JSON.parse(readFileSync(statePath, 'utf8'));
// Same channel as the server, so the profile is written by the Chrome build that will read it.
const context = await chromium.launchPersistentContext(profileDir, { channel: 'chrome', headless: true });

await context.addCookies(state.cookies ?? []);

// localStorage is written from a page on its origin; a stub keeps the real site out of it —
// a live page redirects mid-write and sends the moved cookies to the service.
await context.route('**/*', route => route.fulfill({ status: 200, contentType: 'text/html', body: '<html></html>' }));

let originsSeeded = 0;
const page = await context.newPage();
for (const { origin, localStorage = [] } of state.origins ?? []) {
  if (!localStorage.length) continue;
  try {
    await page.goto(origin, { waitUntil: 'domcontentloaded', timeout: 20000 });
    await page.evaluate(items => { for (const { name, value } of items) window.localStorage.setItem(name, value); }, localStorage);
    originsSeeded++;
  } catch (e) {
    console.error(`localStorage skipped for ${origin}: ${e.message.split('\n')[0]}`);
  }
}

const stored = await context.cookies();
console.log(`cookies: ${state.cookies?.length ?? 0} in file, ${stored.length} in profile; localStorage origins: ${originsSeeded}`);
await context.close();
