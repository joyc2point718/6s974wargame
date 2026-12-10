import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from warehouse.learning import Exp3, normalize_reward


class LearningTests(unittest.TestCase):
    def test_exp3_increases_weight_for_rewarded_arm(self):
        learner = Exp3(('a', 'b'), gamma=.2, seed=7)
        arm, probability = learner.choose()
        learner.update(arm, probability, 1)
        self.assertGreater(learner.weights[arm], 1)
        self.assertAlmostEqual(sum(learner.probabilities().values()), 1)

    def test_reward_normalization_is_clipped(self):
        self.assertEqual(normalize_reward(-10, 0, 10), 0)
        self.assertEqual(normalize_reward(20, 0, 10), 1)
        self.assertEqual(normalize_reward(5, 0, 10), .5)
        with self.assertRaises(ValueError):
            normalize_reward(0, 1, 1)

    def test_learning_cli_uses_disjoint_train_and_evaluation_seeds(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'learning'
            completed = subprocess.run([sys.executable, '-m', 'warehouse', 'learn',
                '--episodes', '3', '--train-start-seed', '10', '--eval-seeds', '2',
                '--eval-start-seed', '20', '--opponent-policies', 'slack_first', 'reservation_aware',
                '--out', str(output)], text=True,
                capture_output=True, check=True)
            self.assertIn('Frozen Exp3 probabilities', completed.stdout)
            with (output / 'training.csv').open(newline='', encoding='utf-8') as stream:
                training = list(csv.DictReader(stream))
            with (output / 'evaluation.csv').open(newline='', encoding='utf-8') as stream:
                evaluation = list(csv.DictReader(stream))
            metadata = json.loads((output / 'metadata.json').read_text(encoding='utf-8'))
            self.assertEqual(len(training), 3)
            self.assertEqual(len(evaluation), 2)
            self.assertTrue(set(row['seed'] for row in training).isdisjoint(
                row['seed'] for row in evaluation))
            self.assertTrue({row['opponent_policy'] for row in training}.issubset(
                {'slack_first', 'reservation_aware'}))
            self.assertEqual(metadata['opponent_policies'], ['slack_first', 'reservation_aware'])
            self.assertEqual(metadata['opponent_selection'], 'uniform_random_each_episode')
            self.assertEqual(metadata['frozen']['arms'], [
                'threshold', 'early', 'reserve', 'slack_first', 'reservation_aware'])

    def test_matchups_cli_covers_seven_attack_defense_conditions(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'matchups'
            subprocess.run([sys.executable, '-m', 'warehouse', 'matchups', '--seeds', '2',
                '--out', str(output)], text=True, capture_output=True, check=True)
            with (output / 'runs.csv').open(newline='', encoding='utf-8') as stream:
                runs = list(csv.DictReader(stream))
            with (output / 'matrix.csv').open(newline='', encoding='utf-8') as stream:
                matrix = list(csv.DictReader(stream))
            metadata = json.loads((output / 'metadata.json').read_text(encoding='utf-8'))
            self.assertEqual(len(runs), 7 * 5 * 5 * 2)
            self.assertEqual(len(matrix), 7 * 5 * 5)
            self.assertEqual(len(metadata['scenarios']), 7)
            self.assertIn('mean_total_payoff', matrix[0])

    def test_attack_study_sweeps_token_budgets_and_reports_paired_effects(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'attack-study'
            subprocess.run([sys.executable, '-m', 'warehouse', 'attack-study', '--seeds', '2',
                '--token-budgets', '0', '2', '--out', str(output)], text=True,
                capture_output=True, check=True)
            with (output / 'runs.csv').open(newline='', encoding='utf-8') as stream:
                runs = list(csv.DictReader(stream))
            with (output / 'effects.csv').open(newline='', encoding='utf-8') as stream:
                effects = list(csv.DictReader(stream))
            metadata = json.loads((output / 'metadata.json').read_text(encoding='utf-8'))
            # zero-token control plus two defended rules, two attacks, honest
            # and attacked games, all on the same two seeds
            self.assertEqual(len(runs), 3 * 2 * 2 * 2)
            self.assertEqual(len(effects), 3 * 2)
            self.assertEqual(metadata['token_budgets'], [0, 2])
            self.assertIn('mean_defender_loss_reduction', effects[0])
            self.assertIn('mean_total_payoff_loss', effects[0])

    def test_layout_study_covers_four_layouts_and_competition_conditions(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'layout-study'
            subprocess.run([sys.executable, '-m', 'warehouse', 'layout-study', '--seeds', '2',
                '--out', str(output)], text=True, capture_output=True, check=True)
            with (output / 'runs.csv').open(newline='', encoding='utf-8') as stream:
                runs = list(csv.DictReader(stream))
            with (output / 'matrix.csv').open(newline='', encoding='utf-8') as stream:
                matrix = list(csv.DictReader(stream))
            self.assertEqual(len(runs), 4 * 2 * 2)
            self.assertEqual(len(matrix), 4 * 2)
            self.assertEqual({row['layout'] for row in matrix},
                {'distributed_center', 'distributed_corners', 'centralized', 'hybrid'})
            self.assertIn('mean_active_completion_rate', matrix[0])

    def test_defender_learning_compares_exp3_with_all_fixed_strategies(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'defense-learning'
            subprocess.run([sys.executable, '-m', 'warehouse', 'learn-defense',
                '--episodes', '5', '--train-start-seed', '10', '--eval-seeds', '3',
                '--eval-start-seed', '30', '--out', str(output)], text=True,
                capture_output=True, check=True)
            with (output / 'strategy_comparison.csv').open(newline='', encoding='utf-8') as stream:
                comparison = list(csv.DictReader(stream))
            with (output / 'baseline_runs.csv').open(newline='', encoding='utf-8') as stream:
                baselines = list(csv.DictReader(stream))
            metadata = json.loads((output / 'metadata.json').read_text(encoding='utf-8'))
            self.assertEqual(len(metadata['arms']), 5 * 3)
            self.assertEqual(len(comparison), 1 + 5 * 3)
            self.assertEqual(len(baselines), 3 * 5 * 3)
            self.assertEqual(comparison[0]['strategy'], 'exp3_sampled')


if __name__ == '__main__':
    unittest.main()
