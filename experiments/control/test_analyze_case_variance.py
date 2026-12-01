import unittest

from analyze_case_variance import cost_adjusted_score, failure_symptom, summarize


class AnalysisTests(unittest.TestCase):
    def test_published_examples_and_cost_bounds(self):
        self.assertAlmostEqual(cost_adjusted_score(80, 100, 32), 80)
        self.assertAlmostEqual(cost_adjusted_score(80, 100, 16), 85.74187700290345)
        self.assertAlmostEqual(cost_adjusted_score(80, 100, 64), 69.64404506368993)
        self.assertEqual(cost_adjusted_score(0, 100, None), 0)
        for cost in [None, -1, float('nan'), float('inf')]:
            self.assertAlmostEqual(cost_adjusted_score(80, 100, cost), 31.848573644279777)
        self.assertEqual(cost_adjusted_score(80, 100, 0), cost_adjusted_score(80, 100, .1))

    def test_actual_upstream_scores_use_upstream_denominators(self):
        self.assertAlmostEqual(cost_adjusted_score(51, 67, 1.5157928), 98.71755858662372)
        self.assertAlmostEqual(cost_adjusted_score(33, 100, 1.497386), 41.02399552856286)
        self.assertAlmostEqual(cost_adjusted_score(371, 715, 11.70299304), 66.89313704045867)
        with self.assertRaises(ValueError):
            cost_adjusted_score(101, 100, 1)

    def test_case_alignment_and_first_failure_symptoms(self):
        a = {'REQ-1.1: A': {'status': 'expected', 'symptom': None}}
        b = {'REQ-1.1: A': {'status': 'unexpected', 'symptom': 'account_entry_locator'}}
        r = summarize({'a': a, 'b': b})
        self.assertEqual(r['stability'], {'variable': 1})
        self.assertEqual(r['pairs']['a->b'], {'loss': 1})
        with self.assertRaises(ValueError):
            summarize({'a': a, 'b': {}})
        error = "TimeoutError: waiting for getByRole('link', { name: 'Log in', exact: true })"
        self.assertEqual(failure_symptom(error), 'account_entry_locator')


if __name__ == '__main__':
    unittest.main()
