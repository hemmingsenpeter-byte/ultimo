import {readFile} from 'node:fs/promises';
import {test, expect} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import {
  activateWithKeyboard, learnerKey, learnerRecord, openRoute, preventModelRequests,
  seedRecord, storedRecord, tabTo,
} from './helpers.js';

const canary = 'FICTIONAL_PROGRESS_PRIVATE_NOTE_37bf';
const tags = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice'];
const courseSelector = '[data-progress-course="INT-101"]';

async function fixture() {
  const data = JSON.parse(await readFile(new URL('../../dist/curriculum.json', import.meta.url), 'utf8'));
  const course = data.courses.find(item => item.id === 'INT-101');
  const authoredCriteria = data.courses.filter(item => item.authored).reduce((sum, item) => sum + item.lessons.length, 0);
  return {data, course, authoredCriteria};
}

function evidence(course, lesson, suffix = '', changes = {}) {
  const id = `progress-${course.id}-${lesson.id}${suffix}`;
  return {
    id, course: course.id, lesson: lesson.id, competency: lesson.competency,
    attempts: [{id: `attempt-${id}`, date: '2026-11-28', note: `${canary} ${lesson.id}: a fictional demonstration.`,
      judgement: 'meets', reassessOn: '2026-12-02', rubric: structuredClone(lesson.evidence_rubric), ...changes}],
  };
}

async function inspectCourse(page, keyboard = false) {
  const search = page.locator('#progressSearch');
  if (keyboard) {
    await tabTo(page, search);
    await page.keyboard.type('INT-101');
  } else await search.fill('INT-101');
  await expect(page.locator('[data-progress-course]')).toHaveCount(1);
  const card = page.locator(courseSelector);
  const summary = card.getByText('Review 4 criteria for INT-101', {exact: true});
  if (keyboard) await activateWithKeyboard(page, summary);
  else await summary.click();
  await expect(card.locator('[data-progress-criterion]')).toHaveCount(4);
  return card;
}

const rawStored = page => page.evaluate(key => localStorage.getItem(key), learnerKey);
const criterion = (page, lesson) => page.locator(`[data-progress-criterion="INT-101.${lesson}"]`);
const blockerPattern = code => new RegExp(`(^|\\s)${code}(\\s|$)`);

async function globalCounters(page, covered, missing, ready) {
  await expect(page.locator('#progressCovered')).toHaveText(String(covered));
  await expect(page.locator('#progressMissing')).toHaveText(String(missing));
  await expect(page.locator('#progressReady')).toHaveText(String(ready));
}

test.beforeEach(async ({page}) => {
  await preventModelRequests(page);
  await page.clock.setFixedTime(new Date('2026-11-29T12:00:00Z'));
});

test('reading, quiz marks and unlinked course notes do not count as demonstrated criteria', async ({page}) => {
  const {course, authoredCriteria} = await fixture();
  const record = learnerRecord({version: 2, portfolios: [], evidence: [{id: 'unlinked-progress-note', course: course.id, date: '2026-11-28', note: canary}]});
  for (const lesson of course.lessons) {
    record.completed[`${course.id}.${lesson.id}`] = '2026-11-28';
    record.quizzes[`${course.id}.${lesson.id}`] = {date: '2026-11-28', correct: 3, total: 3};
  }
  await seedRecord(page, record);
  await openRoute(page, '#progress');
  const unchanged = await rawStored(page);
  await globalCounters(page, 0, authoredCriteria, 0);
  const card = await inspectCourse(page, true);
  await expect(card).toHaveAttribute('data-progress-ready', 'false');
  await expect(card).toContainText('Reading separately: 4 / 4 lessons marked read.');
  for (const lesson of course.lessons) {
    const item = criterion(page, lesson.id);
    await expect(item).toHaveAttribute('data-progress-ready', 'false');
    await expect(item).toHaveAttribute('data-progress-blockers', blockerPattern('missing_evidence'));
    await expect(item).toContainText('Not yet demonstrated: no criterion-linked evidence');
  }
  expect(await rawStored(page)).toBe(unchanged);
  expect((await storedRecord(page)).evidence).toEqual(record.evidence);
});

