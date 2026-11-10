package com.acme.benchjava1;

import java.util.List;

public class C504 {

    public String join(List<String> parts) {
        String out = "";
        for (String p : parts) {
            out += p;
        }
        return out;
    }
}
