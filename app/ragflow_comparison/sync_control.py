"""Cooperative pause/stop at durable RAGFlow request boundaries."""
import json
import secrets
import threading
from dynamic_kb_demo.core import now

BUSY = ('QUEUED', 'RUNNING', 'PAUSING', 'PAUSED', 'CANCELLING')


class SyncStopped(Exception):
    pass


class SyncControl:
    def __init__(self, workspace, identifier, document_ids, action):
        self.workspace = workspace
        self.id = identifier
        self.condition = threading.Condition(threading.RLock())
        self.desired = 'RUN'
        self.state = 'QUEUED'
        self.finished = False
        self.started = False
        self.progress_value = 0
        self.message = '等待同步'
        self.result = dict(document_ids=list(document_ids), action=action, real_service=True)

    def persist(self, state, message):
        self.state = state
        self.workspace.task_update(self.id, state, self.progress_value, message, self.result)

    def request(self, action):
        with self.condition:
            if self.result['action']=='remove':raise ValueError('移除任务会保存逐项进度；请等待结束，失败后可重试清理')
            if self.finished:
                raise ValueError('任务已经结束，请刷新状态；已完成的片段会在下次同步时复用')
            if self.desired == 'STOP':
                if action == 'stop':
                    return dict(task_id=self.id, state=self.state)
                raise ValueError('任务正在停止，不能再暂停或继续')
            if action == 'pause':
                if self.desired != 'PAUSE':
                    self.desired = 'PAUSE'
                    self.persist('PAUSING', '正在暂停，等待当前请求完成；'+self.message)
            elif action == 'resume':
                self.desired = 'RUN'
                self.persist('RUNNING' if self.started else 'QUEUED', '继续同步；'+self.message)
            elif action == 'stop':
                self.desired = 'STOP'
                if self.started:
                    self.persist('CANCELLING', '正在停止，等待当前请求完成；已写入片段会保留')
                else:
                    self.finished = True
                    self.persist('CANCELLED', '已停止，任务尚未开始；可重新勾选资料同步')
            else:
                raise ValueError('未知任务控制操作')
            self.condition.notify_all()
            return dict(task_id=self.id, state=self.state)

    def checkpoint(self):
        with self.condition:
            if self.desired == 'STOP':
                raise SyncStopped()
            if self.desired == 'PAUSE':
                self.persist('PAUSED', '已暂停，已完成片段保留；'+self.message)
                while self.desired == 'PAUSE':
                    self.condition.wait()
                if self.desired == 'STOP':
                    raise SyncStopped()
                self.persist('RUNNING', '继续同步；'+self.message)

    def start(self):
        with self.condition:
            self.started = True
            self.checkpoint()

    def progress(self, value, message, reports=None):
        with self.condition:
            self.checkpoint()
            self.progress_value = value
            self.message = message
            if reports is not None:
                self.result['reports'] = list(reports)
            self.persist('RUNNING', message)

    def finish(self, state, message, reports=None, error=None):
        with self.condition:
            if self.finished:
                return
            if reports is not None:
                self.result['reports'] = list(reports)
            if error:
                self.result['error'] = error
            if self.desired == 'STOP':
                state = 'CANCELLED'
                message = '已停止；已完成片段保留。再次勾选这些资料同步时会复用已有片段。'
            if state == 'DONE':
                self.progress_value = 100
            self.finished = True
            self.persist(state, message)
            self.condition.notify_all()


class SyncManager:
    def __init__(self, workspace):
        self.workspace = workspace
        self.lock = threading.RLock()
        self.controls = {}

    def recover(self):
        db = self.workspace.db()
        try:
            db.db.execute("UPDATE workspace_tasks SET state='INTERRUPTED',message='服务已重启，同步未继续；已完成片段保留，请重新勾选资料同步' WHERE id LIKE 'RF-%' AND state IN ('QUEUED','RUNNING','PAUSING','PAUSED','CANCELLING')")
            db.db.commit()
        finally:
            db.close()

    def create(self, document_ids, action):
        with self.lock:
            if any(not c.finished for c in self.controls.values()):
                raise ValueError('已有同步任务，请先继续或停止当前任务')
            identifier = 'RF-'+secrets.token_hex(6)
            control = SyncControl(self.workspace, identifier, document_ids, action)
            db = self.workspace.db()
            try:
                db.db.execute('INSERT INTO workspace_tasks VALUES(?,?,?,?,?,?)',
                    (identifier, 'QUEUED', 0, '等待RAGFlow处理', json.dumps(control.result), now()))
                db.db.commit()
            finally:
                db.close()
            self.controls = {identifier: control}
            return control

    def request(self, identifier, action):
        with self.lock:
            control = self.controls.get(identifier)
        if not control:
            raise ValueError('任务已经结束或服务已重启，请刷新状态；重新同步会复用已完成片段')
        return control.request(action)

    def active_ids(self):
        with self.lock:
            return [identifier for identifier, c in self.controls.items() if not c.finished and c.result['action']!='remove']
