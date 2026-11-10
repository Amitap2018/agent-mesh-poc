package com.acme.benchjava2;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C602Test {

    @Test
    void pinsBehaviour() throws Exception {
        C602 c = new C602();
        assertTrue(c.isOk("ok")); assertFalse(c.isOk("no"));
    }
}
