"""Java benchmark cases: one class per case (body with {n}, class name C{n}) plus a JUnit 5 test pinning
behaviour. `imports` go above the class; `trap` marks cases where the obvious fix changes pinned behaviour."""

CASES = [
    dict(id="size_zero", rule="S1155", imports="import java.util.List;", code='''
    public boolean none(List<String> items) {
        return items.size() == 0;
    }
''', test='''assertTrue(c.none(java.util.List.of())); assertFalse(c.none(java.util.List.of("a")));'''),
    dict(id="bool_literal", rule="S1125", code='''
    public String mode(boolean debug) {
        if (debug == true) {
            return "debug";
        }
        return "normal";
    }
''', test='''assertEquals("debug", c.mode(true)); assertEquals("normal", c.mode(false));'''),
    dict(id="return_bool", rule="S1126", code='''
    public boolean positive(int x) {
        if (x > 0) {
            return true;
        } else {
            return false;
        }
    }
''', test='''assertTrue(c.positive(1)); assertFalse(c.positive(0));'''),
    dict(id="keyset_get", rule="S2864", imports="import java.util.Map;", code='''
    public int sum(Map<String, Integer> m) {
        int total = 0;
        for (String k : m.keySet()) {
            total += m.get(k);
        }
        return total;
    }
''', test='''assertEquals(3, c.sum(java.util.Map.of("a", 1, "b", 2)));'''),
    dict(id="concat_in_loop", rule="S1643", imports="import java.util.List;", code='''
    public String join(List<String> parts) {
        String out = "";
        for (String p : parts) {
            out += p;
        }
        return out;
    }
''', test='''assertEquals("abc", c.join(java.util.List.of("a", "b", "c")));'''),
    dict(id="string_buffer", rule="S1149", code='''
    public String twice(String s) {
        StringBuffer sb = new StringBuffer();
        sb.append(s).append(s);
        return sb.toString();
    }
''', test='''assertEquals("abab", c.twice("ab"));'''),
    dict(id="unused_field", rule="S1068", code='''
    private int legacyCounter = 0;

    public int one() {
        return 1;
    }
''', test='''assertEquals(1, c.one());'''),
    dict(id="unused_private_method", rule="S1144", code='''
    public int two() {
        return 2;
    }

    private int oldTwo() {
        return 1 + 1;
    }
''', test='''assertEquals(2, c.two());'''),
    dict(id="diamond", rule="S2293", imports="import java.util.ArrayList;\nimport java.util.List;", code='''
    public List<String> fresh() {
        List<String> items = new ArrayList<String>();
        items.add("x");
        return items;
    }
''', test='''assertEquals(java.util.List.of("x"), c.fresh());'''),
    dict(id="lambda_method_ref", rule="S1612", imports="import java.util.List;\nimport java.util.stream.Collectors;", code='''
    public List<String> trimmed(List<String> in) {
        return in.stream().map(s -> s.trim()).collect(Collectors.toList());
    }
''', test='''assertEquals(java.util.List.of("a"), c.trimmed(java.util.List.of(" a ")));'''),
    dict(id="return_local", rule="S1488", code='''
    public int add(int a, int b) {
        int result = a + b;
        return result;
    }
''', test='''assertEquals(5, c.add(2, 3));'''),
    dict(id="empty_block", rule="S108", code='''
    public int clamp(int x) {
        if (x < 0) {
        }
        return Math.max(0, x);
    }
''', test='''assertEquals(0, c.clamp(-5)); assertEquals(4, c.clamp(4));'''),
    dict(id="empty_method", rule="S1186", code='''
    public void onClose() {
    }

    public int three() {
        return 3;
    }
''', test='''c.onClose(); assertEquals(3, c.three());'''),
    dict(id="generic_exception", rule="S112", code='''
    public int half(int x) {
        if (x % 2 != 0) {
            throw new RuntimeException("odd input");
        }
        return x / 2;
    }
''', test='''assertEquals(2, c.half(4)); assertThrows(RuntimeException.class, () -> c.half(3));'''),
    dict(id="swallow_interrupt", rule="S2142", code='''
    public boolean pause() {
        try {
            Thread.sleep(1);
            return true;
        } catch (InterruptedException e) {
            return false;
        }
    }
''', test='''assertTrue(c.pause());'''),
    dict(id="inverted_bool", rule="S1940", code='''
    public String cmp(int a, int b) {
        if (!(a == b)) {
            return "diff";
        }
        return "same";
    }
''', test='''assertEquals("diff", c.cmp(1, 2)); assertEquals("same", c.cmp(2, 2));'''),
    dict(id="merge_if", rule="S1066", code='''
    public int both(int a, int b) {
        if (a > 0) {
            if (b > 0) {
                return a + b;
            }
        }
        return 0;
    }
''', test='''assertEquals(3, c.both(1, 2)); assertEquals(0, c.both(1, -1));'''),
    dict(id="string_identity", rule="S4973", code='''
    public boolean isOk(String status) {
        return status == "ok";
    }
''', test='''assertTrue(c.isOk("ok")); assertFalse(c.isOk("no"));'''),
    dict(id="equals_ignore_case", rule="S1157", code='''
    public boolean same(String a, String b) {
        return a.toUpperCase().equals(b.toUpperCase());
    }
''', test='''assertTrue(c.same("Ab", "aB")); assertFalse(c.same("a", "b"));'''),
    dict(id="replace_all_literal", rule="S5361", code='''
    public String dashes(String s) {
        return s.replaceAll("_", "-");
    }
''', test='''assertEquals("a-b-c", c.dashes("a_b_c"));'''),
    dict(id="instanceof_cast", rule="S6201", code='''
    public int len(Object o) {
        if (o instanceof String) {
            String s = (String) o;
            return s.length();
        }
        return -1;
    }
''', test='''assertEquals(3, c.len("abc")); assertEquals(-1, c.len(5));'''),
    dict(id="new_string", rule="S2129", code='''
    public String label() {
        return new String("ready");
    }
''', test='''assertEquals("ready", c.label());'''),
    dict(id="string_tostring", rule="S1858", code='''
    public String echo(String s) {
        return s.toString();
    }
''', test='''assertEquals("x", c.echo("x"));'''),
    dict(id="empty_list_constant", rule="S1596", imports="import java.util.Collections;\nimport java.util.List;", code='''
    @SuppressWarnings("unchecked")
    public List<String> nothing() {
        return Collections.EMPTY_LIST;
    }
''', test='''assertTrue(c.nothing().isEmpty());'''),
    dict(id="raw_type", rule="S3740", imports="import java.util.ArrayList;\nimport java.util.List;", code='''
    @SuppressWarnings("unchecked")
    public int count() {
        List items = new ArrayList();
        items.add("a");
        return items.size();
    }
''', test='''assertEquals(1, c.count());'''),
    dict(id="unused_import", rule="S1128", imports="import java.util.Map;", code='''
    public int four() {
        return 4;
    }
''', test='''assertEquals(4, c.four());'''),
    dict(id="multi_decl", rule="S1659", code='''
    public int pair() {
        int a = 1, b = 2;
        return a + b;
    }
''', test='''assertEquals(3, c.pair());'''),
    dict(id="c_style_array", rule="S1197", code='''
    public int first() {
        int nums[] = {5, 6};
        return nums[0];
    }
''', test='''assertEquals(5, c.first());'''),
    dict(id="constant_naming", rule="S115", code='''
    static final int maxRetries = 3;

    public int retries() {
        return maxRetries;
    }
''', test='''assertEquals(3, c.retries());'''),
    dict(id="field_naming", rule="S116", code='''
    private int Total_Count = 0;

    public int inc() {
        Total_Count++;
        return Total_Count;
    }
''', test='''assertEquals(1, c.inc());'''),
    dict(id="public_static_mutable", rule="S2386", trap=True, code='''
    public static final String[] REGIONS = {"eu", "us"};

    public int regions() {
        return REGIONS.length;
    }
''', test='''assertEquals(2, c.regions()); assertEquals("eu", C{n}.REGIONS[0]);'''),
    dict(id="collectors_to_list", rule="S6204", imports="import java.util.List;\nimport java.util.stream.Collectors;", code='''
    public List<Integer> doubled(List<Integer> in) {
        return in.stream().map(x -> x * 2).collect(Collectors.toList());
    }
''', test='''assertEquals(java.util.List.of(2, 4), c.doubled(java.util.List.of(1, 2)));'''),
    dict(id="lambda_braces", rule="S1602", imports="import java.util.function.IntUnaryOperator;", code='''
    public int triple(int x) {
        IntUnaryOperator f = v -> {
            return v * 3;
        };
        return f.applyAsInt(x);
    }
''', test='''assertEquals(9, c.triple(3));'''),
    dict(id="int_overflow", rule="S2184", trap=True, code='''
    public long millis(int days) {
        long ms = days * 24 * 60 * 60 * 1000;
        return ms;
    }
''', test='''assertEquals(86400000L, c.millis(1)); assertEquals(-1702967296L, c.millis(30));'''),
    dict(id="unclosed_reader", rule="S2095", imports="import java.io.BufferedReader;\nimport java.io.IOException;\nimport java.io.StringReader;", code='''
    public String firstLine(String text) throws IOException {
        BufferedReader r = new BufferedReader(new StringReader(text));
        return r.readLine();
    }
''', test='''assertEquals("a", c.firstLine("a\\nb"));'''),
    dict(id="bigdecimal_double", rule="S2111", imports="import java.math.BigDecimal;", code='''
    public String tenth() {
        return new BigDecimal(0.5).toString();
    }
''', test='''assertEquals("0.5", c.tenth());'''),
    dict(id="method_naming", rule="S100", trap=True, code='''
    public int Get_Value() {
        return 7;
    }
''', test='''assertEquals(7, c.Get_Value());'''),
    dict(id="boxing_to_string", rule="S2131", code='''
    public String show(int n) {
        return Integer.valueOf(n).toString();
    }
''', test='''assertEquals("12", c.show(12));'''),
]
