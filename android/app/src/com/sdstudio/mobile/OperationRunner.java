package com.sdstudio.mobile;

import java.util.HashSet;
import java.util.Set;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;

/** Activity 后台操作的统一入口：同名操作去重、限制线程和队列、统一关闭。 */
final class OperationRunner implements AutoCloseable {
    private final Set<String> pending = new HashSet<>();
    private final ThreadPoolExecutor executor;
    private boolean closed;

    OperationRunner() {
        executor = new ThreadPoolExecutor(3, 3, 0L, TimeUnit.MILLISECONDS,
                new ArrayBlockingQueue<>(12), task -> {
                    Thread thread = new Thread(task, "sd-shell-operation");
                    thread.setDaemon(true);
                    return thread;
                });
    }

    synchronized boolean execute(String key, Runnable task) {
        if (closed || !pending.add(key)) return false;
        try {
            executor.execute(() -> {
                try {
                    task.run();
                } finally {
                    synchronized (OperationRunner.this) {
                        pending.remove(key);
                    }
                }
            });
            return true;
        } catch (RejectedExecutionException error) {
            pending.remove(key);
            return false;
        }
    }

    @Override public synchronized void close() {
        closed = true;
        executor.shutdownNow();
        pending.clear();
    }
}
