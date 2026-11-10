package com.acme.payrollcore;

import static org.junit.jupiter.api.Assertions.assertNotNull;

import org.junit.jupiter.api.Test;

class DiscountEngineSmokeTest {

    @Test
    void constructs() {
        assertNotNull(new DiscountEngine());
    }
}
