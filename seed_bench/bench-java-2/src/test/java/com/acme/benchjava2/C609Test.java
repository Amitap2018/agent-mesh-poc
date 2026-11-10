package com.acme.benchjava2;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C609Test {

    @Test
    void pinsBehaviour() throws Exception {
        C609 c = new C609();
        assertEquals(2, c.regions()); assertEquals("eu", C609.REGIONS[0]);
    }
}
