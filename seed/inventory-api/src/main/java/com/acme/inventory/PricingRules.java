package com.acme.inventory;

public class PricingRules {

    public double bulkPrice(double unitPrice, int qty) {
        if (unitPrice < 0 || qty < 0) {
            throw new IllegalArgumentException("negative input");
        }
        double total = unitPrice * qty;
        if (qty >= 1000) {
            return total * 0.80;
        } else if (qty >= 100) {
            return total * 0.90;
        } else if (qty >= 10) {
            return total * 0.95;
        }
        return total;
    }

    public double clearancePrice(double price, int daysInStock) {
        if (daysInStock > 365) {
            return price * 0.5;
        }
        if (daysInStock > 180) {
            return price * 0.7;
        }
        return price;
    }
}
