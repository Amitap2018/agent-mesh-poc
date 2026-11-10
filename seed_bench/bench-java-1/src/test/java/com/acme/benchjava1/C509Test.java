package com.acme.benchjava1;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C509Test {

    @Test
    void pinsBehaviour() throws Exception {
        C509 c = new C509();
        assertEquals(0, c.clamp(-5)); assertEquals(4, c.clamp(4));
    }
}
