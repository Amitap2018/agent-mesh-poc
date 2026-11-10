package com.acme.benchjava1;


public class C511 {

    public int half(int x) {
        if (x % 2 != 0) {
            throw new RuntimeException("odd input");
        }
        return x / 2;
    }
}
