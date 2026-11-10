package com.acme.benchjava2;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C611Test {

    @Test
    void pinsBehaviour() throws Exception {
        C611 c = new C611();
        assertEquals("0.5", c.tenth());
    }
}
