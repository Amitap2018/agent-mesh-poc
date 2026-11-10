package com.acme.benchjava1;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C517Test {

    @Test
    void pinsBehaviour() throws Exception {
        C517 c = new C517();
        assertEquals("ready", c.label());
    }
}
