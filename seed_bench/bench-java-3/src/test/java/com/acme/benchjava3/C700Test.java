package com.acme.benchjava3;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C700Test {

    @Test
    void pinsBehaviour() throws Exception {
        C700 c = new C700();
        assertEquals("12", c.show(12));
    }
}
