package com.acme.benchjava2;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C616Test {

    @Test
    void pinsBehaviour() throws Exception {
        C616 c = new C616();
        assertEquals(3, c.sum(java.util.Map.of("a", 1, "b", 2)));
    }
}
