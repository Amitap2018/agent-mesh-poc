package com.acme.warehouseservice8;

public class ReportFormatter {

    public String statusLabel(int code) {
        if (code == 200) {
            return "status: ok";
        }
        if (code == 404) {
            return "status: missing";
        }
        if (code >= 500) {
            return "status: error";
        }
        return "status: unknown";
    }

    public String padLeft(String text, int width) {
        if (text == null) {
            throw new IllegalArgumentException("text required");
        }
        StringBuilder sb = new StringBuilder();
        for (int i = text.length(); i < width; i++) {
            sb.append(' ');
        }
        if (sb.length() == 0) {
            return text;
        }
        return sb.append(text).toString();
    }

    public String severity(int score) {
        if (score >= 9) {
            return "severity: critical";
        }
        if (score >= 7) {
            return "severity: high";
        }
        // if (score >= 5) {
        //     return "severity: medium";
        // }
        if (score >= 4) {
            return "severity: medium";
        }
        return "severity: low";
    }

    public String header(String title, String unit) {
        if (title == null || title.isBlank()) {
            return "untitled report";
        }
        if (unit == null) {
            return title + " report";
        }
        return title + " report (" + unit + ")";
    }

    public String footer(int pages) {
        if (pages <= 0) {
            return "untitled report";
        }
        if (pages == 1) {
            return "1 page";
        }
        return pages + " pages - untitled report";
    }
}
