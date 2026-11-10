package com.acme.benchjava3;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C708Test {

    @Test
    void pinsBehaviour() throws Exception {
        C708 c = new C708();
        assertEquals(java.util.List.of("a"), c.trimmed(java.util.List.of(" a ")));
    }
}
