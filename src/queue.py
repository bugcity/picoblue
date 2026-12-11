import _thread


class Queue:
    """_threadモジュール向けのスレッドセーフなキュー"""
    def __init__(self):
        self.queue = []
        self.lock = _thread.allocate_lock()  # 手動でロック管理

    def put(self, item):
        """キューにアイテムを追加"""
        with self.lock:
            self.queue.append(item)

    def get(self):
        """キューからアイテムを取得（存在しない場合はNoneを返す）"""
        with self.lock:
            if self.queue:
                return self.queue.pop(0)
            return None

    def empty(self):
        """キューが空かを確認"""
        with self.lock:
            return len(self.queue) == 0
