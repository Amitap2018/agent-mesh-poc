package com.acme.benchjava3;

import java.util.Map;

public class C704 {

    public int sum(Map<String, Integer> m) {
        int total = 0;
        for (String k : m.keySet()) {
            total += m.get(k);
        }
        return total;
    }
}
