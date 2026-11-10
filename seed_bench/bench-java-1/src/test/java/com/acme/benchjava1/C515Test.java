package com.acme.benchjava1;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C515Test {

    @Test
    void pinsBehaviour() throws Exception {
        C515 c = new C515();
        assertTrue(c.same("Ab", "aB")); assertFalse(c.same("a", "b"));
    }
}
