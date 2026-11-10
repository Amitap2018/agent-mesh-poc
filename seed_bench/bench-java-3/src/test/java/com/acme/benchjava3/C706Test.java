package com.acme.benchjava3;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C706Test {

    @Test
    void pinsBehaviour() throws Exception {
        C706 c = new C706();
        assertEquals(1, c.one());
    }
}
