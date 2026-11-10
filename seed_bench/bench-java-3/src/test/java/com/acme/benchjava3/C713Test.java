package com.acme.benchjava3;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C713Test {

    @Test
    void pinsBehaviour() throws Exception {
        C713 c = new C713();
        assertTrue(c.pause());
    }
}
