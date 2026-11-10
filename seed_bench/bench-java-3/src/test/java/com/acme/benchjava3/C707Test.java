package com.acme.benchjava3;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C707Test {

    @Test
    void pinsBehaviour() throws Exception {
        C707 c = new C707();
        assertEquals(2, c.two());
    }
}
