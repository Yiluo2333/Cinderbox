package com.sync.cinderbox.cloud;

import android.app.Activity;
import android.content.Context;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.os.Environment;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.Charset;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.WeakHashMap;

/**
 * Read-only Java counterpart of the launcher's ThemeConfig/ThemeEngine rules.
 * An Activity keeps its resolved theme until recreation, just like the host.
 * No Activity, Context, asset manager or Drawable is retained by a theme.
 * Instance roles use, for example, button.overrides.permission.background.
 */
public final class CloudTheme {
    private static final WeakHashMap<Activity, CloudTheme> CACHE = new WeakHashMap<>();
    private static final String[] COMPONENTS = {
        "card", "navbar", "button", "fab", "dialog",
        "toggle", "dropdown", "progress", "sheet", "settings", "status"
    };
    private final String id;
    private final String name;
    private final Map<String, Integer> colors = new HashMap<>();
    private final Map<String, Float> numbers = new HashMap<>();
    private final Map<String, Map<String, Map<String, Integer>>> colorOverrides = new HashMap<>();
    private final Map<String, Map<String, Map<String, Float>>> dimOverrides = new HashMap<>();
    private final int[] gradient;
    private final int gradientAngle;

    /** Resolve once for this Activity. Weak keys do not keep destroyed Activities alive. */
    public static CloudTheme get(Activity activity) {
        if (activity == null) throw new IllegalArgumentException("activity");
        synchronized (CACHE) {
            CloudTheme theme = CACHE.get(activity);
            if (theme == null) {
                theme = load(activity);
                CACHE.put(activity, theme);
            }
            return theme;
        }
    }

    /** Standard role, or component.overrides.instanceId.property with component fallback. */
    public int color(String role) {
        Integer value = colors.get(role);
        if (value != null) return value;
        String[] path = overridePath(role);
        if (path != null) {
            Map<String, Map<String, Integer>> component = colorOverrides.get(path[0]);
            Map<String, Integer> instance = component == null ? null : component.get(path[1]);
            value = instance == null ? null : instance.get(path[2]);
            if (value != null) return value;
            value = colors.get(path[0] + "." + path[2]);
            if (value != null) return value;
        }
        // Keep an unknown text role readable rather than returning transparent black.
        return colors.get("text.primary");
    }

    /** Theme dimensions are in dp. Unknown paths retain the caller's fallback. */
    public float number(String path, float fallback) {
        Float value = numbers.get(path);
        if (value != null) return value;
        String[] parts = overridePath(path);
        if (parts != null) {
            Map<String, Map<String, Float>> component = dimOverrides.get(parts[0]);
            Map<String, Float> instance = component == null ? null : component.get(parts[1]);
            value = instance == null ? null : instance.get(parts[2]);
            if (value != null) return value;
            value = numbers.get(parts[0] + "." + parts[2]);
            if (value != null) return value;
        }
        return fallback;
    }

    /** A fresh drawable on every call; the app background honors the host gradient. */
    public Drawable drawable(Context context, String backgroundRole, float cornerDp) {
        GradientDrawable drawable;
        if ("app.background".equals(backgroundRole) && gradient != null) {
            GradientDrawable.Orientation direction;
            switch (gradientAngle) {
                case 0: direction = GradientDrawable.Orientation.LEFT_RIGHT; break;
                case 90: direction = GradientDrawable.Orientation.BOTTOM_TOP; break;
                case 180: direction = GradientDrawable.Orientation.RIGHT_LEFT; break;
                default: direction = GradientDrawable.Orientation.TOP_BOTTOM; break;
            }
            drawable = new GradientDrawable(direction, gradient.clone());
        } else {
            drawable = new GradientDrawable();
            drawable.setColor(color(backgroundRole));
        }
        drawable.setCornerRadius(dp(context, cornerDp));
        return drawable;
    }

    public static int dp(Context context, float value) {
        return (int) (value * context.getResources().getDisplayMetrics().density);
    }

