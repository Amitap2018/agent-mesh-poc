package com.acme.benchjava2;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C610Test {

    @Test
    void pinsBehaviour() throws Exception {
        C610 c = new C610();
        assertEquals(86400000L, c.millis(1)); assertEquals(-1702967296L, c.millis(30));
    }
}
