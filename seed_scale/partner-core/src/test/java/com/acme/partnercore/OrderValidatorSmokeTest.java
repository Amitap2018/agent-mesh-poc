package com.acme.partnercore;

import static org.junit.jupiter.api.Assertions.assertNotNull;

import org.junit.jupiter.api.Test;

class OrderValidatorSmokeTest {

    @Test
    void constructs() {
        assertNotNull(new OrderValidator());
    }
}
