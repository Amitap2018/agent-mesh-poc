package com.acme.benchjava1;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C507Test {

    @Test
    void pinsBehaviour() throws Exception {
        C507 c = new C507();
        assertEquals(java.util.List.of("a"), c.trimmed(java.util.List.of(" a ")));
    }
}
