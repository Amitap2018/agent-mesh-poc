package com.acme.benchjava1;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C503Test {

    @Test
    void pinsBehaviour() throws Exception {
        C503 c = new C503();
        assertEquals(3, c.sum(java.util.Map.of("a", 1, "b", 2)));
    }
}
