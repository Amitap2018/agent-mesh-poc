package com.acme.benchjava1;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C513Test {

    @Test
    void pinsBehaviour() throws Exception {
        C513 c = new C513();
        assertEquals("diff", c.cmp(1, 2)); assertEquals("same", c.cmp(2, 2));
    }
}