test('all four current self-assessed criteria prepare a review without awarding competence', async ({page}) => {
  const {course, authoredCriteria} = await fixture();
  const portfolios = course.lessons.map(lesson => evidence(course, lesson));
  await seedRecord(page, learnerRecord({version: 2, portfolios}));
  await openRoute(page, '#progress');
  const unchanged = await rawStored(page);
  await globalCounters(page, 4, authoredCriteria - 4, 1);
  const card = await inspectCourse(page);
  await expect(card).toHaveAttribute('data-progress-ready', 'true');
  await expect(card).toHaveAttribute('data-progress-blockers', '');
  await expect(card).toContainText('Ready to prepare a review');
  await expect(card).toContainText('Reading separately: 0 / 4 lessons marked read.');
  await expect(page.locator('#progressRules')).toContainText('These checks grant no pass, level, mentor verification or course access');
  for (const [index, lesson] of course.lessons.entries()) {
    const item = criterion(page, lesson.id);
    await expect(item).toHaveAttribute('data-progress-ready', 'true');
    await expect(item.locator(`a[href="#portfolio/${portfolios[index].id}"]`)).toHaveText('View evidence and history');
    await expect(item.locator(`a[href="#portfolio/${course.id}.${lesson.id}"]`)).toHaveText('Add evidence');
    await expect(item.locator(`a[href="#lesson/${course.id}.${lesson.id}"]`)).toHaveText('Open lesson');
  }
  await expect(card).not.toContainText(canary);
  expect(await rawStored(page)).toBe(unchanged);
  await activateWithKeyboard(page, criterion(page, 'L01').locator(`a[href="#portfolio/${portfolios[0].id}"]`));
  await expect(page.locator('#attemptHistory')).toContainText(portfolios[0].attempts[0].note);
  expect(await rawStored(page)).toBe(unchanged);
  const state = await storedRecord(page);
  expect(state.completed).toEqual({});
  expect(state.quizzes).toEqual({});
});

test('mixed self-judgements, changed criteria, due follow-ups and future attempts block readiness', async ({page}) => {
  const {course, authoredCriteria} = await fixture();
  const portfolios = course.lessons.map(lesson => evidence(course, lesson));
  portfolios.push(evidence(course, course.lessons[0], '-different', {judgement: 'developing'}));
  // Keep the nominal hash but change the snapshot text: readiness must compare the full rubric.
  portfolios[1].attempts[0].rubric.criterion = 'Fictional earlier criterion that differs from the current wording.';
  portfolios[2].attempts[0].reassessOn = '2026-11-29';
  portfolios[3].attempts[0].date = '2026-11-30';
  await seedRecord(page, learnerRecord({version: 2, portfolios}));
  await openRoute(page, '#progress');
  const unchanged = await rawStored(page);
  await globalCounters(page, 4, authoredCriteria - 4, 0);
  const card = await inspectCourse(page);
  await expect(card).toHaveAttribute('data-progress-ready', 'false');
  for (const [lesson, code, message] of [
    ['L01', 'mixed_judgements', 'Latest self-judgements differ'],
    ['L02', 'stale_rubric', 'Latest attempt uses a changed rubric'],
    ['L03', 'reassessment_due', 'A follow-up is due today or earlier'],
    ['L04', 'future_attempt', 'A latest attempt is dated in the future'],
  ]) {
    await expect(criterion(page, lesson)).toHaveAttribute('data-progress-ready', 'false');
    await expect(criterion(page, lesson)).toHaveAttribute('data-progress-blockers', blockerPattern(code));
    await expect(criterion(page, lesson)).toContainText(message);
    await expect(card).toHaveAttribute('data-progress-blockers', blockerPattern(code));
  }
  await expect(criterion(page, 'L01')).toHaveAttribute('data-progress-blockers', blockerPattern('developing'));
  expect(await rawStored(page)).toBe(unchanged);
});

