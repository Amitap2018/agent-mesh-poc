package com.acme.benchjava2;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C605Test {

    @Test
    void pinsBehaviour() throws Exception {
        C605 c = new C605();
        assertEquals("ready", c.label());
    }
}
