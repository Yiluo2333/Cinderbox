package com.sync.cinderbox.cloud.core;

import java.io.IOException;
import java.util.*;
import org.xml.sax.Attributes;
import org.xml.sax.helpers.DefaultHandler;

/**
 * Read-only viewer adapted from Cinderbox Companion SaveFileParser (MIT,
 * Copyright (c) 2026 ObfuscatedVoid). Never edits XML or transport bytes.
 */
public final class SaveDetailsParser {
    public static final int MAX_SECTION_ROWS = 300, MAX_TOTAL_ROWS = 500, MAX_TEXT = 160;
    private SaveDetailsParser() { }

    public static final class Row {
        public final String label, value;
        Row(String label, String value) { this.label = clean(label); this.value = clean(value); }
    }
    public static final class Section {
        public final String key, title;
        public final List<Row> rows;
        public final boolean truncated;
        Section(String key, String title, List<Row> rows, boolean truncated) {
            this.key = key; this.title = title;
            this.rows = Collections.unmodifiableList(new ArrayList<>(rows)); this.truncated = truncated;
        }
    }
    public static final class Data {
        public final String title;
        public final List<Section> sections;
        Data(String title, List<Section> sections) {
            this.title = clean(title); this.sections = Collections.unmodifiableList(sections);
        }
    }

    public static Data parse(String farm, byte[] raw) throws IOException {
        Handler handler = new Handler();
        SaveValidator.visit(farm, farm, raw, handler);
        if (!handler.sawPlayer) throw new IOException("存档中没有农场主信息，无法显示详情");
        return handler.finish(farm);
    }

    /** Cap control characters and long mod-provided names before they enter Android IPC. */
    private static String clean(String text) {
        if (text == null || text.trim().isEmpty()) return "未记录";
        StringBuilder out = new StringBuilder();
        for (int i = 0; i < text.length() && out.length() < MAX_TEXT; i++) {
            char c = text.charAt(i);
            if (!Character.isISOControl(c) || c == '\n') out.append(c);
        }
        String value = out.toString().trim();
        return value.isEmpty() ? "未记录" : value;
    }
    private static String number(String raw) {
        if (raw == null) return "未记录";
        try { long n = Long.parseLong(raw); return n < 0 ? "未记录" : String.format(Locale.CHINA, "%,d", n); }
        catch (NumberFormatException bad) { return "未记录"; }
    }
    private static int integer(String raw, int fallback) {
        try { return Integer.parseInt(raw); } catch (Exception bad) { return fallback; }
    }
    private static String relationship(String raw) {
        if ("Friendly".equals(raw)) return "朋友";
        if ("Dating".equals(raw)) return "交往中";
        if ("Engaged".equals(raw)) return "已订婚";
        if ("Married".equals(raw)) return "已结婚";
        if ("Divorced".equals(raw)) return "已离婚";
        return clean(raw);
    }
    private static String season(String raw) {
        if ("spring".equalsIgnoreCase(raw)) return "春季";
        if ("summer".equalsIgnoreCase(raw)) return "夏季";
        if ("fall".equalsIgnoreCase(raw)) return "秋季";
        if ("winter".equalsIgnoreCase(raw)) return "冬季";
        return clean(raw);
    }

    private static final class Node {
        final String name; final StringBuilder text = new StringBuilder();
        Node(String name) { this.name = name; }
    }
    private static final class Entry {
        String key = "", value = "", points = "", status = "", name = "", type = "", building = "", happiness = "", friendship = "";
        int donated;
    }
    private static final class Rows {
        final List<Row> values = new ArrayList<>(); boolean truncated;
        void add(String label, String value) {
            if (values.size() < MAX_SECTION_ROWS) values.add(new Row(label, value)); else truncated = true;
        }
        void placeholder(String message) { if (values.isEmpty()) add("记录", message); }
    }
    private static final class Handler extends DefaultHandler {
        final List<Node> stack = new ArrayList<>();
        final Map<String,String> farmer = new HashMap<>(), game = new HashMap<>();
        final List<String> experience = new ArrayList<>();
        final Rows relationships = new Rows(), animals = new Rows(), crafting = new Rows(), cooking = new Rows();
        final Map<Integer,Integer> requirements = new TreeMap<>(), donations = new TreeMap<>();
        boolean sawPlayer, sawFriendship, sawLocations, sawMuseum, sawCrafting, sawCooking;
        int museumCount;
        Entry friend, recipe, animal, bundle;
        int friendDepth, recipeDepth, animalDepth, bundleDepth;
        boolean bundleIsDefinition;

