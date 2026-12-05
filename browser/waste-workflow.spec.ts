
import { expect, test } from '@playwright/test';

test('dataset-first workflow follows recorded phases through a human decision', async ({page}, testInfo) => {
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto('/');
  await expect(page.getByRole('heading', {name: 'Industrial Waste Intelligence'})).toBeVisible();
  await expect(page.getByRole('region', {name: 'Connected waste intelligence workflow'})).toBeVisible();
  await page.screenshot({path: testInfo.outputPath('workflow-intake.png'), fullPage: true});
  await page.getByRole('button', {name: 'Load legacy demo'}).click();
  await expect(page.getByText('Awaiting human decision', {exact: true})).toBeVisible({timeout: 30000});
  await page.getByRole('button', {name: 'Fit workflow to screen'}).click();
  await page.getByRole('button', {name: 'Zoom in'}).click();
  await page.getByRole('button', {name: 'Zoom out'}).click();
  await page.getByRole('button', {name: /Waste prediction · Completed/}).click();
  await expect(page.getByText('Expected over seven days')).toBeVisible();
  await expect(page.getByText(/Held-out model comparison/)).toBeVisible();
  await page.getByRole('button', {name: 'Review plan', exact: true}).click();
  await page.getByLabel(/Decision notes/).fill('Reviewed from the workflow');
  await page.getByRole('button', {name: 'Approve plan'}).click();
  await expect(page.getByRole('heading', {name: 'Financial report', exact: true})).toBeVisible();
  await expect(page.getByText('Plan approved', {exact: true})).toBeVisible();
  await expect(page.getByText('Unverified', {exact: true})).toBeVisible();
  await page.screenshot({path: testInfo.outputPath('workflow-report.png'), fullPage: true});
  await page.reload();
  await expect(page.getByText('Run complete', {exact: true})).toBeVisible();
  await page.getByRole('button', {name: 'Factory tools'}).click();
  await expect(page.getByRole('heading', {name: 'Executive Overview'})).toBeVisible();
  expect(errors).toEqual([]);
});

test('sparse uploaded data shows missing information on a narrow screen', async ({page}, testInfo) => {
  await page.setViewportSize({width: 390, height: 844});
  await page.goto('/');
  await expect(page.getByRole('heading', {name: 'Industrial Waste Intelligence'})).toBeVisible();
  await page.locator('input[type=file]').setInputFiles({
    name: 'small.csv', mimeType: 'text/csv', buffer: Buffer.from('day,product_id,waste_l\n2025-01-01,milk,35'),
  });
  await expect(page.getByText('Run complete', {exact: true})).toBeVisible();
  await page.getByRole('button', {name: /Waste prediction · Insufficient data/}).click();
  await expect(page.getByText('No trained forecast is available for this dataset.')).toBeVisible();
  await page.getByLabel('Inspect workflow node').selectOption('benchmark');
  await expect(page.getByRole('heading', {name: 'Automatic scenario results'})).toBeVisible();
  const power = page.locator('summary').filter({hasText: /^Power failure/});
  await expect(power).toContainText('Insufficient data');
  await page.getByRole('button', {name: 'Presentation', exact: true}).click();
  await expect(page.getByRole('button', {name: 'Exit presentation'})).toBeVisible();
  await page.getByRole('button', {name: 'Exit presentation'}).click();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
  await page.screenshot({path: testInfo.outputPath('workflow-mobile.png'), fullPage: true});
});

test('an uploaded operating history runs several scenarios through one reviewed report', async ({page}, testInfo) => {
  test.setTimeout(65000);
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  const daily = Array.from({length: 160}, (_, index) => ({
    day: new Date(Date.UTC(2025, 0, index + 1)).toISOString().slice(0, 10), product_id: 'milk',
    demand_l: 100 + index % 7 * 5 - (index % 11 === 0 ? 21 : 0), produced_l: 121 + index % 6,
    spoilage_l: 4 + (index % 8 === 0 ? 9 : 0), outside_c: 22 + index % 17,
    refrigeration_failure: Number(index % 8 === 0), power_outage_hours: index % 13 === 0 ? 4 : 0,
    unit_cost: 2, sale_price_per_l: 4, disposal_cost_per_l: .15,
  }));
  await page.goto('/');
  await expect(page.getByRole('button', {name: 'Choose file'})).toBeEnabled();
  await page.locator('input[type=file]').setInputFiles({
    name: 'operations-fixture.json', mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify({metadata: {currency: 'QAR'}, daily, products: [{product_id: 'milk', shelf_days: 7}]})),
  });
  await expect(page.getByText('Awaiting human decision', {exact: true})).toBeVisible({timeout: 40000});
  await page.getByRole('button', {name: /Demand & production .* Completed/}).click();
  await expect(page.getByText('Expected over 30 days', {exact: true})).toBeVisible();
  await page.getByRole('button', {name: /Paired comparison .* Completed/}).click();
  const cases = page.getByRole('region', {name: 'Automatic scenario results'});
  const demand = cases.locator('summary').filter({hasText: /^Demand drop/});
  await expect(demand).toContainText('Hypothetical');
  await demand.click();
  await expect(demand.locator('..').getByText('Modeled loss exposure', {exact: true})).toBeVisible();
  await expect(cases.locator('summary').filter({hasText: /^Raw milk shortage/})).toContainText('Insufficient data');
  await page.getByRole('button', {name: /Remaining material .* Completed/}).click();
  await expect(page.getByText('Current stock is unknown without a dated batch snapshot.')).toBeVisible();
  await page.getByRole('button', {name: 'Review plan', exact: true}).click();
  await page.getByRole('button', {name: 'Decline plan', exact: true}).click();
  await expect(page.getByRole('heading', {name: 'Financial report'})).toBeVisible();
  await expect(page.getByText('Plan declined', {exact: true})).toBeVisible();
  await expect(page.getByText('Priced operating cost savings', {exact: true})).toBeVisible();
  await expect(page.getByText('Report reference', {exact: true}).first()).toBeVisible();
  await page.screenshot({path: testInfo.outputPath('upload-automatic-report.png'), fullPage: true});
  expect(errors).toEqual([]);
});
