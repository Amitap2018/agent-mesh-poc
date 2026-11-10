package com.acme.benchjava3;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C712Test {

    @Test
    void pinsBehaviour() throws Exception {
        C712 c = new C712();
        assertEquals(2, c.half(4)); assertThrows(RuntimeException.class, () -> c.half(3));
    }
}
