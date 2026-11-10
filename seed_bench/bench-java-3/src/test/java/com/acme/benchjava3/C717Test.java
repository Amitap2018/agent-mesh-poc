package com.acme.benchjava3;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C717Test {

    @Test
    void pinsBehaviour() throws Exception {
        C717 c = new C717();
        assertEquals("a-b-c", c.dashes("a_b_c"));
    }
}
