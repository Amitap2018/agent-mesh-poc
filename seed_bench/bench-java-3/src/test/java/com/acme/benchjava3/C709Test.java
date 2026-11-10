package com.acme.benchjava3;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C709Test {

    @Test
    void pinsBehaviour() throws Exception {
        C709 c = new C709();
        assertEquals(5, c.add(2, 3));
    }
}