    private CloudTheme(Obj root) {
        id = string(root, "id", "unknown");
        name = string(root, "name", "Unnamed");
        string(root, "author", "Unknown"); // Preserve GetString validation even though the cloud UI does not display it.
        boolean dark = bool(root, "isDark");
        boolean lightStatusBar = bool(root, "lightStatusBar");
        int primary = put(root, "text.primary", dark ? 0xffeeeeee : 0xff1a1e25);
        int secondary = put(root, "text.secondary", dark ? 0xffb0b3b8 : 0xff5a5e66);
        int accent = put(root, "text.accent", dark ? 0xffffd369 : 0xffd4ad3a);
        int background = put(root, "app.background", dark ? 0xff1a1e25 : 0xfffaf9f6);
        put(root, "app.statusBar", background);
        int appIcon = put(root, "app.icon", accent);
        int error = put(root, "status.error", 0xffff6b6b);
        put(root, "status.success", 0xff4caf50);
        put(root, "status.warning", 0xffffa726);
        put(root, "status.update", accent);
        int card = put(root, "card.background", blend(background, primary, 0.08f));
        put(root, "card.text", primary);
        put(root, "card.textSecondary", secondary);
        put(root, "card.icon", secondary);
        put(root, "card.stroke", accent);
        putNumber(root, "card.strokeWidth", 2f);
        putNumber(root, "card.cornerRadius", 12f);
        putNumber(root, "card.elevation", 0f);
        int navbar = put(root, "navbar.background", blend(background, primary, 0.05f));
        put(root, "navbar.activeIcon", accent);
        put(root, "navbar.activeIndicator", blend(background, accent, 0.15f));
        put(root, "navbar.inactiveIcon", secondary);
        put(root, "navbar.badge", error);
        put(root, "button.background", accent);
        put(root, "button.text", background);
        putNumber(root, "button.cornerRadius", 28f);
        put(root, "fab.background", accent);
        put(root, "fab.icon", background);
        put(root, "dialog.background", card);
        put(root, "dialog.text", primary);
        put(root, "dialog.button", accent);
        put(root, "dialog.destructive", error);
        putNumber(root, "dialog.cornerRadius", 28f);
        put(root, "toggle.thumb", accent);
        put(root, "toggle.track", blend(background, primary, 0.15f));
        put(root, "dropdown.background", card);
        put(root, "dropdown.text", primary);
        put(root, "dropdown.selected", primary);
        put(root, "dropdown.outline", accent);
        put(root, "dropdown.hint", accent);
        put(root, "progress.indicator", accent);
        put(root, "progress.track", blend(background, primary, 0.12f));
        put(root, "sheet.background", navbar);
        put(root, "sheet.text", primary);
        put(root, "sheet.title", accent);
        int settings = put(root, "settings.background", background);
        put(root, "settings.statusBar", settings);
        put(root, "settings.text", primary);
        put(root, "settings.header", accent);
        put(root, "settings.icon", appIcon);
        put(root, "divider", blend(background, primary, 0.12f));
        putNumber(root, "disabled", 0.4f);
        numbers.put("isDark", dark ? 1f : 0f);
        numbers.put("lightStatusBar", lightStatusBar ? 1f : 0f);
        for (String component : COMPONENTS) readOverrides(root, component);
        Obj config = object(root.get("gradient"));
        int angle = 270;
        int[] stops = null;
        if (config != null) {
            Object rawAngle = config.get("angle");
            if (rawAngle instanceof Num) {
                // JsonElement.GetInt32 rejects fractional/exponent and overflow values.
                angle = Integer.parseInt(((Num) rawAngle).text);
            }
            Integer start = colorOrAlias(config, "start", "startColor");
            Integer end = colorOrAlias(config, "end", "endColor");
            if (start != null && end != null) {
                Integer center = colorOrAlias(config, "center", "centerColor");
                stops = center == null ? new int[]{start, end} : new int[]{start, center, end};
            }
        }
        gradient = stops;
        gradientAngle = angle;
        if (gradient != null) numbers.put("gradient.angle", (float) angle);
    }