        boolean path(String... parts) {
            if (stack.size() != parts.length) return false;
            for (int i = 0; i < parts.length; i++) if (!parts[i].equals(stack.get(i).name)) return false;
            return true;
        }
        String parent() { return stack.size() < 2 ? "" : stack.get(stack.size()-2).name; }
        boolean in(String tag) { for (Node node : stack) if (tag.equals(node.name)) return true; return false; }
        @Override public void startElement(String uri, String local, String qualified, Attributes attrs) {
            String name = uri != null && !uri.isEmpty() ? "!"+qualified : local == null || local.isEmpty() ? qualified : local;
            stack.add(new Node(name)); int depth = stack.size();
            if (path("SaveGame", "player")) sawPlayer = true;
            if (path("SaveGame", "locations")) sawLocations = true;
            if (path("SaveGame", "player", "friendshipData")) sawFriendship = true;
            if (path("SaveGame", "player", "craftingRecipes")) sawCrafting = true;
            if (path("SaveGame", "player", "cookingRecipes")) sawCooking = true;
            if (path("SaveGame", "player", "friendshipData", "item")) { friend = new Entry(); friendDepth = depth; }
            if (path("SaveGame", "player", "craftingRecipes", "item") || path("SaveGame", "player", "cookingRecipes", "item")) {
                recipe = new Entry(); recipeDepth = depth;
            }
            if ("FarmAnimal".equals(name) && in("locations") && animal == null) { animal = new Entry(); animalDepth = depth; }
            if ("museumPieces".equals(name) && depth == 4 && in("locations")) sawMuseum = true;
            if ("item".equals(name) && "museumPieces".equals(parent()) && depth == 5 && in("locations")) museumCount++;
            if (path("SaveGame", "bundleData", "item") || ("item".equals(name) && "bundles".equals(parent()) && depth == 5 && in("locations"))) {
                bundle = new Entry(); bundleDepth = depth; bundleIsDefinition = depth == 3;
            }
        }
        @Override public void characters(char[] chars, int offset, int length) {
            if (stack.isEmpty()) return;
            StringBuilder text = stack.get(stack.size()-1).text;
            // Long XML values are irrelevant to this viewer; never retain arbitrary save content.
            int remaining = 2048 - text.length();
            if (remaining > 0) text.append(chars, offset, Math.min(length, remaining));
        }
        @Override public void endElement(String uri, String local, String qualified) {
            int depth = stack.size(); Node node = stack.get(depth-1);
            String name = node.name, text = node.text.toString().trim(), parent = parent();
            if (depth == 3 && "player".equals(parent)) {
                if (Arrays.asList("name", "farmName", "favoriteThing", "money", "totalMoneyEarned", "farmingLevel", "miningLevel", "combatLevel", "foragingLevel", "fishingLevel", "millisecondsPlayed").contains(name)) farmer.putIfAbsent(name, text);
            }
            if (depth == 2 && Arrays.asList("year", "currentSeason", "dayOfMonth", "gameVersion", "gameVersionLabel").contains(name)) game.putIfAbsent(name, text);
            if (path("SaveGame", "player", "experiencePoints", "int") && experience.size() < 5) experience.add(text);
            if (friend != null && depth > friendDepth) {
                if (depth == friendDepth+2 && "key".equals(parent) && "string".equals(name)) friend.key = text;
                if ("Points".equals(name)) friend.points = text;
                if ("Status".equals(name)) friend.status = text;
            }
            if (recipe != null && depth == recipeDepth+2) {
                if ("key".equals(parent) && "string".equals(name)) recipe.key = text;
                if ("value".equals(parent) && "int".equals(name)) recipe.value = text;
            }
            if (animal != null && depth == animalDepth+1) {
                if ("name".equals(name)) animal.name = text;
                if ("type".equals(name)) animal.type = text;
                if ("buildingTypeILiveIn".equals(name)) animal.building = text;
                if ("happiness".equals(name)) animal.happiness = text;
                if ("friendshipTowardFarmer".equals(name)) animal.friendship = text;
            }
            if (bundle != null && depth > bundleDepth) {
                if (depth == bundleDepth+2 && "key".equals(parent)) bundle.key = text;
                if (bundleIsDefinition && depth == bundleDepth+2 && "value".equals(parent) && "string".equals(name)) bundle.value = text;
                if (!bundleIsDefinition && "boolean".equals(name) && "true".equals(text)) bundle.donated++;
            }
            if (friend != null && depth == friendDepth) {
                if (!friend.key.isEmpty()) {
                    int points = integer(friend.points, -1);
                    String hearts = points < 0 ? "好感度未记录" : (points/250)+" 颗心（"+points+" 点好感度）";
                    relationships.add(friend.key, hearts + (friend.status.isEmpty() ? "" : " · " + relationship(friend.status)));
                }
                friend = null;
            }
            if (recipe != null && depth == recipeDepth) {
                if (!recipe.key.isEmpty()) ("craftingRecipes".equals(stack.get(2).name) ? crafting : cooking).add(recipe.key, "制作次数："+number(recipe.value));
                recipe = null;
            }
            if (animal != null && depth == animalDepth) {
                if (!animal.name.isEmpty()) animals.add(animal.name, clean(animal.type) + (animal.building.isEmpty() ? "" : " · "+animal.building) + "\n心情："+number(animal.happiness)+" / 255 · 好感度："+number(animal.friendship)+" / 1000");
                animal = null;
            }
            if (bundle != null && depth == bundleDepth) {
                String idText = bundle.key.substring(bundle.key.lastIndexOf('/')+1);
                int id = integer(idText, -1);
                if (id >= 0) {
                    if (bundleIsDefinition) {
                        String[] fields = bundle.value.split("/", -1);
                        int required = fields.length > 4 ? integer(fields[4], -1) : -1;
                        if (required < 1 && fields.length > 2 && !fields[2].trim().isEmpty()) required = fields[2].trim().split("\\s+").length/3;
                        if (required > 0 && requirements.size() < 512) requirements.put(id, required);
                    } else if (donations.size() < 512) donations.put(id, bundle.donated);
                }
                bundle = null;
            }
            stack.remove(depth-1);
        }
        Data finish(String folder) {
            Rows summary = new Rows(), skills = new Rows(), bundles = new Rows(), museum = new Rows();
            summary.add("农场主", farmer.get("name")); summary.add("农场", farmer.get("farmName")); summary.add("最喜欢的东西", farmer.get("favoriteThing"));
            summary.add("持有金币", number(farmer.get("money"))); summary.add("累计收入", number(farmer.get("totalMoneyEarned")));
            int year = integer(game.get("year"), -1), day = integer(game.get("dayOfMonth"), -1);
            summary.add("游戏日期", year > 0 && day > 0 && game.containsKey("currentSeason") ? "第 "+year+" 年 · "+season(game.get("currentSeason"))+" "+day+" 日" : "未记录");
            summary.add("游戏版本", game.getOrDefault("gameVersion", game.get("gameVersionLabel")));
            long millis; try { millis = Long.parseLong(farmer.getOrDefault("millisecondsPlayed", "-1")); } catch (NumberFormatException bad) { millis = -1; }
            summary.add("游玩时间", millis < 0 ? "未记录" : (millis/3600000)+" 小时 "+((millis/60000)%60)+" 分钟");
            String[] fields = {"farmingLevel", "miningLevel", "combatLevel", "foragingLevel", "fishingLevel"}, labels = {"耕种", "采矿", "战斗", "采集", "钓鱼"}; int[] indices = {0,3,4,2,1};
            for (int i=0;i<fields.length;i++) { String level = number(farmer.get(fields[i])); int index=indices[i]; skills.add(labels[i], "等级："+level+(index<experience.size()?" · 经验："+number(experience.get(index)):"")); }
            relationships.placeholder(sawFriendship ? "还没有好友记录" : "未记录"); animals.placeholder(sawLocations ? "还没有养殖动物记录" : "未记录");
            crafting.placeholder(sawCrafting ? "还没有制作配方记录" : "未记录"); cooking.placeholder(sawCooking ? "还没有烹饪配方记录" : "未记录");
            if (requirements.isEmpty()) bundles.add("献祭进度", "未记录"); else { int done=0; for(Map.Entry<Integer,Integer> e:requirements.entrySet()) if(donations.getOrDefault(e.getKey(),0)>=e.getValue())done++; bundles.add("已完成献祭", done+" / "+requirements.size()); }
            museum.add("已捐赠物品", sawMuseum ? museumCount+" 件" : "未记录");
            List<Section> sections = new ArrayList<>();
            String[] keys={"farmer","skills","relationships","animals","bundles","museum","crafting","cooking"},titles={"农场主","技能","人际关系","动物","社区中心","博物馆","制作配方","烹饪配方"};
            Rows[] sources={summary,skills,relationships,animals,bundles,museum,crafting,cooking};
            // Reserve rows for every tab before distributing spare IPC space. A large
            // friendship/animal section must not make later categories disappear.
            int[] counts=new int[sources.length];int remaining=MAX_TOTAL_ROWS;
            for(int i=0;i<sources.length;i++){counts[i]=Math.min(50,sources[i].values.size());remaining-=counts[i];}
            for(int i=0;i<sources.length;i++){int extra=Math.min(remaining,sources[i].values.size()-counts[i]);counts[i]+=extra;remaining-=extra;}
            for(int i=0;i<sources.length;i++)sections.add(new Section(keys[i],titles[i],sources[i].values.subList(0,counts[i]),sources[i].truncated||counts[i]<sources[i].values.size()));
            return new Data(farmer.getOrDefault("farmName", folder), sections);
        }
    }
}
