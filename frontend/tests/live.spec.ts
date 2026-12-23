import { test, expect } from '@playwright/test';
test('live console displays the investigated pricing incident', async ({ page }) => {
  test.skip(!process.env.FAULTLINE_LIVE_EMAIL || !process.env.FAULTLINE_LIVE_PASSWORD, 'Requires a running demo stack');
  await page.goto('/');
  await page.getByLabel('Email').fill(process.env.FAULTLINE_LIVE_EMAIL!);
  await page.getByLabel('Password').fill(process.env.FAULTLINE_LIVE_PASSWORD!);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible();
  await page.getByRole('button', { name: 'Incidents', exact: true }).click();
  await page.getByRole('button', { name: /ZeroDivisionError/ }).first().click();
  await expect(page.getByRole('heading', { name: 'Investigation report' })).toBeVisible();
});
