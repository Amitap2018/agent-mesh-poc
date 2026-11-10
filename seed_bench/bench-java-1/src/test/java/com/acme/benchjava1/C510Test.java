package com.acme.benchjava1;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C510Test {

    @Test
    void pinsBehaviour() throws Exception {
        C510 c = new C510();
        c.onClose(); assertEquals(3, c.three());
    }
}
