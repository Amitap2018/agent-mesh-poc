package com.acme.benchjava2;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C603Test {

    @Test
    void pinsBehaviour() throws Exception {
        C603 c = new C603();
        assertTrue(c.same("Ab", "aB")); assertFalse(c.same("a", "b"));
    }
}
