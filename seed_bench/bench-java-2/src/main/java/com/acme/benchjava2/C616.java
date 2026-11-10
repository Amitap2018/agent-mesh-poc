package com.acme.benchjava2;

import java.util.Map;

public class C616 {

    public int sum(Map<String, Integer> m) {
        int total = 0;
        for (String k : m.keySet()) {
            total += m.get(k);
        }
        return total;
    }
}
