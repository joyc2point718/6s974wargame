"""Build a portable, offline viewer from simulator outputs (standard library only)."""
import csv
import json
from pathlib import Path


def write_visualization(trace_path, runs_path, output):
    """Embed recorded evidence so the HTML works without a server or network."""
    trace_path, output = Path(trace_path), Path(output)
    data = json.loads(trace_path.read_text(encoding='utf-8'))
    if not data.get('trace') or not data.get('result'):
        raise ValueError('Trace must contain a nonempty trace and a result from warehouse demo')
    rows = []
    if runs_path is not None:
        with Path(runs_path).open(encoding='utf-8', newline='') as stream:
            rows = list(csv.DictReader(stream))
        required = {'scenario', 'seed', 'total_value', 'min_completion_rate', 'wasted_slots'}
        if rows and not required.issubset(rows[0]):
            raise ValueError('Experiment CSV is missing required metric columns')
    payload = json.dumps(dict(game=data, runs=rows), ensure_ascii=True).replace('<', '\\u003c')
    template = Path(__file__).with_name('viewer.html').read_text(encoding='utf-8')
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(template.replace('/*__DATA__*/', payload), encoding='utf-8')
    return output
