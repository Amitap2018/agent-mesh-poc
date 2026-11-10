package com.acme.benchjava2;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C614Test {

    @Test
    void pinsBehaviour() throws Exception {
        C614 c = new C614();
        assertEquals("debug", c.mode(true)); assertEquals("normal", c.mode(false));
    }
}
