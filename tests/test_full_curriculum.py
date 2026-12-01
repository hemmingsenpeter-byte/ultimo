"""The complete canonical programme has authored drafts, not academic approval."""
import unittest
from tools.build import compile_data


class FullCurriculumTests(unittest.TestCase):
    def test_every_defined_course_has_all_four_authored_draft_lessons(self):
        data = compile_data()
        self.assertEqual(len(data['courses']), 134)
        self.assertTrue(all(course['authored'] for course in data['courses']))
        self.assertEqual(sum(len(course['lessons']) for course in data['courses']), 536)
        self.assertEqual(len(data['frameworks']), 536)
        self.assertEqual(sum(len(lesson['assessment_record']['questions'])
                             for course in data['courses'] for lesson in course['lessons']), 2076)
        for course in data['courses']:
            self.assertEqual(course['content_status'], 'draft')
            self.assertEqual(len(course['lessons']), 4)
            for lesson in course['lessons']:
                self.assertEqual(lesson['content_status'], 'draft')
                self.assertEqual(lesson['assessment_record']['status'], 'draft')
                self.assertEqual(lesson['source_record']['status'], 'draft_reference_mapping')
                self.assertTrue(lesson['source_record']['review_required'])


if __name__ == '__main__':
    unittest.main()
