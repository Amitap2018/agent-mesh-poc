package com.acme.benchjava2;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C608Test {

    @Test
    void pinsBehaviour() throws Exception {
        C608 c = new C608();
        assertEquals(4, c.four());
    }
}
