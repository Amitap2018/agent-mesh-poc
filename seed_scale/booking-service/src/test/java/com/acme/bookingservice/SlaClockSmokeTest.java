package com.acme.bookingservice;

import static org.junit.jupiter.api.Assertions.assertNotNull;

import org.junit.jupiter.api.Test;

class SlaClockSmokeTest {

    @Test
    void constructs() {
        assertNotNull(new SlaClock());
    }
}
