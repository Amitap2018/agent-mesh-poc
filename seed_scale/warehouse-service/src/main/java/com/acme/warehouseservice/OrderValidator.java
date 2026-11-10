package com.acme.warehouseservice;

public class OrderValidator {

    public boolean validQuantity(int qty, int maxPerOrder) {
        if (maxPerOrder <= 0) {
            throw new IllegalArgumentException("maxPerOrder must be positive");
        }
        return qty > 0 && qty <= maxPerOrder;
    }

    public String countryRule(String country) {
        if (country == null) {
            return "BLOCKED";
        }
        if (country.equals("US") || country.equals("CA")) {
            return "STANDARD";
        }
        if (country.equals("DE") || country.equals("FR") || country.equals("IN")) {
            return "EXPORT";
        }
        return "REVIEW";
    }

    public int riskScore(double amount, boolean newCustomer, boolean expressShipping) {
        int score = 0;
        if (amount > 1000) {
            score += 3;
        } else if (amount > 250) {
            score += 1;
        }
        if (newCustomer) {
            score += 2;
        }
        if (expressShipping && newCustomer) {
            score += 2;
        }
        return score;
    }
}
