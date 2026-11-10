package com.acme.benchjava1;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C508Test {

    @Test
    void pinsBehaviour() throws Exception {
        C508 c = new C508();
        assertEquals(5, c.add(2, 3));
    }
}
