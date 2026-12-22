package com.sdstudio.mobile;

import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.function.IntPredicate;

/** The selected image must remain reachable even outside the page supplied by the WebView. */
final class ViewerSequence {
    private ViewerSequence() {}

    interface Source { int get(int index) throws Exception; }

    static List<Integer> collect(int selected, int count, Source source, IntPredicate available) throws Exception {
        LinkedHashSet<Integer> ids = new LinkedHashSet<>();
        for (int i = 0; i < Math.min(count, 2000); i++) {
            int id = source.get(i);
            if (id > 0 && !ids.contains(id) && available.test(id)) ids.add(id);
        }
        ids.add(selected);
        return new ArrayList<>(ids);
    }

    static boolean nearby(List<Integer> ids, int index, int id) {
        for (int at = Math.max(0, index - 1); at <= index + 1 && at < ids.size(); at++) {
            if (ids.get(at) == id) return true;
        }
        return false;
    }
}
