import json
from pathlib import Path
import tempfile
import unittest

from warehouse.visualization import write_visualization


class VisualizationTests(unittest.TestCase):
    def test_embedded_trace_is_lossless_and_cannot_close_script(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            trace = {'result': {'label': '</script><script>alert(1)</script>'},
                     'trace': [{'t': 0}]}
            (root / 'trace.json').write_text(json.dumps(trace), encoding='utf-8')
            output = write_visualization(root / 'trace.json', None, root / 'nested/viewer.html')
            html = output.read_text(encoding='utf-8')
            embedded = html.split('<script id="evidence" type="application/json">')[1].split('</script>')[0]
            self.assertEqual(json.loads(embedded), {'game': trace, 'runs': []})
            self.assertNotIn('</script>', embedded)
            self.assertNotIn('/*__DATA__*/', html)

    def test_experiment_rows_are_embedded_and_missing_columns_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'trace.json').write_text('{"result":{"seed":0},"trace":[{"t":0}]}')
            csv = root / 'runs.csv'
            csv.write_text('scenario,seed,total_value,min_completion_rate,wasted_slots\nreserve,0,100,0.5,2\n')
            output = write_visualization(root / 'trace.json', csv, root / 'viewer.html')
            html = output.read_text(encoding='utf-8')
            embedded = html.split('<script id="evidence" type="application/json">')[1].split('</script>')[0]
            self.assertEqual(json.loads(embedded)['runs'][0]['total_value'], '100')
            csv.write_text('wrong\ncolumn\n')
            with self.assertRaisesRegex(ValueError, 'columns'):
                write_visualization(root / 'trace.json', csv, output)

    def test_empty_trace_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'empty.json').write_text('{"result":{},"trace":[]}')
            with self.assertRaisesRegex(ValueError, 'nonempty'):
                write_visualization(root / 'empty.json', None, root / 'viewer.html')
