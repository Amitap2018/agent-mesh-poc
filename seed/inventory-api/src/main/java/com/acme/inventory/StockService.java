package com.acme.inventory;

import java.util.HashMap;
import java.util.Map;

public class StockService {

    private final Map<String, Integer> stock = new HashMap<>();

    public void receive(String sku, int qty) {
        if (sku == null || sku.isBlank()) {
            throw new IllegalArgumentException("sku required");
        }
        if (qty <= 0) {
            throw new IllegalArgumentException("qty must be positive");
        }
        stock.merge(sku, qty, Integer::sum);
    }

    public boolean reserve(String sku, int qty) {
        Integer onHand = stock.get(sku);
        if (onHand == null || onHand < qty) {
            return false;
        }
        stock.put(sku, onHand - qty);
        return true;
    }

    public int onHand(String sku) {
        return stock.getOrDefault(sku, 0);
    }

    public String reorderStatus(String sku, int reorderPoint) {
        int qty = onHand(sku);
        if (qty == 0) {
            return "OUT_OF_STOCK";
        } else if (qty <= reorderPoint) {
            return "REORDER";
        } else if (qty > reorderPoint * 10) {
            return "OVERSTOCK";
        }
        return "OK";
    }
}
