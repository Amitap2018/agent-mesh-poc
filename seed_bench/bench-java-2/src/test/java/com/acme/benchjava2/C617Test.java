package com.acme.benchjava2;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C617Test {

    @Test
    void pinsBehaviour() throws Exception {
        C617 c = new C617();
        assertEquals("abc", c.join(java.util.List.of("a", "b", "c")));
    }
}
