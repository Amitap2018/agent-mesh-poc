package com.acme.benchjava2;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C613Test {

    @Test
    void pinsBehaviour() throws Exception {
        C613 c = new C613();
        assertTrue(c.none(java.util.List.of())); assertFalse(c.none(java.util.List.of("a")));
    }
}
