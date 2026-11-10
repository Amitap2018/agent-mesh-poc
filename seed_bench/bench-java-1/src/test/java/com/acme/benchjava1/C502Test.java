package com.acme.benchjava1;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C502Test {

    @Test
    void pinsBehaviour() throws Exception {
        C502 c = new C502();
        assertTrue(c.positive(1)); assertFalse(c.positive(0));
    }
}
