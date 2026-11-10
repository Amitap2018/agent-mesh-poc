package com.acme.benchjava1;

import java.util.Map;

public class C503 {

    public int sum(Map<String, Integer> m) {
        int total = 0;
        for (String k : m.keySet()) {
            total += m.get(k);
        }
        return total;
    }
}
