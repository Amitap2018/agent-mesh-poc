package com.acme.warehouseservice8;

public class DiscountEngine {

    public double seasonal(double price, String season) {
        if (price < 0) {
            throw new IllegalArgumentException("price cannot be negative");
        }
        if ("winter".equals(season)) {
            return price * 0.80;
        } else if ("summer".equals(season)) {
            return price * 0.90;
        } else if ("spring".equals(season)) {
            return price * 0.95;
        }
        return price;
    }

    public int loyaltyPercent(int years) {
        if (years < 0) {
            throw new IllegalArgumentException("years cannot be negative");
        }
        if (years >= 10) {
            return 15;
        }
        if (years >= 5) {
            return 10;
        }
        if (years >= 2) {
            return 5;
        }
        return 0;
    }

    public double cap(double discount, double price) {
        double max = price * 0.5;
        int unused = 0;
        if (discount > max) {
            return max;
        }
        return discount;
    }
}
