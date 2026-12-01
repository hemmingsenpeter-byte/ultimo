import {readFile} from 'node:fs/promises';
import {test, expect} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import {openRoute, preventModelRequests, storedRecord} from './helpers.js';

const faculties = ['PHY','BIO','MEN','EMO','INT','SOC','REL','COM','FIN','BUS','ART','HAP','PHI','PRA','LEA','CIV'];
const tags = ['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa','best-practice'];

for (const faculty of faculties) {
  test(`${faculty} authored lessons render their mapped criteria and formative questions`, async ({page}, testInfo) => {
    await preventModelRequests(page);
    const data = JSON.parse(await readFile(new URL('../../dist/curriculum.json', import.meta.url), 'utf8'));
    const courses = data.courses.filter(course => course.faculty === faculty && course.authored);
    test.skip(!courses.length, 'This faculty has no authored courses in this snapshot.');
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    for (const course of courses) {
      for (const lesson of course.lessons) {
        const key = `${course.id}.${lesson.id}`;
        await openRoute(page, `#lesson/${key}`);
        await expect(page.locator('#quiz .quiz-item')).toHaveCount(lesson.assessment_record.questions.length);
        await expect(page.locator('main')).toContainText(lesson.evidence_criterion);
        await expect(page.locator(`main a[href="#portfolio/${key}"]`)).toHaveCount(1);
        await expect(page.locator('main')).not.toContainText('This is a plan, not a completed lesson');
      }
    }
    // The last authored lesson supplies a populated reader, quiz and rubric for each faculty.
    await page.locator('#quiz details').evaluateAll(items => items.forEach(item => { item.open = true; }));
    await page.getByText('View progression rubric', {exact: true}).click();
    const result = await new AxeBuilder({page}).withTags(tags).analyze();
    if (result.violations.length) await testInfo.attach(`${faculty}-expanded-lesson-axe`, {
      body: JSON.stringify(result.violations, null, 2), contentType: 'application/json',
    });
    expect(result.violations.map(item => ({id: item.id, targets: item.nodes.map(node => node.target)}))).toEqual([]);
    const state = await storedRecord(page);
    expect(state.completed).toEqual({});
    expect(state.portfolios).toEqual([]);
    expect(state.quizzes).toEqual({});
    expect(errors).toEqual([]);
  });
}
