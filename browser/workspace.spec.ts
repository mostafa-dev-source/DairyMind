
import { expect, test } from '@playwright/test';
import type { Page } from '@playwright/test';

async function switchCompany(page: Page, label: string) {
  const company = page.getByRole('button', {name: /Dairy.*Supervisor|Milkworks.*Supervisor/});
  await company.click();
  await page.getByLabel('Company', {exact: true}).selectOption({label});
  await page.getByRole('button', {name: 'Open workspace'}).click();
}

test('executive command center and all operating pages render', async ({page}, testInfo) => {
  const errors: string[] = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.goto('/#overview');
  await expect(page.getByRole('heading', {name: 'Executive Overview', exact: true})).toBeVisible();
  await expect(page.getByText('Synthetic scenario · Next 24 hours')).toBeVisible();
  await expect(page.getByLabel('Interactive virtual dairy factory')).toBeVisible();
  await expect(page.locator('.twin-viewport canvas')).toBeVisible();
  await page.screenshot({path: testInfo.outputPath('executive.png'), fullPage: true});
  const nav = page.getByRole('navigation', {name: 'Main navigation'});
  const pages = ['Climate Intelligence', 'Intelligent Cooling', 'Sales Forecasting', 'Production Planning', 'Inventory Management',
    'Waste Intelligence', 'Smart Recovery', 'Crisis Intelligence', 'Industrial Marketplace', 'AI Agent Activity', 'Decision Center',
    'Simulation Control', 'Reports and Analytics', 'Settings', 'Live 3D Factory'];
  for (const label of pages) {
    await nav.getByRole('link', {name: new RegExp('^' + label)}).click();
    await expect(page.getByRole('heading', {name: label, exact: true, level: 1})).toBeVisible();
  }
  await page.getByLabel('Twin view mode').selectOption('prediction');
  await expect(page.getByText('+6h · Return to current')).toBeVisible();
  await expect(page.locator('.twin-viewport canvas')).toBeVisible();
  expect(errors).toEqual([]);
});

test('crisis to bilateral settlement, production execution and comparison', async ({page}) => {
  await page.goto('/#overview');
  await page.getByRole('button', {name: 'Load crisis demo'}).click();
  await expect(page.getByRole('heading', {name: 'Simulation Control', level: 1})).toBeVisible();
  const nav = page.getByRole('navigation', {name: 'Main navigation'});
  await nav.getByRole('link', {name: 'Climate Intelligence'}).click();
  await expect(page.locator('.stat').filter({hasText: '72-hour peak'})).toContainText('48.0');
  await nav.getByRole('link', {name: /Decision Center/}).click();
  await page.locator('.record').filter({hasText: 'Source released milk from Safa'}).getByRole('button', {name: 'Approve', exact: true}).click();
  await expect(page.getByRole('status')).toContainText('Decision approved');
  await nav.getByRole('link', {name: 'Industrial Marketplace'}).click();
  await expect(page.getByRole('row').filter({hasText: 'Withdraw'})).toContainText('Pending');
  await switchCompany(page, 'Safa Milkworks');
  await page.getByRole('button', {name: 'Approve transfer'}).click();
  await expect(page.getByRole('row').filter({hasText: 'Complete'})).toContainText('Hayat Dairy');
  await switchCompany(page, 'Hayat Dairy');
  await nav.getByRole('link', {name: /Decision Center/}).click();
  await page.locator('.record').filter({hasText: 'Approve constrained production plan'}).getByRole('button', {name: 'Approve', exact: true}).click();
  await expect(page.getByRole('status')).toContainText('Decision approved');
  await nav.getByRole('link', {name: 'Simulation Control'}).click();
  await page.getByRole('button', {name: 'Step 6 hours'}).click();
  await expect(page.getByText('H+6', {exact: true})).toBeVisible();
  await nav.getByRole('link', {name: 'Reports and Analytics'}).click();
  await page.getByRole('button', {name: 'Run comparison'}).click();
  await expect(page.getByRole('heading', {name: 'Simulated performance'})).toBeVisible();
  await expect(page.getByRole('cell', {name: 'Estimated operating contribution'})).toBeVisible();
});

test('small-screen navigation and operator permissions', async ({page}) => {
  await page.setViewportSize({width: 390, height: 844});
  await page.request.post('/api/login', {data: {company: 'lulwa', role: 'viewer', password: 'dairy-demo'}});
  await page.goto('/#overview');
  await expect(page.getByRole('button', {name: 'Load crisis demo'})).toBeDisabled();
  await page.getByRole('button', {name: 'Open navigation'}).click();
  await page.getByRole('link', {name: 'Simulation Control'}).click();
  await expect(page.getByRole('button', {name: 'Resume'})).toBeDisabled();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
});
