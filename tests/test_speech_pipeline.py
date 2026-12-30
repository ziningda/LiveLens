"""Exercise early recognition, late sentence changes and ordered handoff."""
from pathlib import Path
import sys, time, unittest
import threading
from types import SimpleNamespace
from unittest.mock import Mock
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import session, live_audio


class AudioPipeline(unittest.TestCase):
    def setUp(self):
        self.events=[]
        self.worker=session.Session(session.Options((0,0,320,240),screen=False),
                                    lambda key,msg:self.events.append((key,msg)))
        self.worker.translator=SimpleNamespace(translate=lambda args,src,dst:args)
        self.asr=Mock(side_effect=lambda data,lang:(str(len(data)),"en"))
        self.worker.speech=SimpleNamespace(transcribe=self.asr)

    def tearDown(self):
        self.worker.close()
        for thread in self.worker.threads:
            thread.join(2)
            self.assertFalse(thread.is_alive())
        self.assertNotIn("error",[k for k,v in self.events],self.events)

    def wait_for(self,predicate):
        end=time.monotonic()+3
        while not predicate() and time.monotonic()<end:
            time.sleep(.005)
        self.assertTrue(predicate(),self.events)

    def start(self):
        self.worker._launch(self.worker._phrases)
        self.worker._launch(self.worker._translate_speech)

    def test_early_work_only_when_pause_is_confirmed(self):
        self.start()
        gate=live_audio.Phrases(16000,self.worker._on_phrase,3.6,self.worker._prepare_pause)
        a=np.full(320,.2,np.float32)
        blank=np.zeros_like(a)
        for i in range(100):
            gate.feed(a if i<90 else blank, time.monotonic())
        self.wait_for(lambda:self.asr.call_count==1)
        self.assertFalse(self.events)
        for i in range(9):gate.feed(blank,time.monotonic())
        self.wait_for(lambda:len(self.events)==1)
        self.assertEqual(self.events[0][0],"spoken")
        self.assertEqual(self.events[0][1][2],str((90+6)*320))
        self.assertEqual(self.asr.call_count,1)

    def test_sentence_resumes_after_short_pause(self):
        self.start()
        gate=live_audio.Phrases(16000,self.worker._on_phrase,3.6,self.worker._prepare_pause)
        a=np.full(320,.2,np.float32)
        zero=np.zeros_like(a)
        for v,n in [(a,50),(zero,12)]:
            for i in range(n):gate.feed(v,time.monotonic())
        self.wait_for(lambda:self.asr.call_count==1)
        self.assertFalse(self.events)
        for v,n in [(a,40),(zero,19)]:
            for i in range(n):gate.feed(v,time.monotonic())
        self.wait_for(lambda:len(self.events)==1)
        self.assertEqual(self.asr.call_count,2)
        self.assertEqual(self.events[0][1][2],str((50+12+40+6)*320))
        self.assertEqual(self.events[0][0],"spoken")

    def test_changed_samples_same_duration_cannot_reuse(self):
        self.start()
        a=np.ones(3200,np.float32)
        now=time.monotonic()
        self.worker._prepare_pause(a,now-.2,now)
        self.wait_for(lambda:self.asr.call_count==1)
        self.worker._on_phrase(-a,now-.2,now)
        self.wait_for(lambda:len(self.events)==1)
        self.assertEqual(self.asr.call_count,2)
        np.testing.assert_array_equal(self.asr.call_args.args[0],-a)

    def test_busy_worker_skips_draft(self):
        a=np.ones(3200,np.float32)
        self.worker._on_phrase(a,5,6)
        self.worker._prepare_pause(a,6,7)
        self.assertEqual(self.worker.clips.qsize(),1)
        self.assertFalse(self.worker.clips.get_nowait()[-1])

    def test_overlap_keeps_order(self):
        busy=threading.Event()
        release=threading.Event()
        def mt(texts,src,dst):
            busy.set()
            release.wait(3)
            return texts
        self.worker.translator.translate=mt
        self.start()
        now=time.monotonic()
        self.worker._on_phrase(np.ones(3200),now-.2,now)
        try:
            self.assertTrue(busy.wait(2))
            self.worker._on_phrase(np.ones(6400),now,now+.4)
            self.wait_for(lambda:not self.worker.transcripts.empty())
            self.assertEqual(self.asr.call_count,2)
            self.assertFalse(self.events)
        finally:
            release.set()
        self.wait_for(lambda:len(self.events)==2)
        self.assertEqual([(k,v[2]) for k,v in self.events],[("spoken","3200"),("spoken","6400")])

    def test_stale_phrase_goes_to_history_only(self):
        busy=threading.Event()
        release=threading.Event()
        def mt(texts,src,dst):
            busy.set()
            release.wait(3)
            return texts
        self.worker.translator.translate=mt
        self.start()
        now=time.monotonic()
        self.worker._on_phrase(np.ones(3200),now-6,now-5)
        try:
            self.assertTrue(busy.wait(2))
            self.worker._on_phrase(np.ones(6400),now-.4,now)
            self.wait_for(lambda:not self.worker.transcripts.empty())
        finally:
            release.set()
        self.wait_for(lambda:len(self.events)==2)
        self.assertEqual([(k,v[2]) for k,v in self.events],[("speech_history","3200"),("spoken","6400")])

    def test_slow_or_failed_early_attempt_retries_confirmed(self):
        self.asr.side_effect=[RuntimeError("early test"),("final","en")]
        self.start()
        a=np.ones(3200,np.float32)
        now=time.monotonic()
        self.worker._prepare_pause(a,now-.2,now)
        self.wait_for(lambda:self.asr.call_count==1)
        self.worker._on_phrase(a,now-.2,now)
        self.wait_for(lambda:len(self.events)==1)
        self.assertEqual(self.events[0][1][2],"final")
        self.assertEqual(self.asr.call_count,2)
