package com.acme.benchjava2;


public class C600 {

    public boolean pause() {
        try {
            Thread.sleep(1);
            return true;
        } catch (InterruptedException e) {
            return false;
        }
    }
}