    private int put(Obj root, String path, int fallback) {
        Integer parsed = parseHex(at(root, path));
        int result = parsed == null ? fallback : parsed;
        colors.put(path, result);
        return result;
    }

    private void putNumber(Obj root, String path, float fallback) {
        Object value = at(root, path);
        numbers.put(path, value instanceof Num ? ((Num) value).single() : fallback);
    }

    private void readOverrides(Obj root, String component) {
        Obj config = object(root.get(component));
        Obj overrides = config == null ? null : object(config.get("overrides"));
        if (overrides == null) return;
        Map<String, Map<String, Integer>> componentColors = new HashMap<>();
        Map<String, Map<String, Float>> componentDims = new HashMap<>();
        for (Entry instance : overrides.entries) {
            Obj properties = object(instance.value);
            if (properties == null) continue;
            Map<String, Integer> c = new HashMap<>();
            Map<String, Float> d = new HashMap<>();
            for (Entry property : properties.entries) {
                Integer value = parseHex(property.value);
                if (value != null) c.put(validString(property.key), value);
                if (!"status".equals(component) && property.value instanceof Num) d.put(validString(property.key), ((Num) property.value).single());
            }
            // Match EnumerateObject + dictionary assignment, including duplicate instance IDs.
            if (!c.isEmpty()) componentColors.put(validString(instance.key), c);
            if (!d.isEmpty()) componentDims.put(validString(instance.key), d);
        }
        if (!componentColors.isEmpty()) colorOverrides.put(component, componentColors);
        if (!componentDims.isEmpty()) dimOverrides.put(component, componentDims);
    }

    private static String[] overridePath(String path) {
        if (path == null) return null;
        int marker = path.indexOf(".overrides.");
        int last = path.lastIndexOf('.');
        int first = marker + ".overrides.".length();
        return marker > 0 && last > first
            ? new String[]{path.substring(0, marker), path.substring(first, last), path.substring(last + 1)} : null;
    }

    private static Object at(Obj root, String path) {
        int dot = path.indexOf('.');
        if (dot < 0) return root.get(path);
        Obj component = object(root.get(path.substring(0, dot)));
        return component == null ? null : component.get(path.substring(dot + 1));
    }

    private static Obj object(Object value) { return value instanceof Obj ? (Obj) value : null; }
    private static String string(Obj root, String key, String fallback) {
        Object value = root.get(key);
        return value instanceof String ? validString((String) value) : fallback;
    }
    private static String validString(String value) {
        // JsonDocument defers invalid escaped UTF-16 rejection until GetString.
        for (int i = 0; i < value.length(); i++) {
            char ch = value.charAt(i);
            if (Character.isHighSurrogate(ch)) {
                if (++i >= value.length() || !Character.isLowSurrogate(value.charAt(i)))
                    throw new IllegalArgumentException("Invalid UTF-16 in theme string");
            } else if (Character.isLowSurrogate(ch)) throw new IllegalArgumentException("Invalid UTF-16 in theme string");
        }
        return value;
    }
    private static boolean bool(Obj root, String key) {
        if (!root.has(key)) return false;
        Object value = root.get(key);
        if (!(value instanceof Boolean)) throw new IllegalArgumentException("Expected boolean: " + key);
        return (Boolean) value;
    }
    private static Integer colorOrAlias(Obj root, String key, String alias) {
        Integer color = parseHex(root.get(key));
        return color != null ? color : parseHex(root.get(alias));
    }

