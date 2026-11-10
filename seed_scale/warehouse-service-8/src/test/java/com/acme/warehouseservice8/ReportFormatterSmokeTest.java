package com.acme.warehouseservice8;

import static org.junit.jupiter.api.Assertions.assertNotNull;

import org.junit.jupiter.api.Test;

class ReportFormatterSmokeTest {

    @Test
    void constructs() {
        assertNotNull(new ReportFormatter());
    }
}
