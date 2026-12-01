import json
import unittest
from unittest.mock import patch

import analyst_selection_trial as trial


class CandidateOrderTests(unittest.TestCase):
    def test_reverse_preserves_sources_and_remaps_selection(self):
        model = trial.MODELS[0]
        sources = [
            {"number": 1, "title": "Near lock", "excerpt": "Two metres"},
            {"number": 2, "title": "Far lock", "excerpt": "Deux mètres"},
        ]
        content = json.dumps({"query": "Which lock?", "sources": sources})
        messages = [{"role": "system", "content": "select"}, {"role": "user", "content": content}]
        payload = {"messages": messages}
        cases = [{"dataset": "sample", "id": "depth", "candidates": ["near", "far"], "expected": ["far"],
                  "payloads": {model: payload}}]

        with patch.object(trial, "select", return_value=([1], 0)) as provider:
            ranked = trial.evaluate(cases, model, "baseline")
            reversed_order = trial.evaluate(cases, model, "baseline", reverse_candidates=True)

        outgoing, candidate_sources, _ = provider.call_args.args
        self.assertEqual(outgoing["messages"][0], messages[0])
        self.assertEqual(payload["messages"][1]["content"], content)
        self.assertEqual(candidate_sources, [dict(sources[1], number=1), dict(sources[0], number=2)])
        self.assertEqual(ranked["rows"][0]["selected"], ["near"])
        self.assertEqual(reversed_order["rows"][0]["selected"], ["far"])
        self.assertEqual(trial.compare_orders(ranked, reversed_order), {"comparable": 1, "changed": [
            {"dataset": "sample", "id": "depth", "ranked_correct": False, "reversed_correct": True},
        ]})


    def test_ordinal_ablation_changes_only_the_example(self):
        before = "Select exact evidence. "
        after = ' or {"choices":[]} when evidence is insufficient.'
        baseline = before + 'Return {"choices":[1]} when excerpt 1 is relevant' + after

        self.assertEqual(
            trial.trial_prompt(baseline, "without-ordinal-example"),
            before + "Return a choices array containing the relevant excerpt numbers" + after,
        )
        with self.assertRaisesRegex(RuntimeError, "must contain one ordinal example"):
            trial.trial_prompt("Different baseline", "without-ordinal-example")


if __name__ == "__main__":
    unittest.main()
