package com.acme.benchjava3;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C710Test {

    @Test
    void pinsBehaviour() throws Exception {
        C710 c = new C710();
        assertEquals(0, c.clamp(-5)); assertEquals(4, c.clamp(4));
    }
}
