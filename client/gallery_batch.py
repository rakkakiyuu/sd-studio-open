"""Run bounded image library deletions as background tasks where HTTP only submits and checks status without waiting for file removal or SQLite locks."""
from collections import OrderedDict, deque
import re
import threading
import time
import uuid


class DeletionJobs:
    def __init__(self, delete, *, max_jobs=64, chunk_size=100):
        self.delete = delete
        self.max_jobs = max_jobs
        self.chunk_size = chunk_size
        self.lock = threading.Lock()
        self.jobs = OrderedDict()
        self.pending = deque()
        self.worker = None

    def submit(self, ids, request_id):
        if not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", request_id):
            raise ValueError("无效的批处理请求标识")
        ids = tuple(dict.fromkeys(ids))
        if not ids:
            raise ValueError("没有选中任何图片")
        if len(ids) > 256:
            raise ValueError("每批最多处理256张图片")
        with self.lock:
            for key, job in self.jobs.items():
                if job['request_id'] == request_id:
                    if job['ids'] != ids:
                        raise ValueError("批处理请求标识与图片不一致")
                    return self._snapshot(key, job)
            while len(self.jobs) >= self.max_jobs:
                expired = next((key for key, job in self.jobs.items() if job['done']), None)
                if expired is None:
                    raise ValueError("批处理任务繁忙，请稍后重试")
                del self.jobs[expired]
            key = uuid.uuid4().hex
            job = {'request_id': request_id, 'ids': ids, 'processed': 0, 'done': False,
                   'cancelled': False, 'created': time.monotonic(),
                   'result': {'ok': True, 'deleted': 0, 'deleted_ids': [], 'missing_ids': [],
                              'failed': [], 'freed_bytes': 0, 'permanent': True}}
            self.jobs[key] = job
            self.pending.append(key)
            if self.worker is None or not self.worker.is_alive():
                self.worker = threading.Thread(target=self._run, name='gallery-delete', daemon=True)
                self.worker.start()
            return self._snapshot(key, job)

    def status(self, key, *, cancel=False):
        with self.lock:
            job = self.jobs.get(key)
            if job is None:
                return {'ok': False, 'expired': True, 'error': '批处理任务已失效，请重试未完成图片'}
            if cancel:
                job['cancelled'] = True
            return self._snapshot(key, job)

    @staticmethod
    def _snapshot(key, job):
        result = {k: list(v) if isinstance(v, list) else v for k, v in job['result'].items()}
        return {'ok': True, 'operation_id': key, 'done': job['done'],
                'processed': job['processed'], 'total': len(job['ids']),
                'cancelled': job['cancelled'], 'result': result}

    def _run(self):
        while True:
            with self.lock:
                if not self.pending:
                    self.worker = None
                    return
                key = self.pending.popleft()
                job = self.jobs[key]
            for offset in range(0, len(job['ids']), self.chunk_size):
                with self.lock:
                    if job['cancelled']:
                        break
                chunk = list(job['ids'][offset:offset + self.chunk_size])
                try:
                    def progress(count, job=job, offset=offset):
                        with self.lock:
                            job['processed'] = offset + count
                    def cancelled(job=job):
                        with self.lock:
                            return job['cancelled']
                    result = self.delete(chunk, progress=progress, cancelled=cancelled)
                except Exception as error:
                    result = {'failed': [{'id': image, 'error': str(error)} for image in chunk]}
                with self.lock:
                    for name in ['deleted_ids', 'missing_ids', 'failed']:
                        job['result'][name].extend(result.get(name, []))
                    job['result']['deleted'] = len(job['result']['deleted_ids'])
                    job['result']['freed_bytes'] += result.get('freed_bytes', 0)
                    job['processed'] = offset + result.get('processed', len(chunk))
            with self.lock:
                job['done'] = True
