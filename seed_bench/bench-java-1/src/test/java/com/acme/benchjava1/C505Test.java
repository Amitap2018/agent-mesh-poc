package com.acme.benchjava1;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C505Test {

    @Test
    void pinsBehaviour() throws Exception {
        C505 c = new C505();
        assertEquals(1, c.one());
    }
}
