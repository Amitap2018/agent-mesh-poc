package com.acme.benchjava1;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C501Test {

    @Test
    void pinsBehaviour() throws Exception {
        C501 c = new C501();
        assertEquals("debug", c.mode(true)); assertEquals("normal", c.mode(false));
    }
}
