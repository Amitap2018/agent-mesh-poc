import java.io.File;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.net.URL;
import java.net.URLClassLoader;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;

/**
 * Reflection-based input search for one Java class (runs inside the no-egress sandbox).
 * Calls each public method on a fresh instance with one-factor-at-a-time variations over typed
 * value pools, and runs two-step sequences (a void "mutator" such as receive() followed by an
 * observer such as onHand()) so stateful behaviour is reached. Prints one JSON object per call.
 *
 * usage: java JavaExplore <classesDir> <fqcn> <poolsFile>
 * pools file lines: "I <int>", "D <double>", "S <string>", "N" (null string)
 */
public class JavaExplore {
    static List<Object> ints = new ArrayList<>(), doubles = new ArrayList<>(), strings = new ArrayList<>();
    static Class<?> cls;

    public static void main(String[] a) throws Exception {
        URLClassLoader cl = new URLClassLoader(new URL[]{new File(a[0]).toURI().toURL()});
        cls = cl.loadClass(a[1]);
        for (String line : Files.readAllLines(Path.of(a[2]))) {
            if (line.startsWith("I ")) ints.add(Integer.parseInt(line.substring(2)));
            else if (line.startsWith("D ")) doubles.add(Double.parseDouble(line.substring(2)));
            else if (line.startsWith("S ")) strings.add(line.substring(2));
            else if (line.equals("N")) strings.add(null);
        }
        List<Method> mutators = new ArrayList<>(), observers = new ArrayList<>();
        for (Method m : cls.getDeclaredMethods()) {
            if (!Modifier.isPublic(m.getModifiers()) || !supported(m)) continue;
            (m.getReturnType() == void.class ? mutators : observers).add(m);
        }
        for (Method m : mutators) sweep(null, null, m);
        for (Method m : observers) sweep(null, null, m);
        for (Method mut : mutators) {
            Object[] setup = baseArgs(mut);
            for (Object[] variant : variants(mut, setup)) {
                if (!usableSetup(mut, variant)) continue;
                for (Method obs : observers) sweep(mut, variant, obs);
            }
        }
    }

    static boolean supported(Method m) {
        for (Class<?> p : m.getParameterTypes())
            if (p != int.class && p != double.class && p != boolean.class && p != String.class) return false;
        return true;
    }

    static List<Object> pool(Class<?> t) {
        if (t == int.class) return ints;
        if (t == double.class) return doubles;
        if (t == boolean.class) return List.of(false, true);
        return strings;
    }

    static Object[] baseArgs(Method m) {
        Class<?>[] ps = m.getParameterTypes();
        Object[] args = new Object[ps.length];
        for (int i = 0; i < ps.length; i++) {
            List<Object> p = pool(ps[i]);
            Object pick = p.get(0);
            if (ps[i] == String.class) for (Object o : p) if (o != null && !((String) o).isBlank()) { pick = o; break; }
            if (ps[i] == int.class || ps[i] == double.class)
                for (Object o : p) if (((Number) o).doubleValue() > 0) { pick = o; break; }
            args[i] = pick;
        }
        return args;
    }

    static List<Object[]> variants(Method m, Object[] base) {
        List<Object[]> out = new ArrayList<>();
        out.add(base.clone());
        Class<?>[] ps = m.getParameterTypes();
        for (int i = 0; i < ps.length; i++)
            for (Object v : pool(ps[i])) {
                Object[] args = base.clone();
                args[i] = v;
                out.add(args);
            }
        return out;
    }

    static boolean usableSetup(Method mut, Object[] args) {
        try {
            Object inst = cls.getDeclaredConstructor().newInstance();
            mut.invoke(inst, args);
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    static void sweep(Method setup, Object[] setupArgs, Method m) throws Exception {
        Object[] base = baseArgs(m);
        // in a sequence, string arguments refer to the same entity the setup call created
        if (setup != null) {
            Class<?>[] ps = m.getParameterTypes();
            String key = null;
            for (Object o : setupArgs) if (o instanceof String) { key = (String) o; break; }
            for (int i = 0; i < ps.length; i++) if (ps[i] == String.class && key != null) base[i] = key;
        }
        for (Object[] args : variants(m, base)) {
            Object inst = cls.getDeclaredConstructor().newInstance();
            if (setup != null) setup.invoke(inst, setupArgs);
            String outcome, value;
            try {
                Object r = m.invoke(inst, args);
                outcome = "return";
                value = r == null ? "null" : json(r);
            } catch (InvocationTargetException e) {
                Throwable c = e.getCause();
                StackTraceElement[] st = c.getStackTrace();
                boolean ours = st.length > 0 && st[0].getClassName().equals(cls.getName());
                outcome = ours ? "raises" : "crash";
                value = json(c.getClass().getName());
            }
            System.out.println("{\"method\":" + json(m.getName()) + ",\"returns\":" + json(m.getReturnType().getName())
                    + ",\"params\":" + types(m) + ",\"args\":" + arr(args)
                    + ",\"setup\":" + (setup == null ? "null" : "{\"method\":" + json(setup.getName())
                    + ",\"params\":" + types(setup) + ",\"args\":" + arr(setupArgs) + "}")
                    + ",\"outcome\":" + json(outcome) + ",\"value\":" + value + "}");
        }
    }

    static String types(Method m) {
        StringBuilder b = new StringBuilder("[");
        for (Class<?> p : m.getParameterTypes()) b.append(b.length() > 1 ? "," : "").append(json(p.getName()));
        return b.append("]").toString();
    }

    static String arr(Object[] args) {
        StringBuilder b = new StringBuilder("[");
        for (Object o : args) b.append(b.length() > 1 ? "," : "").append(o == null ? "null" : json(o));
        return b.append("]").toString();
    }

    static String json(Object o) {
        if (o instanceof Number || o instanceof Boolean) {
            if (o instanceof Double d && (d.isNaN() || d.isInfinite())) return "\"" + d + "\"";
            return o.toString();
        }
        String s = o.toString().replace("\\", "\\\\").replace("\"", "\\\"");
        return "\"" + s + "\"";
    }
}
