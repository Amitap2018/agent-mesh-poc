package com.acme.benchjava2;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C615Test {

    @Test
    void pinsBehaviour() throws Exception {
        C615 c = new C615();
        assertTrue(c.positive(1)); assertFalse(c.positive(0));
    }
}
