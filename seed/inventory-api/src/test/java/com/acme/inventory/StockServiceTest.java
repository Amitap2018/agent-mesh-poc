package com.acme.inventory;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.Test;

class StockServiceTest {

    @Test
    void receiveAndReserve() {
        StockService s = new StockService();
        s.receive("SKU-1", 10);
        assertTrue(s.reserve("SKU-1", 4));
        assertEquals(6, s.onHand("SKU-1"));
    }
}
