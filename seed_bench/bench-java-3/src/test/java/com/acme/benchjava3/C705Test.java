package com.acme.benchjava3;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C705Test {

    @Test
    void pinsBehaviour() throws Exception {
        C705 c = new C705();
        assertEquals("abc", c.join(java.util.List.of("a", "b", "c")));
    }
}