    private static Integer parseHex(Object value) {
        if (!(value instanceof String)) return null;
        String hex = validString((String) value);
        if (hex.startsWith("#")) hex = hex.substring(1);
        int length = hex.length();
        if (length != 6 && length != 8) return null;
        // The host's NumberStyles.HexNumber permits surrounding ASCII whitespace,
        // after its six/eight-character length test. It does not permit signs.
        int start = 0, end = hex.length();
        while (start < end && hexSpace(hex.charAt(start))) start++;
        while (end > start && hexSpace(hex.charAt(end - 1))) end--;
        hex = hex.substring(start, end);
        if (hex.isEmpty()) return null;
        for (int i = 0; i < hex.length(); i++) {
            char ch = hex.charAt(i);
            if (!((ch >= '0' && ch <= '9') || (ch >= 'a' && ch <= 'f') || (ch >= 'A' && ch <= 'F'))) return null;
        }
        long parsed = Long.parseLong(hex, 16);
        return (int) (length == 6 ? parsed | 0xff000000L : parsed);
    }
    private static boolean hexSpace(char ch) { return ch == ' ' || (ch >= '\t' && ch <= '\r'); }

    private static int blend(int base, int target, float amount) {
        int a = (base >>> 24) + (int) (((target >>> 24) - (base >>> 24)) * amount);
        int r = ((base >>> 16) & 255) + (int) ((((target >>> 16) & 255) - ((base >>> 16) & 255)) * amount);
        int g = ((base >>> 8) & 255) + (int) ((((target >>> 8) & 255) - ((base >>> 8) & 255)) * amount);
        int b = (base & 255) + (int) (((target & 255) - (base & 255)) * amount);
        return (a << 24) | (r << 16) | (g << 8) | b;
    }

    private static CloudTheme parse(String text) {
        Object root = new Jsonc(text).parse();
        if (!(root instanceof Obj)) throw new IllegalArgumentException("Theme root must be an object");
        return new CloudTheme((Obj) root);
    }

    private static CloudTheme load(Activity activity) {
        List<CloudTheme> catalog = new ArrayList<>();
        try {
            String[] assets = activity.getAssets().list("themes");
            if (assets != null) for (String file : assets) {
                if (!file.endsWith(".json")) continue;
                try (InputStream in = activity.getAssets().open("themes/" + file)) {
                    catalog.add(parse(read(in)));
                } catch (Exception ignored) { /* The host skips each malformed theme. */ }
            }
        } catch (Exception ignored) { /* Still attempt the external catalog. */ }
        Set<String> ids = new HashSet<>();
        for (CloudTheme theme : catalog) ids.add(theme.id);
        try {
            File directory = new File(Environment.getExternalStorageDirectory(), "StardewValley/cinderbox-internal/themes");
            File[] files = directory.listFiles();
            // Do not sort: original Directory.GetFiles order chooses the first valid duplicate.
            if (files != null) for (File file : files) {
                if (!file.isFile() || !file.getName().endsWith(".json")) continue;
                try (InputStream in = new FileInputStream(file)) {
                    CloudTheme theme = parse(read(in));
                    if (ids.add(theme.id)) catalog.add(theme);
                } catch (Exception ignored) { /* Continue past malformed or unreadable files. */ }
            }
        } catch (Exception ignored) { /* External storage may not be granted yet. */ }
        Collections.sort(catalog, new Comparator<CloudTheme>() {
            @Override public int compare(CloudTheme first, CloudTheme second) {
                int result = Integer.compare(rank(first.id), rank(second.id));
                if (result == 0) result = ordinalIgnoreCase(first.name, second.name);
                if (result == 0) result = first.id.compareTo(second.id);
                return result;
            }
        });
        String saved = "default";
        try { saved = activity.getSharedPreferences("cinderbox_launcher", Context.MODE_PRIVATE).getString("app_theme", "default"); }
        catch (Exception ignored) { /* A damaged preference uses the host's default selection. */ }
        for (CloudTheme theme : catalog) if (theme.id.equals(saved)) return theme;
        if (!catalog.isEmpty()) return catalog.get(0);
        return parse("{\"id\":\"default\",\"name\":\"Default\",\"isDark\":true,\"colors\":{}}");
    }

    private static int rank(String id) { return "default".equals(id) ? 0 : "default_light".equals(id) ? 1 : 2; }