test('progress filters and expanded criteria stay accessible, local and read-only', async ({page, baseURL}, testInfo) => {
  const {data, course, authoredCriteria} = await fixture();
  const portfolios = course.lessons.map(lesson => evidence(course, lesson));
  const requests = [], errors = [];
  page.on('request', request => requests.push({url: request.url(), body: request.postData() ?? ''}));
  page.on('pageerror', error => errors.push(error.message));
  await seedRecord(page, learnerRecord({version: 2, portfolios}));
  await openRoute(page, '#home');
  await activateWithKeyboard(page, page.locator('nav a[data-nav="progress"]'));
  await expect(page.locator('main h1')).toHaveText('Progress and evidence');
  await expect(page.locator('main')).toBeFocused();
  await expect(page).toHaveTitle('Progress and evidence · Ultimo');
  await expect(page.locator('#progressScope')).toHaveValue('authored');
  await expect(page.locator('[data-progress-course]')).toHaveCount(data.courses.filter(item => item.authored).length);
  const unchanged = await rawStored(page);
  await page.locator('#progressScope').selectOption('planned');
  const plannedCount = data.courses.filter(item => !item.authored).length;
  await expect(page.locator('[data-progress-course]')).toHaveCount(plannedCount);
  if (plannedCount) await expect(page.locator('[data-progress-course]').first()).toHaveAttribute('data-progress-blockers', blockerPattern('planned'));
  else await expect(page.locator('#progressCourses')).toContainText('No courses match your filters.');
  await globalCounters(page, 4, authoredCriteria - 4, 1);
  await page.locator('#progressScope').selectOption('all');
  await expect(page.locator('[data-progress-course]')).toHaveCount(data.courses.length);
  await page.locator('#progressFaculty').selectOption('MEN');
  await expect(page.locator('[data-progress-course]')).toHaveCount(data.courses.filter(item => item.faculty === 'MEN').length);
  await page.locator('#progressSearch').fill('INT-101');
  await expect(page.locator('[data-progress-course]')).toHaveCount(0);
  await expect(page.locator('#progressCount')).toContainText('0 courses shown');
  await expect(page.locator('#progressCourses')).toContainText('No courses match your filters.');
  await globalCounters(page, 4, authoredCriteria - 4, 1);
  await page.locator('#progressFaculty').selectOption('');
  await page.locator('#progressScope').selectOption('authored');
  const card = await inspectCourse(page);
  await page.locator('#progressRules summary').click();
  for (const width of [320, 390, 768, 1280]) {
    await page.setViewportSize({width, height: 900});
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
    for (const control of ['#progressSearch', '#progressFaculty', '#progressScope']) {
      const bounds = await page.locator(control).boundingBox();
      expect(bounds.width, control).toBeGreaterThan(0);
      expect(bounds.x, control).toBeGreaterThanOrEqual(0);
      expect(bounds.x + bounds.width, control).toBeLessThanOrEqual(width + 1);
    }
  }
  const result = await new AxeBuilder({page}).withTags(tags).analyze();
  if (result.violations.length) await testInfo.attach('progress-expanded-axe', {body: JSON.stringify(result.violations, null, 2), contentType: 'application/json'});
  expect(result.violations.map(item => ({id: item.id, targets: item.nodes.map(node => node.target)}))).toEqual([]);
  await page.evaluate(() => {
    const sizes = [...document.querySelectorAll('body, body *')].map(element => [element, getComputedStyle(element).fontSize]);
    for (const [element, size] of sizes) element.style.fontSize = `${parseFloat(size) * 2}px`;
  });
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
  await expect(card.locator('[data-progress-criterion]').first()).toBeVisible();
  expect(await rawStored(page)).toBe(unchanged);
  expect(requests.every(request => new URL(request.url).origin === new URL(baseURL).origin)).toBe(true);
  expect(JSON.stringify(requests)).not.toContain(canary);
  expect(errors).toEqual([]);
});


test('a future syllabus-only course keeps its blueprint and evidence boundaries', async ({page}) => {
  const {data} = await fixture();
  const planned = structuredClone(data.courses.find(item => item.id === 'PHY-102'));
  planned.authored = false;
  planned.content_status = 'planned';
  for (const lesson of planned.lessons) {
    lesson.content_status = 'not_authored';
    delete lesson.sections;
    delete lesson.evidence_rubric;
    delete lesson.assessment_record;
    delete lesson.source_record;
  }
  const fixtureData = {...data,
    courses: data.courses.map(item => item.id === planned.id ? planned : item),
    frameworks: data.frameworks.filter(item => item.course !== planned.id),
  };
  await page.route('**/curriculum.json', route => route.fulfill({json: fixtureData}));
  await openRoute(page, '#progress');
  await page.locator('#progressSearch').fill(planned.id);
  await page.locator('#progressScope').selectOption('planned');
  const card = page.locator('[data-progress-course="PHY-102"]');
  await expect(card).toHaveAttribute('data-progress-ready', 'false');
  await expect(card).toHaveAttribute('data-progress-blockers', blockerPattern('planned'));
  await card.locator('summary').click();
  await expect(card.getByRole('link', {name: 'Add evidence', exact: true})).toHaveCount(0);
  await card.locator('a[href="#lesson/PHY-102.L01"]').click();
  await expect(page.locator('main')).toContainText('This is a plan, not a completed lesson or approved teaching material.');
  await expect(page.locator('#quiz')).toHaveCount(0);
});
