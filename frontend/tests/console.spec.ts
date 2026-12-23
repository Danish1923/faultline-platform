import { test, expect } from '@playwright/test';
test('operator can sign in and inspect an incident', async ({ page }) => {
  await page.route('**/api/**', async route => {
    const path = new URL(route.request().url()).pathname;
    const data: Record<string, unknown> = {
      '/api/auth/login': { access_token: 'test-token' },
      '/api/overview': { events: 1, incidents: 1, active: 1, services: ['pricing'] },
      '/api/incidents': [{ id:'1', service:'pricing', title:'ZeroDivisionError', status:'open', severity:'error', created:'2026-01-01T00:00:00Z', findings:{} }],
      '/api/events': []
    };
    await route.fulfill({ json: data[path] || [] });
  });
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await page.getByLabel('Email').fill('admin@example.test');
  await page.getByLabel('Password').fill('test-password-12345');
  await page.getByRole('button', { name:'Sign in' }).click();
  await expect(page.getByRole('heading', { name:'Overview' })).toBeVisible();
  await page.getByRole('button', { name:/ZeroDivisionError/ }).click();
  await expect(page.getByRole('button', { name:'Investigate' })).toBeVisible();
});
