from narrador_lmu.narrador import NarratorDiagnostics


def test_status_counts_saved_records_only(tmp_path):
    folder = tmp_path / 'logs'
    folder.write_text('blocked', encoding='utf-8')
    diagnostics = NarratorDiagnostics(folder / 'diagnostics.json')
    assert diagnostics.report == (0, None, None)
    data = {'status': 'live', 'title': 'Test'}
    diagnostics.observe(data, 0.123)
    count, saved, error = diagnostics.report
    assert count == 0 and saved is None and error
    folder.unlink()
    diagnostics.observe(data, 0.123)
    count, saved, error = diagnostics.report
    assert count == 1 and saved is not None and error is None
    diagnostics.observe(data, 0.123)
    assert diagnostics.report == (count, saved, error)
