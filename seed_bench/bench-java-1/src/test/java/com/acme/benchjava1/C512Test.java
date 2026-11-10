package com.acme.benchjava1;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C512Test {

    @Test
    void pinsBehaviour() throws Exception {
        C512 c = new C512();
        assertTrue(c.pause());
    }
}
