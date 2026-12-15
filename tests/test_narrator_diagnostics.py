import json
from narrador_lmu.narrador import NarratorDiagnostics


def test_diagnostics_deduplicate_and_bound(tmp_path):
    path = tmp_path / 'logs' / 'narrator_diagnostics.json'
    d = NarratorDiagnostics(path)
    for i in range(405):
        data = dict(status='live', title='NEWS', name=str(i), story='Example')
        d.observe(data, 1.25)
        d.observe(data, 1.25)
    result = json.loads(path.read_text(encoding='utf-8'))
    assert result['schema'] == 'pythonlmu.narrator.diagnostics.v1'
    assert len(result['events']) == 400
    assert result['events'][0]['name'] == '5'
    assert result['events'][-1]['processing_ms'] == 1.25


def test_diagnostic_write_failure_does_not_interrupt(tmp_path):
    blocked = tmp_path / 'file'
    blocked.write_text('not a directory')
    d = NarratorDiagnostics(blocked / 'diagnostics.json')
    d.observe(dict(status='waiting'), 1)
    assert len(d.rows) == 1
