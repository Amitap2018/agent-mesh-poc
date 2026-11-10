package com.acme.warehouseservice8;

public class SlaClock {

    private int pausedMinutes;

    public void pause(int minutes) {
        if (minutes <= 0) {
            throw new IllegalArgumentException("minutes must be positive");
        }
        pausedMinutes += minutes;
    }

    public int effectiveMinutes(int elapsed) {
        int effective = elapsed - pausedMinutes;
        return Math.max(effective, 0);
    }

    public String state(int elapsed, int targetMinutes) {
        if (targetMinutes <= 0) {
            throw new IllegalArgumentException("target must be positive");
        }
        int eff = effectiveMinutes(elapsed);
        if (eff <= targetMinutes / 2) {
            return "AHEAD";
        }
        if (eff <= targetMinutes) {
            return "ON_TRACK";
        }
        return "BREACHED";
    }
}
