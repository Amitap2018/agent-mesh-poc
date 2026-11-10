package com.acme.benchjava3;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C714Test {

    @Test
    void pinsBehaviour() throws Exception {
        C714 c = new C714();
        assertEquals("diff", c.cmp(1, 2)); assertEquals("same", c.cmp(2, 2));
    }
}
