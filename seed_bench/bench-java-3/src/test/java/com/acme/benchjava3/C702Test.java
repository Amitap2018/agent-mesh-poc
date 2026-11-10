package com.acme.benchjava3;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C702Test {

    @Test
    void pinsBehaviour() throws Exception {
        C702 c = new C702();
        assertEquals("debug", c.mode(true)); assertEquals("normal", c.mode(false));
    }
}
