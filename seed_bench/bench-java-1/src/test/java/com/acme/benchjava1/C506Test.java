package com.acme.benchjava1;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C506Test {

    @Test
    void pinsBehaviour() throws Exception {
        C506 c = new C506();
        assertEquals(2, c.two());
    }
}
