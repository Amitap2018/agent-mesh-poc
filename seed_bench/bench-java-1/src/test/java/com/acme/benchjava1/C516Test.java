package com.acme.benchjava1;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C516Test {

    @Test
    void pinsBehaviour() throws Exception {
        C516 c = new C516();
        assertEquals("a-b-c", c.dashes("a_b_c"));
    }
}
