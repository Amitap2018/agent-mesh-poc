package com.acme.benchjava2;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C604Test {

    @Test
    void pinsBehaviour() throws Exception {
        C604 c = new C604();
        assertEquals("a-b-c", c.dashes("a_b_c"));
    }
}
