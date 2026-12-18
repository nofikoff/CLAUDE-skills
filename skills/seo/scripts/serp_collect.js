async (page) => {
  // The serp-browser collector of /seo core. seo_core.py collect-code replaces the marker below with the
  // parameters; never edit them in by hand. Parameters: seo_core.py collector_code; the answer seo_core.judge reads: ANSWER_FIELDS.
  // It decides nothing but CAPTCHA and writes nothing: seo_core.py save judges the answer and writes the snapshot.
  const P = /*PARAMS*/null;
  const out = {
    status: 'ok', query: P.query, geo: P.geo, lang: P.lang, lat: P.lat, lng: P.lng,
    url: '', footer: '', location_cookie: '', organic: [], suggestions: [], paa: [], message: '',
  };
  const isCaptcha = async () => page.evaluate(() =>
    location.pathname.startsWith('/sorry/') ||
    !!document.querySelector('form#captcha-form, iframe[src*="recaptcha"]'));
  const readFooter = async () => page.evaluate(() => {
    const el = document.querySelector('#footcnt') || document.querySelector('[role="contentinfo"]');
    return el ? el.innerText.replace(/\s+/g, ' ').trim() : '';
  });
  try {
    const context = page.context();
    const coordinates = { latitude: P.lat, longitude: P.lng, accuracy: 50 };
    await context.grantPermissions(['geolocation'], { origin: 'https://www.google.com' });
    await context.setGeolocation(coordinates);
    await page.goto('https://www.google.com/search?hl=' + encodeURIComponent(P.lang) + '&q=' + encodeURIComponent(P.query),
      { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(P.settle_ms);
    if (await isCaptcha()) { out.status = 'captcha'; out.url = page.url(); return out; }

    let footer = await readFooter();
    // techdebt: docs/techdebt/2026-11-06-seo-serp-device-place-falls-back-to-ip.md
    if (P.device_label && P.update_label && (P.refresh || !footer.includes(P.device_label))) {
      // Granting geolocation alone keeps the IP-based place; the footer control re-reads the device (ADR-016).
      const update = page.locator('#footcnt a, #footcnt [role="button"], [role="contentinfo"] a, [role="contentinfo"] [role="button"]')
        .filter({ hasText: P.update_label }).first();
      if (await update.count()) {
        // A load from one Google page to another drops the coordinates set before it (measured 2026-11-02 in test-nx-p).
        await context.setGeolocation(coordinates);
        await update.click();
        await page.waitForLoadState('domcontentloaded');
        await page.waitForTimeout(P.settle_ms);
        if (await isCaptcha()) { out.status = 'captcha'; out.url = page.url(); return out; }
        footer = await readFooter();
      }
    }
    out.footer = footer;
    const cookie = (await context.cookies('https://www.google.com')).find((c) => c.name === 'UULE');
    out.location_cookie = cookie ? cookie.value : '';

    const found = await page.evaluate((depth) => {
      const text = (el) => (el ? el.innerText.replace(/\s+/g, ' ').trim() : '');
      const skip = '#tads, #bottomads, [data-q], [data-initq], .related-question-pair';
      const seen = new Set();
      const organic = [];
      for (const a of document.querySelectorAll('#rso a:has(h3)')) {
        if (a.closest(skip)) continue;
        let block = a;
        for (let i = 0; i < 8 && block.parentElement && !block.matches('[data-hveid], .MjjYud, .g'); i++) block = block.parentElement;
        const title = text(a.querySelector('h3'));
        const displayUrl = text(a.querySelector('cite') || block.querySelector('cite'));
        const key = title + '\n' + displayUrl;
        if (!title || seen.has(key)) continue;
        seen.add(key);
        organic.push({ position: organic.length + 1, title, display_url: displayUrl,
          snippet: text(block.querySelector('[data-sncf], .VwiC3b')) });
        if (organic.length >= depth) break;
      }
      const paa = [...new Set([...document.querySelectorAll('[data-q]')]
        .map((e) => (e.getAttribute('data-q') || '').trim()).filter(Boolean))];
      return { organic, paa };
    }, P.depth);
    out.organic = found.organic;
    out.paa = found.paa;

    if (P.suggest) {
      const box = page.locator('textarea[name="q"], input[name="q"]').first();
      await box.click();
      await box.fill('');
      await box.pressSequentially(P.query, { delay: 80 });
      await page.waitForTimeout(1500);
      out.suggestions = await page.evaluate(() => [...document.querySelectorAll('[role="listbox"] [role="option"]')]
        .map((o) => (o.getAttribute('aria-label') || o.innerText || '').replace(/\s+/g, ' ').trim()).filter(Boolean));
      await page.keyboard.press('Escape');
    }
    out.url = page.url();
  } catch (e) {
    out.status = 'error';
    out.message = String((e && e.message) || e).slice(0, 300);
  }
  return out;
}
