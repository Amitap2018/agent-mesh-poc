package com.acme.benchjava3;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C701Test {

    @Test
    void pinsBehaviour() throws Exception {
        C701 c = new C701();
        assertTrue(c.none(java.util.List.of())); assertFalse(c.none(java.util.List.of("a")));
    }
}
