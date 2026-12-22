package com.sdstudio.mobile;

import java.io.InterruptedIOException;
import java.net.HttpURLConnection;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/* Tracks online catalog GET requests only; canceling search does not interrupt downloads, gallery, or heartbeat. */
final class CatalogRequests {
    private static final class Call {
        volatile boolean cancelled;
        volatile HttpURLConnection connection;
    }

    private final ExecutorService pool = Executors.newFixedThreadPool(2);
    private final ConcurrentHashMap<String, Call> calls = new ConcurrentHashMap<>();
    private final ThreadLocal<Call> current = new ThreadLocal<>();

    void submit(String id, Runnable task) {
        Call call = new Call();
        if (calls.putIfAbsent(id, call) != null) return;
        try {
            pool.execute(() -> {
                current.set(call);
                try {
                    if (!call.cancelled) task.run();
                } finally {
                    current.remove();
                    calls.remove(id, call);
                }
            });
        } catch (RuntimeException e) {
            calls.remove(id, call);
            throw e;
        }
    }

    void attach(HttpURLConnection connection) throws InterruptedIOException {
        Call call = current.get();
        if (call == null) return;
        call.connection = connection;
        if (call.cancelled) {
            connection.disconnect();
            throw new InterruptedIOException("Catalog request cancelled");
        }
    }

    void cancel(String id) {
        Call call = calls.remove(id);
        if (call == null) return;
        call.cancelled = true;
        HttpURLConnection connection = call.connection;
        if (connection != null) connection.disconnect();
    }

    void shutdownNow() {
        pool.shutdownNow();
        for (String id : calls.keySet()) cancel(id);
    }
}
