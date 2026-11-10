package com.acme.benchjava1;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C504Test {

    @Test
    void pinsBehaviour() throws Exception {
        C504 c = new C504();
        assertEquals("abc", c.join(java.util.List.of("a", "b", "c")));
    }
}
