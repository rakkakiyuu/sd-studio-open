package com.sdstudio.mobile;

import java.util.Arrays;
import java.util.List;

public class ViewerSequenceTest {
    public static void main(String[] args) throws Exception {
        int[] raw = {3, -1, 0, 3, 4, 5, 2, 5};
        List<Integer> ids = ViewerSequence.collect(2, raw.length, i -> raw[i], id -> id != 4);
        if (!ids.equals(Arrays.asList(3, 5, 2))) throw new AssertionError(ids);
        ids = ViewerSequence.collect(9000, 3000, i -> i + 1, id -> true);
        if (ids.size() != 2001 || ids.get(2000) != 9000) throw new AssertionError();
        for (int index : new int[]{0, 1, 938, 2000, 1999, 0}) {
            for (int at = 0; at < ids.size(); at++) {
                if (ViewerSequence.nearby(ids, index, ids.get(at)) != (Math.abs(at-index) <= 1))
                    throw new AssertionError(index + "/" + at);
            }
        }
        System.out.println("PASS viewer order, missing, duplicates, limit, neighbors and jumps");
    }
}
