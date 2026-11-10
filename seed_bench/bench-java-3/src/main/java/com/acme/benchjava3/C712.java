package com.acme.benchjava3;


public class C712 {

    public int half(int x) {
        if (x % 2 != 0) {
            throw new RuntimeException("odd input");
        }
        return x / 2;
    }
}
