package com.acme.benchjava3;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C716Test {

    @Test
    void pinsBehaviour() throws Exception {
        C716 c = new C716();
        assertTrue(c.same("Ab", "aB")); assertFalse(c.same("a", "b"));
    }
}
