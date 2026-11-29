import {readFile} from 'node:fs/promises';
import {test, expect} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import {
  activateWithKeyboard, importRecord, learnerKey, openRoute, preventModelRequests,
  readDownload, storedRecord, tabTo,
} from './helpers.js';

const frameworkId = 'INT-101.L02';
const fields = {
  fScenario: 'Fictional case: a learner wants to recall five geography terms after a week.',
  fApplication: 'Write retrieval questions, attempt them without notes, check errors and reschedule the difficult items.',
  fChallenge: 'A familiar-looking answer can feel convincing; use a new example to check the limits of that impression.',
  fNext: 'Try the questions again later and explain one term in a different fictional situation.',
};
const tags = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice'];

async function canonicalFramework() {
  const data = JSON.parse(await readFile(new URL('../../dist/curriculum.json', import.meta.url), 'utf8'));
  const framework = data.frameworks.find(item => item.id === frameworkId);
  const lesson = data.courses.find(item => item.id === 'INT-101').lessons.find(item => item.id === 'L02');
  return {framework, lesson, sources: data.sources.filter(source => framework.source_ids.includes(source.id))};
}

async function fillPractice(page, keyboard = false) {
  for (const [id, value] of Object.entries(fields)) {
    const input = page.locator('#' + id);
    if (keyboard) {
      await tabTo(page, input);
      await page.keyboard.type(value);
    } else await input.fill(value);
  }
  await page.locator('#fJudgement').selectOption('developing');
  await page.locator('#fReview').fill('2026-11-30');
}

async function savePractice(page) {
  await activateWithKeyboard(page, page.locator('#saveFramework'));
  await expect(page.locator('#frameworkPracticeStatus')).toBeFocused();
  await expect(page.locator('#savedFrameworkPractice')).toBeVisible();
  const state = await storedRecord(page);
  expect(state.version).toBe(2);
  expect(state.portfolios).toHaveLength(1);
  expect(state.completed).toEqual({});
  expect(state.quizzes).toEqual({});
  const record = state.portfolios[0];
  const {lesson, framework} = await canonicalFramework();
  expect(record).toMatchObject({course: 'INT-101', lesson: 'L02', competency: 'INT-101.L02'});
  expect(record.attempts).toHaveLength(1);
  expect(record.attempts[0]).toMatchObject({judgement: 'developing', date: '2026-11-29', reassessOn: '2026-11-30', rubric: lesson.evidence_rubric});
  expect(record.attempts[0].note).toContain(frameworkId);
  expect(record.attempts[0].note).toContain(framework.version);
  for (const value of Object.values(fields)) expect(record.attempts[0].note).toContain("\n" + value);
  expect(record.attempts[0].note).not.toContain("\\n");
  for (const value of Object.values(fields)) expect(record.attempts[0].note).toContain(value);
  expect(record.attempts[0].note.length).toBeLessThanOrEqual(4000);
  await expect(page.locator('#savedFrameworkPractice')).toHaveAttribute('href', `#portfolio/${record.id}`);
  return record;
}

test.beforeEach(async ({page}) => {
  await preventModelRequests(page);
  await page.clock.setFixedTime(new Date('2026-11-29T12:00:00Z'));
});

