package com.acme.benchjava3;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C711Test {

    @Test
    void pinsBehaviour() throws Exception {
        C711 c = new C711();
        c.onClose(); assertEquals(3, c.three());
    }
}
