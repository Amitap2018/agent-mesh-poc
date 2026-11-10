package com.acme.benchjava1;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C511Test {

    @Test
    void pinsBehaviour() throws Exception {
        C511 c = new C511();
        assertEquals(2, c.half(4)); assertThrows(RuntimeException.class, () -> c.half(3));
    }
}