test('framework search opens grounded guidance and saves a portable criterion-linked application', async ({page}) => {
  const {framework, sources} = await canonicalFramework();
  await openRoute(page, '#frameworks');
  await tabTo(page, page.locator('#frameworkSearch'));
  await page.keyboard.type(framework.title);
  await expect(page.locator(`#frameworkResults a[href="#lesson/${frameworkId}"]`)).toBeVisible();
  await activateWithKeyboard(page, page.locator(`#frameworkResults a[href="#framework/${frameworkId}"]`));
  await expect(page.locator('main')).toBeFocused();
  await expect(page.locator('main h1')).toHaveText(framework.title);
  await expect(page).toHaveTitle(`${framework.title} · Ultimo`);
  for (const id of ['frameworkPurpose', 'frameworkOrigin', 'frameworkScope', 'frameworkSteps', 'frameworkWorked', 'frameworkCounterexample', 'frameworkPractice', 'frameworkSources', 'frameworkLimits']) {
    await expect(page.locator('#' + id)).toBeVisible();
    expect((await page.locator('#' + id).innerText()).trim().length, id).toBeGreaterThan(20);
  }
  await expect(page.locator('#frameworkPurpose')).toContainText(framework.purpose);
  await expect(page.locator('#frameworkOrigin')).toContainText(framework.origin.source_path);
  await expect(page.locator('#frameworkOrigin a[href="#lesson/' + framework.origin.lesson_key + '"]')).toBeVisible();
  await expect(page.locator('#frameworkWorked')).toContainText(framework.worked_case);
  await expect(page.locator('#frameworkCounterexample')).toContainText(framework.counterexample);
  for (const step of framework.steps) await expect(page.locator('#frameworkSteps')).toContainText(step);
  for (const source of sources) await expect(page.locator('#frameworkSources').getByRole('link', {name: source.title, exact: true})).toHaveAttribute('href', source.url);
  await expect(page.locator('#frameworkLimits')).toContainText(/draft|review|heuristic/i);
  await fillPractice(page, true);
  expect((await storedRecord(page))?.portfolios ?? []).toEqual([]);
  let record = await savePractice(page);
  const originalAttempt = structuredClone(record.attempts[0]);
  await expect(page.locator('#saveFramework')).toBeDisabled();
  const revisedNext = 'Fictional next attempt: use a different topic and compare the explanation with the criterion.';
  await page.locator('#fNext').fill(revisedNext);
  await expect(page.locator('#saveFramework')).toBeEnabled();
  await activateWithKeyboard(page, page.locator('#saveFramework'));
  await expect(page.locator('#frameworkPracticeStatus')).toBeFocused();
  const revisedRecord = (await storedRecord(page)).portfolios[0];
  expect(revisedRecord.id).toBe(record.id);
  expect(revisedRecord.attempts).toHaveLength(2);
  expect(revisedRecord.attempts[0]).toEqual(originalAttempt);
  expect(revisedRecord.attempts[1].note).toContain(revisedNext);
  record = revisedRecord;
  await activateWithKeyboard(page, page.locator('#savedFrameworkPractice'));
  await expect(page.locator('#attemptHistory')).toContainText(record.attempts[0].note);
  await expect(page.locator('#attemptHistory')).toContainText(record.attempts[1].note);
  await openRoute(page, '#settings');
  const downloadEvent = page.waitForEvent('download');
  await activateWithKeyboard(page, page.locator('#exportData'));
  const backup = await readDownload(await downloadEvent);
  expect(backup.portfolios).toEqual([record]);
  page.once('dialog', dialog => dialog.accept());
  await activateWithKeyboard(page, page.locator('#erase'));
  expect(await page.evaluate(key => localStorage.getItem(key), learnerKey)).toBeNull();
  await importRecord(page, backup);
  expect((await storedRecord(page)).portfolios).toEqual([record]);
  await openRoute(page, `#portfolio/${record.id}`);
  await expect(page.locator('#attemptHistory')).toContainText(record.attempts[0].note);
});

test('framework application controls keep bounded input and clear validation feedback', async ({page}) => {
  await openRoute(page, `#framework/${frameworkId}`);
  for (const id of Object.keys(fields)) await expect(page.locator('#' + id)).toHaveAttribute('maxlength', '800');
  for (const [id, value] of Object.entries(fields)) {
    await activateWithKeyboard(page, page.locator('#saveFramework'));
    await expect(page.locator('#' + id)).toBeFocused();
    await expect(page.locator('#' + id)).toHaveAttribute('aria-invalid', 'true');
    expect((await storedRecord(page))?.portfolios ?? []).toEqual([]);
    await page.locator('#' + id).fill(value);
    await expect(page.locator('#' + id)).not.toHaveAttribute('aria-invalid', 'true');
  }
  // Validate the app boundary too, even if a changed DOM bypasses maxlength.
  await page.locator('#fScenario').evaluate(input => {input.value = 'x'.repeat(801);input.dispatchEvent(new Event('input', {bubbles: true}));});
  await activateWithKeyboard(page, page.locator('#saveFramework'));
  await expect(page.locator('#fScenario')).toBeFocused();
  await expect(page.locator('#fScenario')).toHaveAttribute('aria-invalid', 'true');
  expect((await storedRecord(page))?.portfolios ?? []).toEqual([]);
  await page.locator('#fScenario').fill(fields.fScenario);
  await page.locator('#fReview').fill('2026-11-28');
  await activateWithKeyboard(page, page.locator('#saveFramework'));
  await expect(page.locator('#fReview')).toBeFocused();
  await expect(page.locator('#fReview')).toHaveAttribute('aria-invalid', 'true');
  expect((await storedRecord(page))?.portfolios ?? []).toEqual([]);
  await page.locator('#fReview').fill('2026-11-30');
  await page.locator('#fJudgement').selectOption('developing');
  await savePractice(page);
});

