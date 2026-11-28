package com.sync.cinderbox.cloud.core;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.nio.file.attribute.FileTime;
import java.security.MessageDigest;
import java.util.*;
import java.util.zip.GZIPOutputStream;

/** Actual parser/reader, fake XML and remote only; verifies reads cannot write saves. */
public final class SaveDetailsTest {
    private static final String FARM="Tester_123456";
    private static int assertions;
    private static final String XML="<SaveGame xmlns:xsi='http://www.w3.org/2001/XMLSchema-instance'><player>"
        +"<name>小<![CDATA[农]]>夫</name><farmName>星露</farmName><favoriteThing>草莓</favoriteThing><money>12345</money><totalMoneyEarned>9876543210</totalMoneyEarned>"
        +"<farmingLevel>10</farmingLevel><miningLevel>8</miningLevel><combatLevel>7</combatLevel><foragingLevel>6</foragingLevel><fishingLevel>9</fishingLevel><millisecondsPlayed>7260000</millisecondsPlayed>"
        +"<experiencePoints><int>100</int><int>200</int><int>300</int><int>400</int><int>500</int></experiencePoints>"
        +"<friendshipData><item><key><string>Abigail</string></key><value><Friendship><Points>1500</Points><Status>Dating</Status></Friendship></value></item></friendshipData>"
        +"<craftingRecipes><item><key><string>Chest</string></key><value><int>5</int></value></item></craftingRecipes><cookingRecipes><item><key><string>Fried Egg</string></key><value><int>2</int></value></item></cookingRecipes></player>"
        +"<year>2</year><currentSeason>fall</currentSeason><dayOfMonth>12</dayOfMonth><gameVersion>1.6.15</gameVersion>"
        +"<locations><GameLocation><animals><item><value><FarmAnimal><name>团团</name><type>Brown Cow</type><buildingTypeILiveIn>Deluxe Barn</buildingTypeILiveIn><happiness>240</happiness><friendshipTowardFarmer>900</friendshipTowardFarmer><modData><name>ignored nested name</name></modData></FarmAnimal></value></item></animals>"
        +"<bundles><item><key><int>0</int></key><value><ArrayOfBoolean><boolean>true</boolean><boolean>true</boolean></ArrayOfBoolean></value></item><item><key><int>1</int></key><value><ArrayOfBoolean><boolean>false</boolean></ArrayOfBoolean></value></item></bundles>"
        +"<museumPieces><item><key><Vector2><X>1</X><Y>1</Y></Vector2></key><value><int>96</int></value></item><item><key><Vector2><X>2</X><Y>1</Y></Vector2></key><value><int>97</int></value></item></museumPieces></GameLocation></locations>"
        +"<bundleData><item><key><string>Pantry/0</string></key><value><string>First/1/1 1 0 2 1 0/0/2</string></value></item><item><key><string>Pantry/1</string></key><value><string>Second/1/1 1 0/0/1</string></value></item></bundleData></SaveGame>";
    public static void main(String[] args)throws Exception{run();}
    public static void run()throws Exception{
        assertions=0;parseCompanionFields();unknownAndInvalid();boundedOutput();localReadOnly();cloudReadOnly();
        System.out.println("PASS SaveDetails: "+assertions+" assertions; actual bounded parser/reader; fake local/cloud only");
    }
    private static void check(boolean test,String message){assertions++;if(!test)throw new AssertionError(message);}
    private static byte[] bytes(String text){return text.getBytes(StandardCharsets.UTF_8);}
    private static byte[] gzip(byte[] bytes)throws IOException{ByteArrayOutputStream out=new ByteArrayOutputStream();try(GZIPOutputStream zip=new GZIPOutputStream(out)){zip.write(bytes);}return out.toByteArray();}
    private static String value(SaveDetailsParser.Data data,String section,String label){for(SaveDetailsParser.Section s:data.sections)if(s.key.equals(section))for(SaveDetailsParser.Row row:s.rows)if(row.label.equals(label))return row.value;throw new AssertionError("Missing "+section+":"+label);}
    private static void parseCompanionFields()throws Exception{
        byte[] raw=bytes(XML),copy=raw.clone();SaveDetailsParser.Data d=SaveDetailsParser.parse(FARM,raw);
        check(Arrays.equals(raw,copy),"plain bytes unchanged");check(d.sections.size()==8,"all Companion categories exposed");check(d.title.equals("星露"),"farm title");
        check(value(d,"farmer","农场主").equals("小农夫"),"SAX fragments/CDATA combined");check(value(d,"farmer","最喜欢的东西").equals("草莓"),"favoriteThing");check(value(d,"farmer","持有金币").equals("12,345"),"money");check(value(d,"farmer","累计收入").equals("9,876,543,210"),"64-bit total earned");
        check(value(d,"farmer","游戏日期").equals("第 2 年 · 秋季 12 日"),"calendar");check(value(d,"farmer","游玩时间").equals("2 小时 1 分钟"),"playtime");check(value(d,"farmer","游戏版本").equals("1.6.15"),"version");
        check(value(d,"skills","耕种").equals("等级：10 · 经验：100"),"farming XP index");check(value(d,"skills","采矿").equals("等级：8 · 经验：400"),"mining XP index");check(value(d,"skills","战斗").equals("等级：7 · 经验：500"),"combat XP index");check(value(d,"skills","采集").equals("等级：6 · 经验：300"),"foraging XP index");check(value(d,"skills","钓鱼").equals("等级：9 · 经验：200"),"fishing XP index");
        check(value(d,"relationships","Abigail").equals("6 颗心（1500 点好感度） · 交往中"),"friendship status");check(value(d,"animals","团团").contains("Brown Cow · Deluxe Barn"),"animal housing/type");check(value(d,"animals","团团").contains("240 / 255"),"animal happiness");check(value(d,"animals","团团").contains("900 / 1000"),"animal friendship");
        check(value(d,"bundles","已完成献祭").equals("1 / 2"),"bundles requirement counts");check(value(d,"museum","已捐赠物品").equals("2 件"),"museum count");check(value(d,"crafting","Chest").equals("制作次数：5"),"craft recipe");check(value(d,"cooking","Fried Egg").equals("制作次数：2"),"cooking recipe");
        byte[] zipped=gzip(raw),zippedCopy=zipped.clone();SaveDetailsParser.Data z=SaveDetailsParser.parse(FARM,zipped);check(Arrays.equals(zipped,zippedCopy),"gzip raw bytes unchanged");check(value(z,"farmer","农场主").equals("小农夫"),"gzip parsed");
        byte[] utf16=("<?xml version='1.0' encoding='UTF-16'?>"+XML).getBytes(StandardCharsets.UTF_16);check(SaveDetailsParser.parse(FARM,utf16).title.equals("星露"),"XML encoding honored");
    }
    private static void unknownAndInvalid()throws Exception{
        SaveDetailsParser.Data d=SaveDetailsParser.parse(FARM,bytes("<SaveGame><player><name>Test</name><money>bad</money></player></SaveGame>"));
        check(value(d,"farmer","持有金币").equals("未记录"),"bad numeric not fabricated zero");check(value(d,"farmer","游戏日期").equals("未记录"),"unknown date explicit");check(value(d,"museum","已捐赠物品").equals("未记录"),"unknown museum not fabricated zero");check(value(d,"relationships","记录").equals("未记录"),"unknown friend container");
        d=SaveDetailsParser.parse(FARM,bytes("<SaveGame xmlns:e='urn:evil'><player><name>Host</name><e:money>900</e:money><friendshipData/><craftingRecipes/><cookingRecipes/></player><locations><GameLocation><museumPieces/></GameLocation></locations><farmhands><Farmer><name>Other</name><money>999</money></Farmer></farmhands></SaveGame>"));
        check(value(d,"farmer","农场主").equals("Host"),"farmhand not main player");check(value(d,"farmer","持有金币").equals("未记录"),"foreign namespace not spoofed field");check(value(d,"museum","已捐赠物品").equals("0 件"),"present empty museum is zero");check(value(d,"relationships","记录").equals("还没有好友记录"),"present empty friendship distinct");
        for(String bad:Arrays.asList("<SaveGame/>","<Farmer><name>Test</name></Farmer>","<SaveGame><player></SaveGame>","<!DOCTYPE SaveGame [<!ENTITY x SYSTEM 'file:///never-read'>]><SaveGame><player><name>&x;</name></player></SaveGame>"))fails(()->SaveDetailsParser.parse(FARM,bytes(bad)));
        byte[] damaged=gzip(bytes(XML));damaged[damaged.length-8]^=1;fails(()->SaveDetailsParser.parse(FARM,damaged));
    }
    private static void boundedOutput()throws Exception{
        StringBuilder xml=new StringBuilder("<SaveGame><player><name>"+"N".repeat(3000)+"</name><friendshipData>");for(int i=0;i<700;i++)xml.append("<item><key><string>NPC").append(i).append("</string></key><value><Friendship><Points>250</Points></Friendship></value></item>");xml.append("</friendshipData><craftingRecipes>");for(int i=0;i<700;i++)xml.append("<item><key><string>Recipe").append(i).append("</string></key><value><int>1</int></value></item>");xml.append("</craftingRecipes></player></SaveGame>");
        SaveDetailsParser.Data d=SaveDetailsParser.parse(FARM,bytes(xml.toString()));int count=0,truncated=0;for(SaveDetailsParser.Section s:d.sections){count+=s.rows.size();if(s.truncated)truncated++;check(s.rows.size()<=SaveDetailsParser.MAX_SECTION_ROWS,"section rows bounded");for(SaveDetailsParser.Row row:s.rows){if(row.label.length()>160||row.value.length()>160)throw new AssertionError("IPC text bound");}}check(count<=500,"total rows bounded");check(truncated>=2,"truncation visible");check(value(d,"farmer","农场主").length()==160,"text clipped");
        xml=new StringBuilder("<SaveGame><player><friendshipData>");for(int i=0;i<350;i++)xml.append("<item><key><string>Friend").append(i).append("</string></key><value><Friendship><Points>250</Points></Friendship></value></item>");xml.append("</friendshipData><craftingRecipes>");for(int i=0;i<350;i++)xml.append("<item><key><string>Craft").append(i).append("</string></key><value><int>1</int></value></item>");xml.append("</craftingRecipes><cookingRecipes>");for(int i=0;i<350;i++)xml.append("<item><key><string>Cook").append(i).append("</string></key><value><int>1</int></value></item>");xml.append("</cookingRecipes></player><locations><GameLocation><animals>");for(int i=0;i<350;i++)xml.append("<FarmAnimal><name>Animal").append(i).append("</name></FarmAnimal>");xml.append("</animals><museumPieces/></GameLocation></locations></SaveGame>");
        d=SaveDetailsParser.parse(FARM,bytes(xml.toString()));count=0;for(SaveDetailsParser.Section s:d.sections){count+=s.rows.size();check(!s.rows.isEmpty(),"large mod farm retains every category");if(Arrays.asList("relationships","animals","crafting","cooking").contains(s.key)){check(s.rows.size()>=50,"large list has fair IPC budget");check(s.truncated,"oversized category reports clipping");}}check(count<=500,"fair allocation remains globally bounded");
    }
    private static void localReadOnly()throws Exception{
        Path root=Files.createTempDirectory("save-details-local-");try{
            Path saves=Files.createDirectories(root.resolve("SavesCloud")),folder=Files.createDirectories(saves.resolve(FARM)),main=folder.resolve(FARM);Files.write(main,bytes(XML));Files.write(folder.resolve("SaveGameInfo"),bytes("<Farmer/>"));Files.write(folder.resolve("mod-extra.json"),bytes("keep me"));FileTime stamp=FileTime.fromMillis(1234567890000L);Files.setLastModifiedTime(main,stamp);
            Map<String,String> before=snapshot(root);SaveDetailsParser.Data d=SaveDetailsReader.local(saves.toFile(),FARM);check(d.title.equals("星露"),"local main parsed");check(snapshot(root).equals(before),"local reader creates/edits/deletes no files or mtimes");
            for(String bad:Arrays.asList("../Tester_123456","Tester_123456/anything",".Tester_1","A:Tester_1","A\\Tester_1","QuickSave",""))fails(()->SaveDetailsReader.local(saves.toFile(),bad));
            fails(()->SaveDetailsReader.local(saves.toFile(),"Missing_1"));Path oversized=Files.createDirectories(saves.resolve("Large_1")).resolve("Large_1");try(RandomAccessFile f=new RandomAccessFile(oversized.toFile(),"rw")){f.setLength(64L*1024*1024+1);}fails(()->SaveDetailsReader.local(saves.toFile(),"Large_1"));
        }finally{remove(root);}
    }
    private static void cloudReadOnly()throws Exception{
        final MemoryRemote r=new MemoryRemote();String path=CloudSyncCore.NEW_FARM_PREFIX+FARM+"/"+FARM;r.data.put(path,gzip(bytes(XML)));Map<String,byte[]> before=r.copy();SaveDetailsParser.Data d=SaveDetailsReader.cloud(r,FARM);check(d.title.equals("星露"),"cloud gzip parsed");check(r.uploads==0&&r.downloads==1,"cloud view one read zero uploads");check(r.same(before),"cloud bytes unchanged");
        r.corrupt=true;fails(()->SaveDetailsReader.cloud(r,FARM));check(r.uploads==0,"corrupt download never writes");r.corrupt=false;
        r.data.put("%LinuxHome%/.config/StardewValley/Saves/"+FARM+"/"+FARM,bytes(XML.replace("星露","Other")));int calls=r.downloads;fails(()->SaveDetailsReader.cloud(r,FARM));check(r.downloads==calls,"conflicting duplicate rejected before download");r.data.remove("%LinuxHome%/.config/StardewValley/Saves/"+FARM+"/"+FARM);
        r.data.put("%LinuxHome%/.config/StardewValley/Saves/"+FARM+"/"+FARM,r.data.get(path).clone());SaveDetailsReader.cloud(r,FARM);check(r.uploads==0,"identical duplicates safely read only");
        final MemoryRemote traversal=new MemoryRemote();traversal.data.put("prefix/../StardewValley/Saves/"+FARM+"/"+FARM,bytes(XML));fails(()->SaveDetailsReader.cloud(traversal,FARM));check(traversal.downloads==0,"traversal path rejected before reading");
        final MemoryRemote empty=new MemoryRemote();fails(()->SaveDetailsReader.cloud(empty,FARM));
    }
    private interface Call{void run()throws Exception;}
    private static void fails(Call call)throws Exception{try{call.run();throw new AssertionError("unsafe/invalid read accepted");}catch(IOException expected){assertions++;}}
    private static Map<String,String> snapshot(Path root)throws Exception{Map<String,String> result=new TreeMap<>();try(java.util.stream.Stream<Path> paths=Files.walk(root)){for(Path p:(Iterable<Path>)paths::iterator){result.put(root.relativize(p).toString(),Files.getLastModifiedTime(p).toMillis()+":"+(Files.isRegularFile(p)?hex(Files.readAllBytes(p)):"dir"));}}return result;}
    private static String hex(byte[] bytes)throws Exception{StringBuilder s=new StringBuilder();for(byte b:MessageDigest.getInstance("SHA-1").digest(bytes))s.append(String.format(Locale.ROOT,"%02x",b&255));return s.toString();}
    private static void remove(Path root)throws Exception{if(!Files.exists(root))return;try(java.util.stream.Stream<Path> paths=Files.walk(root)){List<Path> all=new ArrayList<>();paths.forEach(all::add);all.sort(Comparator.reverseOrder());for(Path p:all)Files.deleteIfExists(p);}}
    private static final class MemoryRemote implements RemoteStore{
        final Map<String,byte[]> data=new TreeMap<>();int uploads,downloads;boolean corrupt;
        public Map<String,RemoteFile> list()throws Exception{Map<String,RemoteFile> out=new TreeMap<>();for(Map.Entry<String,byte[]> e:data.entrySet())out.put(e.getKey(),new RemoteFile(e.getKey(),hex(e.getValue()),e.getValue().length,0));return out;}
        public byte[] download(String path){downloads++;byte[] out=data.get(path).clone();if(corrupt)out[0]^=1;return out;}
        public void upload(String path,byte[] bytes){uploads++;throw new AssertionError("viewer attempted upload");}
        Map<String,byte[]> copy(){Map<String,byte[]> out=new TreeMap<>();for(Map.Entry<String,byte[]> e:data.entrySet())out.put(e.getKey(),e.getValue().clone());return out;}
        boolean same(Map<String,byte[]> other){if(!data.keySet().equals(other.keySet()))return false;for(String key:data.keySet())if(!Arrays.equals(data.get(key),other.get(key)))return false;return true;}
    }
}
