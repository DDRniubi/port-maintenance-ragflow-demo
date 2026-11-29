"""Concurrency and durability checks without external services or model calls."""
import json
from pathlib import Path
import sqlite3
import threading
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from .sync_control import SyncManager, SyncStopped


class TestWorkspace:
    def __init__(self, folder):
        self.path=Path(folder)/'tasks.sqlite'
        self.paused=threading.Event()
        db=self.db()
        db.db.execute('CREATE TABLE workspace_tasks(id TEXT PRIMARY KEY,state TEXT,progress INTEGER,message TEXT,result TEXT,created TEXT)')
        db.db.commit();db.close()

    def db(self):
        connection=sqlite3.connect(self.path,timeout=5)
        connection.row_factory=sqlite3.Row
        return SimpleNamespace(db=connection,close=connection.close)

    def task_update(self, task, state, progress, message, result):
        db=self.db()
        try:
            db.db.execute('UPDATE workspace_tasks SET state=?,progress=?,message=?,result=? WHERE id=?',
                (state,progress,message,json.dumps(result),task));db.db.commit()
        finally:db.close()
        if state=='PAUSED':self.paused.set()

    def task(self, identifier):
        db=self.db()
        try:return dict(db.db.execute('SELECT * FROM workspace_tasks WHERE id=?',(identifier,)).fetchone())
        finally:db.close()


class SyncControlTests(TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.workspace=TestWorkspace(self.temp.name)
        self.manager=SyncManager(self.workspace)
        self.control=self.manager.create(['TEST-DOC'],'sync')

    def test_pause_waits_at_boundary_and_resume_continues(self):
        c=self.control;c.start();c.progress(35,'TEST fragment 3/10')
        self.manager.request(c.id,'pause')
        passed=threading.Event()
        def run():
            try:c.checkpoint();passed.set()
            except SyncStopped:pass
        worker=threading.Thread(target=run,daemon=True);worker.start()
        try:
            self.assertTrue(self.workspace.paused.wait(3))
            self.assertFalse(passed.is_set())
            self.assertEqual(self.workspace.task(c.id)['state'],'PAUSED')
            self.manager.request(c.id,'resume')
            self.assertTrue(passed.wait(3));worker.join(3)
            self.assertEqual(self.workspace.task(c.id)['progress'],35)
        finally:
            if worker.is_alive():self.manager.request(c.id,'stop');worker.join(3)

    def test_stop_while_paused_wakes_worker_and_keeps_progress(self):
        c=self.control;c.start();c.progress(42,'TEST saved fragment')
        self.manager.request(c.id,'pause')
        stopped=threading.Event()
        def run():
            try:c.checkpoint()
            except SyncStopped:c.finish('CANCELLED','TEST stopped');stopped.set()
        worker=threading.Thread(target=run,daemon=True);worker.start()
        try:
            self.assertTrue(self.workspace.paused.wait(3))
            self.manager.request(c.id,'stop')
            self.assertTrue(stopped.wait(3));worker.join(3)
            task=self.workspace.task(c.id)
            self.assertEqual(task['state'],'CANCELLED');self.assertEqual(task['progress'],42)
            self.assertEqual(json.loads(task['result'])['document_ids'],['TEST-DOC'])
        finally:
            if worker.is_alive():self.manager.request(c.id,'stop');worker.join(3)

    def test_queued_stop_never_starts_remote_work(self):
        c=self.control;self.manager.request(c.id,'stop')
        self.assertEqual(self.workspace.task(c.id)['state'],'CANCELLED')
        with self.assertRaises(SyncStopped):c.start()
        self.assertEqual(self.manager.active_ids(),[])

    def test_inflight_stop_finishes_only_at_checkpoint(self):
        c=self.control;c.start();c.progress(17,'TEST inflight request')
        self.manager.request(c.id,'stop')
        self.assertEqual(self.workspace.task(c.id)['state'],'CANCELLING')
        with self.assertRaises(SyncStopped):c.checkpoint()
        c.finish('DONE','TEST completion raced with stop')
        self.assertEqual(self.workspace.task(c.id)['state'],'CANCELLED')
        self.assertEqual(self.workspace.task(c.id)['progress'],17)

    def test_terminal_task_cannot_be_resumed_or_duplicate_started(self):
        with self.assertRaises(ValueError):self.manager.create(['OTHER'],'sync')
        self.control.finish('DONE','TEST complete')
        with self.assertRaises(ValueError):self.manager.request(self.control.id,'resume')
        next_control=self.manager.create(['OTHER'],'sync')
        self.assertNotEqual(next_control.id,self.control.id)

    def test_restart_marks_paused_task_interrupted_without_auto_upload(self):
        self.control.start();self.manager.request(self.control.id,'pause')
        restarted=SyncManager(self.workspace);restarted.recover()
        self.assertEqual(self.workspace.task(self.control.id)['state'],'INTERRUPTED')
        self.assertEqual(restarted.active_ids(),[])
