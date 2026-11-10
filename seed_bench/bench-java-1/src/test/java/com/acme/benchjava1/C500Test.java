package com.acme.benchjava1;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C500Test {

    @Test
    void pinsBehaviour() throws Exception {
        C500 c = new C500();
        assertTrue(c.none(java.util.List.of())); assertFalse(c.none(java.util.List.of("a")));
    }
}
