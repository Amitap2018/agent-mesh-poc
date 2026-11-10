package com.acme.benchjava3;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C703Test {

    @Test
    void pinsBehaviour() throws Exception {
        C703 c = new C703();
        assertTrue(c.positive(1)); assertFalse(c.positive(0));
    }
}