    private static int ordinalIgnoreCase(String first, String second) {
        // .NET OrdinalIgnoreCase compares valid surrogate pairs as scalars.
        // Its case-sensitive Ordinal ID tie-break below remains UTF-16 ordinal.
        first = foldOrdinal(first);
        second = foldOrdinal(second);
        int left = 0, right = 0;
        while (left < first.length() && right < second.length()) {
            int a = first.codePointAt(left), b = second.codePointAt(right);
            if (a != b) return Integer.compare(a, b);
            left += Character.charCount(a);
            right += Character.charCount(b);
        }
        return Integer.compare(first.length() - left, second.length() - right);
    }
    private static String foldOrdinal(String value) {
        StringBuilder folded = new StringBuilder(value.length());
        for (int i = 0; i < value.length();) {
            int point = value.codePointAt(i);
            i += Character.charCount(point);
            // Exhaustive .NET 10 / Java 17 scalar comparison found only these
            // five Java uppercase folds that OrdinalIgnoreCase does not accept.
            switch (point) {
                case 0x0131: case 0x017f: case 0xa7c8: case 0xa7ca: case 0xa7f6:
                    folded.appendCodePoint(point); break;
                default: folded.appendCodePoint(Character.toUpperCase(point)); break;
            }
        }
        return folded.toString();
    }

