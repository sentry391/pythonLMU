"""One session log for the embedded app, including mixed producers and restarts."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest import TestCase
from unittest.mock import Mock, patch

from incidents import diagnostics
from narrador_lmu.narrador import NarratorDiagnostics
from services.embedded_narrator_service import EmbeddedNarratorService


class SessionLogTests(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / 'program' / 'logs'
        for change in (patch.object(diagnostics, '_default', None),
                       patch.object(diagnostics, 'program_log_directory', return_value=self.folder),
                       patch.dict(os.environ, LOCALAPPDATA=str(self.root / 'profile'))):
            change.start()
            self.addCleanup(change.stop)
        self.service = EmbeddedNarratorService()
        self.log = diagnostics.shared_diagnostics()
        self.news = NarratorDiagnostics(self.log.path, session_log=self.log)

    def read(self):
        return [json.loads(x) for x in self.log.path.read_text(encoding='utf-8').splitlines()]

    def test_interleaved_data_and_reactivation_share_one_file(self):
        self.log.record('incident_detected', slot=7, participants=[8])
        story = dict(status='live', title='TIEMPOS', focus_slot=7, focus='José',
                     weather={'rain': 'Lluvia', 'wetness': 32}, story='Prueba de voz')
        voice = Mock()
        voice.diagnostic_snapshot.return_value = dict(run_id='a', active=True,
                                                      last_started={'text': 'Prueba de voz'})
        for _ in range(2):
            self.news.observe(story, 1)
            self.news.observe_voice(voice)
        self.log.record('replay_playback_started', slot=7)
        other = NarratorDiagnostics(self.log.path, session_log=self.log)
        other.observe(dict(status='replay', replay_driver='José'), 1)
        self.log.record('telemetry_cpu_window', effective_hz=18)
        rows = self.read()
        self.assertEqual([r['action'] for r in rows], [
            'incident_detected', 'narrator_story', 'narrator_voice',
            'replay_playback_started', 'narrator_story', 'telemetry_cpu_window'])
        self.assertEqual(rows[1]['weather']['wetness'], 32)
        self.assertEqual(rows[2]['sampled_focus']['focus'], 'José')
        self.assertEqual(rows[2]['last_started']['text'], 'Prueba de voz')
        self.assertEqual([p for p in self.root.rglob('*') if p.is_file()], [self.log.path])
        status = self.service.diagnostics_status()
        self.assertEqual(status['filename'], self.log.path.name)
        self.assertEqual(status['count'], len(rows))
        self.assertEqual(status['saved'], rows[-1]['timestamp'])
        self.assertFalse(status['active'])
        self.assertEqual(self.service.diagnostics_path(), self.log.path)
        self.assertEqual(self.service.settings_directory(), self.root / 'profile' / 'PythonLMU')

    def test_concurrent_events_preserve_history_beyond_400(self):
        def stories():
            for i in range(505):
                self.news.observe(dict(status='live', story=str(i)), 2)
        def events():
            for i in range(200):
                diagnostics.shared_diagnostics().record('classifier_rejected', slot=i)
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(stories), pool.submit(events)]
            for job in jobs:
                job.result()
        rows = self.read()
        self.assertEqual(len(rows), 705)
        self.assertEqual([r['story'] for r in rows if r['action'] == 'narrator_story'],
                         [str(i) for i in range(505)])
        self.assertEqual(list(self.folder.iterdir()), [self.log.path])

    def test_failure_is_visible_and_retries_the_same_story_and_voice(self):
        self.folder.parent.mkdir()
        self.folder.write_text('blocked')
        voice = Mock()
        voice.diagnostic_snapshot.return_value = {'active': False}
        def observe():
            self.news.observe(dict(status='waiting'), 1)
            self.news.observe_voice(voice)
        with self.assertLogs('incidents.diagnostics', level='WARNING'):
            observe()
        self.assertIsNotNone(self.service.diagnostics_status()['error'])
        self.folder.unlink()
        observe()
        self.assertIsNone(self.service.diagnostics_status()['error'])
        self.assertEqual([r['action'] for r in self.read()], ['narrator_story', 'narrator_voice'])

    def test_distinct_processes_use_distinct_paths(self):
        with patch.object(os, 'getpid', return_value=123):
            one = diagnostics.session_path()
        with patch.object(os, 'getpid', return_value=124):
            two = diagnostics.session_path()
        self.assertNotEqual(one, two)
        self.assertRegex(one.name, r'^PythonLMU_\d{8}_\d{6}_123\.jsonl$')


class ProgramPathTests(TestCase):
    def test_script_and_executable_ignore_working_directory(self):
        with patch.object(sys, 'frozen', False, create=True):
            self.assertEqual(diagnostics.program_log_directory(),
                             Path(diagnostics.__file__).resolve().parents[2] / 'logs')
        with patch.object(sys, 'frozen', True, create=True):
            self.assertEqual(diagnostics.program_log_directory(),
                             Path(sys.executable).resolve().parent / 'logs')
