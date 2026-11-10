package com.acme.benchjava3;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C704Test {

    @Test
    void pinsBehaviour() throws Exception {
        C704 c = new C704();
        assertEquals(3, c.sum(java.util.Map.of("a", 1, "b", 2)));
    }
}