test('framework guidance and workspace remain accessible on mobile and enlarged text', async ({page}, testInfo) => {
  // MEN-102 includes nested Markdown task headings that must keep a logical outline.
  for (const modelId of [frameworkId, 'MEN-102.L01']) {
    await openRoute(page, `#framework/${modelId}`);
    await page.reload();
    await expect(page.locator('#fScenario')).toBeVisible();
    await page.locator('main details').evaluateAll(details => details.forEach(element => {element.open = true;}));
    for (const width of [320, 390, 768, 1280]) {
      await page.setViewportSize({width, height: 900});
      await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
      for (const selector of ['#fScenario', '#fApplication', '#fChallenge', '#fNext', '#fJudgement', '#fReview', '#saveFramework']) {
        const bounds = await page.locator(selector).boundingBox();
        expect(bounds.width, selector).toBeGreaterThan(0);
        expect(bounds.x, selector).toBeGreaterThanOrEqual(0);
        expect(bounds.x + bounds.width, selector).toBeLessThanOrEqual(width + 1);
      }
    }
    const result = await new AxeBuilder({page}).withTags(tags).analyze();
    if (result.violations.length) await testInfo.attach(`framework-${modelId}-axe`, {body: JSON.stringify(result.violations, null, 2), contentType: 'application/json'});
    expect(result.violations.map(item => ({id: item.id, targets: item.nodes.map(node => node.target)}))).toEqual([]);
    await page.evaluate(() => {
      const sizes = [...document.querySelectorAll('body, body *')].map(element => [element, getComputedStyle(element).fontSize]);
      for (const [element, size] of sizes) element.style.fontSize = `${parseFloat(size) * 2}px`;
    });
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
    await expect(page.locator('#fScenario')).toBeVisible();
  }
});

test('saved framework practice stays outside a separately consented mocked tutor request', async ({page}) => {
  await openRoute(page, `#framework/${frameworkId}`);
  await fillPractice(page);
  await savePractice(page);
  let capture;
  const requested = new Promise(resolve => {capture = resolve;});
  await page.route('**/api/tutor/status', route => route.fulfill({json: {enabled: true, provider: 'ollama', csrf: 'fictional-test-token'}}));
  await page.route('**/api/tutor', route => {
    capture(route.request().postDataJSON());
    return route.fulfill({json: {answer: 'A fictional reply using the public lesson only.', citations: {cited: [], unknown: []}}});
  });
  await openRoute(page, `#tutor/${frameworkId}`);
  await expect(page.locator('#askModel')).toBeEnabled();
  await page.locator('#tutorQuery').fill('Explain the public retrieval framework with a fictional example.');
  await page.locator('#providerConsent').check();
  await page.locator('#askModel').click();
  const payload = await requested;
  expect(payload).toMatchObject({lesson: frameworkId, consent: true});
  for (const value of Object.values(fields)) expect(JSON.stringify(payload)).not.toContain(value);
  expect(payload).not.toHaveProperty('portfolios');
  for (const id of Object.keys(fields)) expect(payload).not.toHaveProperty(id);
  await expect(page.locator('#tutorConversation')).toContainText('A fictional reply using the public lesson only.');
});
