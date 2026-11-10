package com.acme.benchjava3;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C715Test {

    @Test
    void pinsBehaviour() throws Exception {
        C715 c = new C715();
        assertTrue(c.isOk("ok")); assertFalse(c.isOk("no"));
    }
}
