package com.acme.benchjava2;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C601Test {

    @Test
    void pinsBehaviour() throws Exception {
        C601 c = new C601();
        assertEquals("diff", c.cmp(1, 2)); assertEquals("same", c.cmp(2, 2));
    }
}
