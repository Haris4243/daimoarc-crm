const { chromium } = require('playwright');
const fs = require('fs');

(async () => {
  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext();
  const page = await context.newPage();

  const results = {
    errors: [],
    warnings: [],
    passed: [],
    issues: []
  };

  // Track console errors
  page.on('console', msg => {
    if (msg.type() === 'error') {
      results.errors.push(`Console error: ${msg.text()}`);
    }
  });

  page.on('pageerror', error => {
    results.errors.push(`Page error: ${error.message}`);
  });

  // Track HTTP errors
  page.on('response', response => {
    const status = response.status();
    const url = response.url();
    if (status >= 400) {
      if (status === 400) results.errors.push(`HTTP 400: ${url}`);
      else if (status === 500) results.errors.push(`HTTP 500: ${url}`);
      else if (status === 404) results.warnings.push(`HTTP 404: ${url}`);
    }
  });

  const baseUrl = 'http://localhost:8001';
  const loginUrl = `${baseUrl}/login`;

  console.log('=== PLAYWRIGHT DASHBOARD TESTING ===\n');

  // Helper to login
  async function login() {
    console.log('Logging in...');
    try {
      await page.goto(loginUrl, { waitUntil: 'networkidle' });
      await page.fill('input[name="email"], input#email', 'test@test.com');
      await page.fill('input[name="password"], input#password', 'password123');
      await page.click('button[type="submit"], button:has-text("Login")');
      await page.waitForNavigation({ waitUntil: 'networkidle', timeout: 10000 }).catch(() => {});
      return true;
    } catch (e) {
      console.log('Login failed, trying registration...');
      try {
        await page.goto(`${baseUrl}/register`, { waitUntil: 'networkidle' });
        await page.fill('input[name="full_name"], input#full_name', 'Test User');
        await page.fill('input[name="email"], input#email', 'test@test.com');
        await page.fill('input[name="password"], input#password', 'Password123!');
        await page.fill('input[name="confirm_password"], input#confirm_password', 'Password123!');
        await page.click('button[type="submit"], button:has-text("Register")');
        await page.waitForNavigation({ waitUntil: 'networkidle', timeout: 10000 }).catch(() => {});
        return true;
      } catch (e2) {
        results.warnings.push(`Login/Registration failed: ${e2.message}`);
        return false;
      }
    }
  }

  // ============================================================================
  // AUTH TESTS
  // ============================================================================
  console.log('=== Authentication & Access Tests ===\n');

  // Test 1: Health endpoint (should be public, serves dashboard health page)
  try {
    const response = await page.goto(`${baseUrl}/health`, { waitUntil: 'networkidle' });
    if (response.ok() || response.status() === 200) {
      results.passed.push('Health endpoint: HTTP 200 (public)');
    } else {
      const status = response.status();
      results.issues.push(`Health endpoint: HTTP ${status}`);
    }
  } catch (e) {
    results.errors.push(`Health endpoint error: ${e.message}`);
  }

  // Test 2: Check login page
  console.log('Testing login page...');
  try {
    const response = await page.goto(loginUrl, { waitUntil: 'networkidle' });
    if (response.ok() || response.status() === 200) {
      results.passed.push('Login page: HTTP 200');
    } else {
      results.issues.push(`Login page: HTTP ${response.status()}`);
    }
  } catch (e) {
    results.warnings.push(`Login page: ${e.message}`);
  }

  // Now try login
  const loggedIn = await login();

  // ============================================================================
  // PAGE NAVIGATION TESTS
  // Based on Dashboard_Errors.md navigation items
  // ============================================================================
  console.log('\n=== Page Navigation Tests ===\n');

  const navigationItems = [
    { name: 'Overview', path: '/overview', selector: 'a[href="/overview"]' },
    { name: 'Deals', path: '/deals', selector: 'a[href="/deals"]' },
    { name: 'Projects', path: '/projects', selector: 'a[href="/projects"]' },
    { name: 'Tasks', path: '/tasks', selector: 'a[href="/tasks"]' },
    { name: 'Payments', path: '/payments', selector: 'a[href="/payments"]' },
    { name: 'Retainers', path: '/retainers', selector: 'a[href="/retainers"]' },
    { name: 'Settings', path: '/settings', selector: 'a[href="/settings"]' },
    { name: 'Health', path: '/health', selector: 'a[href="/health"]' },
    { name: 'Scraping', path: '/scraping', selector: 'a[href="/scraping"]' },
    { name: 'Inbox', path: '/inbox', selector: 'a[href="/inbox"]' },
  ];

  // Test authenticated pages
  if (loggedIn) {
    console.log('Testing authenticated pages...');

    for (const item of navigationItems) {
      try {
        const navResponse = await page.goto(baseUrl + item.path, { waitUntil: 'networkidle' });
        const status = navResponse.status();

        if (status === 200 || navResponse.ok()) {
          results.passed.push(`${item.name} page: HTTP 200`);
        } else {
          results.issues.push(`${item.name}: HTTP ${status}`);
        }

        // Check for stats context (required by dashboard.html per Dashboard_Errors.md lines 5-7)
        const hasStats = await page.locator('text=total_leads, .stats, [data-stat], .stat-value, text=Tier A, text=Tier B, [data-user-name], .user-name, #user-name, .header-user').first().isVisible().catch(() => false);
        if (!hasStats) {
          results.warnings.push(`${item.name}: Missing stats or user context`);
        } else {
          results.passed.push(`${item.name}: Stats/user context present`);
        }
      } catch (e) {
        results.errors.push(`${item.name} error: ${e.message}`);
      }
    }
  }

  // ============================================================================
  // TEMPLATE CONTEXT VALIDATION (from Dashboard_Errors.md)
  // ============================================================================
  console.log('\n=== Template Context Validation ===\n');

  const contextPages = ['/overview', '/leads', '/scraping', '/settings', '/health'];

  for (const pagePath of contextPages) {
    try {
      if (!loggedIn && pagePath !== '/health') {
        continue;
      }

      await page.goto(baseUrl + (pagePath === '/' ? '' : pagePath), { waitUntil: 'networkidle' });

      // Check for stats dict
      const hasStatsElements = await page.locator('[data-stats], .stats-container, .stats-card, .stat-value, text="Tier A", text="Tier B", text="Total Leads"').count() > 0;

      // Check for user dict (via get_user_context)
      const hasUserElements = await page.locator('[data-user], .user-info, .user-name, .header-user, [data-user-id]').count() > 0;

      if (hasStatsElements || hasUserElements) {
        results.passed.push(`${pagePath}: Template context present`);
      } else {
        results.warnings.push(`${pagePath}: Template context incomplete`);
      }
    } catch (e) {
      results.warnings.push(`${pagePath} context check: ${e.message}`);
    }
  }

  // ============================================================================
  // HTMX FUNCTIONALITY TESTS (from Dashboard_Errors.md)
  // ============================================================================
  console.log('\n=== HTMX Functionality Tests ===\n');

  // Test 4: Check Start All button hx-target (Dashboard_Errors.md line 48: "should target #scraping-matrix")
  try {
    await page.goto(baseUrl + '/scraping', { waitUntil: 'networkidle' });

    const startAllBtn = await page.locator('button:has-text("Start All"), button:has-text("Start-All"), [data-action="start-all"]').first();
    if (await startAllBtn.count() > 0) {
      results.passed.push('Start All button found');

      const hxTarget = await startAllBtn.getAttribute('hx-target');
      const hxSwap = await startAllBtn.getAttribute('hx-swap');
      const hxTrigger = await startAllBtn.getAttribute('hx-trigger');

      if (hxTarget === '#scraping-matrix') {
        results.passed.push('Start All button has correct hx-target: #scraping-matrix');
      } else if (hxTarget) {
        results.warnings.push(`Start All button has hx-target: ${hxTarget} (expected: #scraping-matrix)`);
      } else {
        results.warnings.push('Start All button missing hx-target');
      }

      if (hxSwap) results.passed.push(`Start All has hx-swap: ${hxSwap}`);

      // Check for hx-on::after-request (Dashboard_Errors.md line 49 says remove it from Start All)
      if (hxTrigger && hxTrigger.includes('after-request')) {
        results.warnings.push('Start All has hx-on::after-request (should be removed per Dashboard_Errors.md line 49)');
      }
    } else {
      results.warnings.push('Start All button not found on Scraping page');
    }

    // Check for matrix container
    const matrix = await page.locator('#scraping-matrix, .scraping-matrix, [data-matrix]').first();
    if (await matrix.count() > 0) {
      results.passed.push('Scraping matrix container found');
    } else {
      results.warnings.push('Scraping matrix container not found');
    }

    // Check for matrix partial template (_matrix.html per Dashboard_Errors.md line 36)
    const matrixContent = await page.locator('#scraping-matrix .matrix-content, #scraping-matrix table, .scraping-table').count() > 0;
    if (matrixContent || await page.locator('#scraping-matrix').count() > 0) {
      results.passed.push('Matrix content rendering correctly');
    }

  } catch (e) {
    results.warnings.push(`HTMX check: ${e.message}`);
  }

  // Test 5: HTMX row actions in Leads page
  try {
    await page.goto(baseUrl + '/leads', { waitUntil: 'networkidle' });

    // Check for HTMX row action buttons
    const rowButtons = await page.locator('tr button, tr [hx-get], tr [hx-post]').all();
    if (rowButtons.length > 0) {
      results.passed.push(`Found ${rowButtons.length} HTMX row action buttons`);

      // Check that buttons have proper hx-target
      for (const btn of rowButtons.slice(0, 5)) { // Check first 5
        const hxTarget = await btn.getAttribute('hx-target');
        if (hxTarget) {
          results.passed.push(`Row button has hx-target: ${hxTarget}`);
        }
      }
    } else {
      results.warnings.push('No HTMX row action buttons found in Leads');
    }
  } catch (e) {
    results.warnings.push(`Leads HTMX check: ${e.message}`);
  }

  // Test 6: Verify HTMX detection pattern (Dashboard_Errors.md lines 41-44)
  try {
    await page.goto(baseUrl + '/leads', { waitUntil: 'networkidle' });

    // Check for HX-Target header detection in network requests
    const hasHtmxAttrs = await page.locator('[hx-boost], [hx-target], [hx-swap]').count() > 0;
    if (hasHtmxAttrs) {
      results.passed.push('HTMX attributes detected on page');
    } else {
      results.warnings.push('No HTMX attributes found on page');
    }
  } catch (e) {
    results.warnings.push(`HTMX detection check: ${e.message}`);
  }

  // ============================================================================
  // LAYOUT AND VISIBILITY TESTS
  // ============================================================================
  console.log('\n=== Layout and Visibility Tests ===\n');

  try {
    await page.setViewportSize({ width: 1200, height: 800 });
    await page.goto(baseUrl + '/', { waitUntil: 'networkidle' });

    const desktopLayout = await page.locator('body').evaluate(el => el.scrollWidth).catch(() => 0);
    if (desktopLayout > 0) results.passed.push('Desktop layout renders');

    await page.setViewportSize({ width: 375, height: 667 });
    await page.goto(baseUrl + '/', { waitUntil: 'networkidle' });

    const mobileLayout = await page.locator('body').evaluate(el => el.scrollWidth).catch(() => 0);
    if (mobileLayout > 0) results.passed.push('Mobile layout renders');

  } catch (e) {
    results.warnings.push(`Layout check: ${e.message}`);
  }

  // ============================================================================
  // SPECIFIC PAGE CONTENT TESTS
  // ============================================================================
  console.log('\n=== Specific Page Content Tests ===\n');

  // Deals page (Dashboard_Errors.md mentions deals content)
  try {
    await page.goto(baseUrl + '/deals', { waitUntil: 'networkidle' });
    const hasTable = await page.locator('table, .deal-table, [data-testid="deals"], .kanban, .deal-board').first().isVisible().catch(() => false);
    if (hasTable) results.passed.push('Deals: Content visible');
    else results.warnings.push('Deals: No deals content found');
  } catch (e) {
    results.warnings.push(`Deals check: ${e.message}`);
  }

  // Projects page (was HTTP 500 - Dashboard_Errors.md line 16-17 mention projects issues)
  try {
    const response = await page.goto(baseUrl + '/projects', { waitUntil: 'networkidle' });
    if (response.status() === 500) {
      results.errors.push('Projects page: HTTP 500');
    } else if (response.ok() || response.status() === 200) {
      results.passed.push('Projects page: HTTP 200');
    }
  } catch (e) {
    results.errors.push(`Projects page error: ${e.message}`);
  }

  // Tasks page
  try {
    const response = await page.goto(baseUrl + '/tasks', { waitUntil: 'networkidle' });
    if (response.status() === 500) {
      results.errors.push('Tasks page: HTTP 500');
    } else if (response.ok() || response.status() === 200) {
      results.passed.push('Tasks page: HTTP 200');
    }
  } catch (e) {
    results.errors.push(`Tasks page error: ${e.message}`);
  }

  // Payments page
  try {
    const response = await page.goto(baseUrl + '/payments', { waitUntil: 'networkidle' });
    if (response.status() === 500) {
      results.errors.push('Payments page: HTTP 500');
    } else if (response.ok() || response.status() === 200) {
      results.passed.push('Payments page: HTTP 200');
    }
  } catch (e) {
    results.errors.push(`Payments page error: ${e.message}`);
  }

  // Retainers page (was HTTP 500 - Dashboard_Errors.md line 16 mentions retainers context issues)
  try {
    const response = await page.goto(baseUrl + '/retainers', { waitUntil: 'networkidle' });
    if (response.status() === 500) {
      results.errors.push('Retainers page: HTTP 500');
    } else if (response.ok() || response.status() === 200) {
      results.passed.push('Retainers page: HTTP 200');
    }
  } catch (e) {
    results.errors.push(`Retainers page error: ${e.message}`);
  }

  // Health page (was HTTP 404 - Dashboard_Errors.md line 18 says should be /health, not /health-dashboard)
  try {
    const response = await page.goto(baseUrl + '/health', { waitUntil: 'networkidle' });
    if (response.status() === 404) {
      results.issues.push('Health page: HTTP 404 - route might be /health-dashboard');
    } else if (response.ok() || response.status() === 200) {
      results.passed.push('Health page: HTTP 200');
    }
  } catch (e) {
    results.errors.push(`Health page error: ${e.message}`);
  }

  // Settings page
  try {
    const response = await page.goto(baseUrl + '/settings', { waitUntil: 'networkidle' });
    if (response.status() === 500) {
      results.errors.push('Settings page: HTTP 500');
    } else if (response.ok() || response.status() === 200) {
      results.passed.push('Settings page: HTTP 200');
    }
  } catch (e) {
    results.errors.push(`Settings page error: ${e.message}`);
  }

  // ============================================================================
  // ERROR HANDLING TESTS
  // ============================================================================
  console.log('\n=== Error Handling Tests ===\n');

  try {
    const response = await page.goto(baseUrl + '/nonexistent-page-404', { waitUntil: 'networkidle' });
    if (response.status() === 404) {
      results.passed.push('404 handling works');
    } else if (response.status() === 200) {
      results.warnings.push('Nonexistent page returned 200 instead of 404');
    }
  } catch (e) {
    results.warnings.push(`404 check: ${e.message}`);
  }

  // ============================================================================
  // CONSOLE ERROR CHECK
  // ============================================================================
  console.log('\n=== Console Error Check ===\n');

  // Re-login to fresh page for clean error check
  await page.goto(loginUrl, { waitUntil: 'networkidle' });
  await page.fill('input[name="email"], input#email', 'test@test.com');
  await page.fill('input[name="password"], input#password', 'password123');
  await page.click('button[type="submit"], button:has-text("Login")');
  await page.waitForNavigation({ waitUntil: 'networkidle', timeout: 10000 }).catch(() => {});

  // Check main pages for console errors
  const pagesToCheck = ['/', '/deals', '/projects', '/tasks', '/payments', '/retainers'];
  for (const checkPath of pagesToCheck) {
    const errorsBefore = results.errors.length;
    try {
      await page.goto(baseUrl + checkPath, { waitUntil: 'networkidle' });
      await page.waitForTimeout(1000);

      // Check for new errors
      const newErrors = results.errors.slice(errorsBefore);
      if (newErrors.length > 0) {
        results.issues.push(`Console errors on ${checkPath}: ${newErrors.join('; ')}`);
      }
    } catch (e) {
      // Page load error already captured above
    }
  }

  // ============================================================================
  // SUMMARY
  // ============================================================================
  console.log('\n\n=== TEST SUMMARY ===\n');
  console.log('PASSED:', results.passed.length);
  results.passed.forEach(p => console.log(`  ✓ ${p}`));

  console.log('\nWARNINGS:', results.warnings.length);
  results.warnings.forEach(w => console.log(`  ⚠ ${w}`));

  console.log('\nERRORS:', results.errors.length);
  results.errors.forEach(e => console.log(`  ✗ ${e}`));

  console.log('\nISSUES:', results.issues.length);
  results.issues.forEach(i => console.log(`  ! ${i}`));

  await browser.close();

  // Write results to file
  fs.writeFileSync('G:\\claude-free\\DaimoLeadsArc\\dashboard-test-results.json', JSON.stringify(results, null, 2));
  console.log('\nResults saved to dashboard-test-results.json');
})();