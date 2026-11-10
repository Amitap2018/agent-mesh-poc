package com.acme.benchjava1;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C514Test {

    @Test
    void pinsBehaviour() throws Exception {
        C514 c = new C514();
        assertTrue(c.isOk("ok")); assertFalse(c.isOk("no"));
    }
}
