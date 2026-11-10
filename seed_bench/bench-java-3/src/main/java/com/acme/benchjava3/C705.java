package com.acme.benchjava3;

import java.util.List;

public class C705 {

    public String join(List<String> parts) {
        String out = "";
        for (String p : parts) {
            out += p;
        }
        return out;
    }
}
