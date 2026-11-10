package com.acme.benchjava1;

import java.util.List;
import java.util.stream.Collectors;

public class C507 {

    public List<String> trimmed(List<String> in) {
        return in.stream().map(s -> s.trim()).collect(Collectors.toList());
    }
}
