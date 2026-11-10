package com.acme.benchjava2;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C600Test {

    @Test
    void pinsBehaviour() throws Exception {
        C600 c = new C600();
        assertTrue(c.pause());
    }
}
