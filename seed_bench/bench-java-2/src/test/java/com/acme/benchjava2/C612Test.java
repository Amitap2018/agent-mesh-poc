package com.acme.benchjava2;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C612Test {

    @Test
    void pinsBehaviour() throws Exception {
        C612 c = new C612();
        assertEquals("12", c.show(12));
    }
}