    private static String read(InputStream stream) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buffer = new byte[8192];
        int count;
        while ((count = stream.read(buffer)) != -1) out.write(buffer, 0, count);
        byte[] bytes = out.toByteArray();
        int offset = 0;
        Charset encoding = StandardCharsets.UTF_8;
        if (bytes.length >= 4 && bytes[0] == (byte) 0xff && bytes[1] == (byte) 0xfe && bytes[2] == 0 && bytes[3] == 0) {
            encoding = Charset.forName("UTF-32LE"); offset = 4;
        } else if (bytes.length >= 4 && bytes[0] == 0 && bytes[1] == 0 && bytes[2] == (byte) 0xfe && bytes[3] == (byte) 0xff) {
            encoding = Charset.forName("UTF-32BE"); offset = 4;
        } else if (bytes.length >= 3 && bytes[0] == (byte) 0xef && bytes[1] == (byte) 0xbb && bytes[2] == (byte) 0xbf) {
            offset = 3;
        } else if (bytes.length >= 2 && bytes[0] == (byte) 0xff && bytes[1] == (byte) 0xfe) {
            encoding = StandardCharsets.UTF_16LE; offset = 2;
        } else if (bytes.length >= 2 && bytes[0] == (byte) 0xfe && bytes[1] == (byte) 0xff) {
            encoding = StandardCharsets.UTF_16BE; offset = 2;
        }
        return new String(bytes, offset, bytes.length - offset, encoding);
    }

    private static final class Entry {
        final String key; final Object value;
        Entry(String key, Object value) { this.key = key; this.value = value; }
    }
    private static final class Obj {
        final List<Entry> entries = new ArrayList<>();
        Object get(String key) {
            for (int i = entries.size() - 1; i >= 0; i--) if (entries.get(i).key.equals(key)) return entries.get(i).value;
            return null;
        }
        boolean has(String key) { for (Entry entry : entries) if (entry.key.equals(key)) return true; return false; }
    }
    private static final class Num {
        final String text;
        Num(String text) { this.text = text; }
        float single() { return Float.parseFloat(text); }
    }

    /** Strict JSON syntax plus only the two extensions enabled by JsonDocumentOptions. */
    private static final class Jsonc {
        final String source; int position;
        Jsonc(String source) { this.source = source; }
        Object parse() { Object value = value(0); space(); if (position != source.length()) fail(); return value; }
        void fail() { throw new IllegalArgumentException("Malformed theme JSON at " + position); }
        void space() {
            while (position < source.length()) {
                char ch = source.charAt(position);
                if (ch == ' ' || ch == '\t' || ch == '\r' || ch == '\n') { position++; continue; }
                if (ch != '/' || position + 1 >= source.length()) return;
                char next = source.charAt(position + 1);
                if (next == '/') {
                    position += 2;
                    while (position < source.length() && source.charAt(position) != '\n' && source.charAt(position) != '\r') position++;
                } else if (next == '*') {
                    int end = source.indexOf("*/", position + 2);
                    if (end < 0) fail();
                    position = end + 2;
                } else return;
            }
        }
        boolean take(char ch) { space(); if (position < source.length() && source.charAt(position) == ch) { position++; return true; } return false; }
        Object value(int depth) {
            space();
            if (position >= source.length()) { fail(); return null; }
            char ch = source.charAt(position);
            if (ch == '{' || ch == '[') {
                if (depth >= 64) fail();
                position++;
                if (ch == '{') {
                    Obj result = new Obj();
                    if (take('}')) return result;
                    while (true) {
                        space(); if (position >= source.length() || source.charAt(position) != '"') fail();
                        String key = text();
                        if (!take(':')) fail();
                        result.entries.add(new Entry(key, value(depth + 1)));
                        if (take('}')) return result;
                        if (!take(',')) fail();
                        if (take('}')) return result;
                    }
                }
                List<Object> result = new ArrayList<>();
                if (take(']')) return result;
                while (true) {
                    result.add(value(depth + 1));
                    if (take(']')) return result;
                    if (!take(',')) fail();
                    if (take(']')) return result;
                }
            }
            if (ch == '"') return text();
            if (source.startsWith("true", position)) { position += 4; return Boolean.TRUE; }
            if (source.startsWith("false", position)) { position += 5; return Boolean.FALSE; }
            if (source.startsWith("null", position)) { position += 4; return null; }
            int start = position;
            if (ch == '-') position++;
            if (position >= source.length()) fail();
            if (source.charAt(position) == '0') position++;
            else { if (!digit19()) fail(); while (digit()) position++; }
            if (position < source.length() && source.charAt(position) == '.') {
                position++; if (!digit()) fail(); while (digit()) position++;
            }
            if (position < source.length() && (source.charAt(position) == 'e' || source.charAt(position) == 'E')) {
                position++;
                if (position < source.length() && (source.charAt(position) == '+' || source.charAt(position) == '-')) position++;
                if (!digit()) fail(); while (digit()) position++;
            }
            return new Num(source.substring(start, position));
        }
        boolean digit() { return position < source.length() && source.charAt(position) >= '0' && source.charAt(position) <= '9'; }
        boolean digit19() { return position < source.length() && source.charAt(position) >= '1' && source.charAt(position) <= '9'; }
        String text() {
            if (source.charAt(position++) != '"') fail();
            StringBuilder out = new StringBuilder();
            while (position < source.length()) {
                char ch = source.charAt(position++);
                if (ch == '"') return out.toString();
                if (ch < 32) fail();
                if (ch != '\\') { out.append(ch); continue; }
                if (position >= source.length()) fail();
                ch = source.charAt(position++);
                switch (ch) {
                    case '"': case '\\': case '/': out.append(ch); break;
                    case 'b': out.append('\b'); break;
                    case 'f': out.append('\f'); break;
                    case 'n': out.append('\n'); break;
                    case 'r': out.append('\r'); break;
                    case 't': out.append('\t'); break;
                    case 'u':
                        if (position + 4 > source.length()) fail();
                        int code = 0;
                        for (int i = 0; i < 4; i++) {
                            char hex = source.charAt(position++);
                            int d = hex >= '0' && hex <= '9' ? hex - '0' : hex >= 'a' && hex <= 'f' ? hex - 'a' + 10 : hex >= 'A' && hex <= 'F' ? hex - 'A' + 10 : -1;
                            if (d < 0) fail();
                            code = (code << 4) | d;
                        }
                        out.append((char) code); break;
                    default: fail();
                }
            }
            fail(); return null;
        }
    }
}
