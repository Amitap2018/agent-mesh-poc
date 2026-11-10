package com.acme.benchjava2;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class C606Test {

    @Test
    void pinsBehaviour() throws Exception {
        C606 c = new C606();
        assertEquals("x", c.echo("x"));
    }
}
