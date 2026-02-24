# End-to-End Tests with Playwright

This directory contains end-to-end browser tests using Playwright for testing the Incident Dashboard.

## Overview

These tests simulate real user interactions with the incident dashboard, including:
- Logging into the dashboard
- Viewing the incidents list
- Viewing incident details
- Resolving incidents
- Verifying UI components and navigation

## Prerequisites

- Node.js 18+
- Playwright installed
- Running incident dashboard application
- Test user credentials

## Installation

```bash
# Install dependencies
npm install

# Install Playwright browsers
npx playwright install
```

## Running Tests

### Run all tests

```bash
npx playwright test
```

### Run with UI mode (interactive)

```bash
npx playwright test --ui
```

### Run in headed mode (visible browser)

```bash
npx playwright test --headed
```

### Run specific test file

```bash
npx playwright test dashboard.spec.ts
```

### Run tests in debug mode

```bash
npx playwright test --debug
```

## Test Files

### dashboard.spec.ts

Contains tests for the incident dashboard:

1. **Authentication**
   - Login with valid credentials
   - Redirect to login when unauthenticated
   - Handle invalid credentials

2. **Incidents List**
   - Display list of incidents
   - Filter by status
   - Filter by severity
   - Search functionality
   - Pagination

3. **Incident Detail**
   - View incident details
   - View timeline
   - View AI analysis
   - View remediation suggestions

4. **Incident Actions**
   - Acknowledge incident
   - Add comment
   - Update status
   - Resolve incident

## Configuration

### Environment Variables

```bash
# Dashboard URL
export DASHBOARD_URL=http://localhost:3000

# Test credentials
export TEST_USERNAME=admin
export TEST_PASSWORD=admin123

# Timeouts
export TEST_TIMEOUT=30000
```

### playwright.config.ts

Key configuration options:

- **baseURL**: Dashboard URL
- **timeout**: Test timeout (30 seconds default)
- **retries**: Number of retries for failed tests
- **workers**: Number of parallel workers
- **projects**: Browser configurations (Chromium, Firefox, WebKit)

## Writing Tests

### Basic test structure

```typescript
import { test, expect } from '@playwright/test';

test('should display incident list', async ({ page }) => {
  await page.goto('/incidents');
  await expect(page.locator('[data-testid="incidents-list"]')).toBeVisible();
});
```

### Using page objects

```typescript
class IncidentsPage {
  constructor(private page: Page) {}

  async navigate() {
    await this.page.goto('/incidents');
  }

  async getIncidentCount() {
    return await this.page.locator('[data-testid="incident-row"]').count();
  }
}
```

### Testing with authentication

```typescript
test.describe('authenticated tests', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/login');
    await page.fill('[name="username"]', process.env.TEST_USERNAME);
    await page.fill('[name="password"]', process.env.TEST_PASSWORD);
    await page.click('[type="submit"]');
    await expect(page).toHaveURL('/dashboard');
  });

  test('should access protected route', async ({ page }) => {
    await page.goto('/incidents');
    await expect(page.locator('h1')).toContainText('Incidents');
  });
});
```

## CI/CD Integration

```yaml
e2e-tests:
  stage: test
  image: mcr.microsoft.com/playwright:v1.40.0
  script:
    - npm ci
    - npx playwright install
    - npx playwright test
  artifacts:
    when: always
    paths:
      - playwright-report/
      - test-results/
    reports:
      junit: results.xml
```

## Debugging Failed Tests

1. **View trace files**
   ```bash
   npx playwright show-trace test-results/*/trace.zip
   ```

2. **View screenshots**
   Check `test-results/` directory for failure screenshots

3. **View videos**
   Enable video recording in config and check `test-results/`

4. **Use Playwright Inspector**
   ```bash
   PWDEBUG=1 npx playwright test
   ```

## Best Practices

1. **Use data-testid attributes** for reliable element selection
2. **Avoid brittle selectors** like XPath or complex CSS
3. **Use meaningful test descriptions**
4. **Keep tests independent** - each test should work in isolation
5. **Clean up test data** after tests
6. **Use fixtures** for common setup/teardown
7. **Avoid hardcoded waits** - use Playwright's auto-waiting

## Troubleshooting

### Tests timing out

- Increase timeout in config
- Check if application is running
- Verify network connectivity

### Element not found

- Check if element is visible
- Verify selector is correct
- Wait for page to load completely

### Flaky tests

- Add explicit waits where needed
- Check for race conditions
- Verify test isolation
