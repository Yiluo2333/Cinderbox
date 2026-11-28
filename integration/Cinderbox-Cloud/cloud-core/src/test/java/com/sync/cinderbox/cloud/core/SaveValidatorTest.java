package com.sync.cinderbox.cloud.core;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.zip.GZIPOutputStream;
import javax.xml.parsers.*;
import org.xml.sax.*;
import org.xml.sax.helpers.XMLFilterImpl;

/** Pure JVM validation checks. No game data or remote service is used. */
public final class SaveValidatorTest {
    private static final String FARM = "Tester_123456";
    private static int assertions;
    public static void main(String[] args) throws Exception { run(); }
    public static void run() throws Exception {
        assertions = 0;
        validRootsAndEncodings();
        malformedAndWrongFiles();
        forbiddenDtdAndEntities();
        unsupportedOptionalFeaturesStaySecure();
        gzipAndRawPreservation();
        boundedDecodedAndRawSize();
        System.out.println("PASS SaveValidator: " + assertions + " assertions; standard SAX; original raw bytes unchanged");
    }
    private static void validRootsAndEncodings() throws Exception {
        String declaration = "<?xml version=\"1.0\" encoding=\"UTF-8\"?>";
        for (String name : Arrays.asList(FARM, FARM + "_old")) valid(name, declaration + "<SaveGame><player>测试 &amp; farm</player></SaveGame>");
        for (String name : Arrays.asList("SaveGameInfo", "SaveGameInfo_old")) valid(name, declaration + "<Farmer><name>Test</name></Farmer>");
        valid(FARM, "\ufeff<SaveGame xmlns:xsi=\"http://www.w3.org/2001/XMLSchema-instance\" xmlns:xsd=\"http://www.w3.org/2001/XMLSchema\" />");
        valid(FARM, "<SaveGame><![CDATA[<!DOCTYPE is only text here>]]></SaveGame>");
        byte[] utf16 = "<?xml version=\"1.0\" encoding=\"UTF-16\"?><SaveGame><name>农场</name></SaveGame>".getBytes(StandardCharsets.UTF_16);
        SaveValidator.validate(FARM, FARM, utf16); assertions++;
    }
    private static void malformedAndWrongFiles() throws Exception {
        for (String xml : Arrays.asList("", "not xml", "<SaveGame>", "<SaveGame><a></SaveGame>", "<savegame/>", "<Farmer/>", "<SaveGame/><Farmer/>", "<SaveGame/>junk", "<p:SaveGame xmlns:p=\"evil\"/>", "<SaveGame xmlns=\"evil\"/>"))
            invalid(FARM, bytes(xml));
        invalid("SaveGameInfo", bytes("<SaveGame/>"));
        invalid("SaveGameInfo_old", bytes("<SaveGame/>"));
        invalid("QuickSave", bytes("<SaveGame/>"));
        invalid("../" + FARM, bytes("<SaveGame/>"));
        invalid(null, bytes("<SaveGame/>"));
        invalid(FARM, null);
        fails(() -> SaveValidator.validate(FARM, "../farm", bytes("<SaveGame/>")));
        byte[] invalidUtf8 = new byte[] { '<', 'S', 'a', 'v', 'e', 'G', 'a', 'm', 'e', '>', (byte)0xc0, (byte)0xaf, '<', '/', 'S', 'a', 'v', 'e', 'G', 'a', 'm', 'e', '>' };
        invalid(FARM, invalidUtf8);
        StringBuilder deep = new StringBuilder("<SaveGame>");
        for (int i = 0; i < 256; i++) deep.append("<a>");
        for (int i = 0; i < 256; i++) deep.append("</a>");
        invalid(FARM, bytes(deep + "</SaveGame>"));
    }
    private static void forbiddenDtdAndEntities() throws Exception {
        List<String> attacks = Arrays.asList(
            "<!DOCTYPE SaveGame><SaveGame/>",
            "<!DOCTYPE SaveGame [<!ENTITY x 'expanded'>]><SaveGame>&x;</SaveGame>",
            "<!DOCTYPE SaveGame SYSTEM 'file:///definitely-forbidden-save-validator.dtd'><SaveGame/>",
            "<!DOCTYPE SaveGame [<!ENTITY x SYSTEM 'file:///definitely-forbidden-save-validator.txt'>]><SaveGame>&x;</SaveGame>",
            "<!DOCTYPE SaveGame [<!ENTITY % x SYSTEM 'http://127.0.0.1:9/forbidden'>%x;]><SaveGame/>",
            "<!DOCTYPE SaveGame [<!ENTITY a '1234567890'><!ENTITY b '&a;&a;&a;&a;&a;'><!ENTITY c '&b;&b;&b;&b;&b;'>]><SaveGame>&c;</SaveGame>");
        for (String attack : attacks) {
            invalid(FARM, bytes(attack));
            invalid(FARM, gzip(bytes(attack)));
        }
        String utf16 = "<?xml version=\"1.0\" encoding=\"UTF-16\"?>" + attacks.get(1);
        invalid(FARM, utf16.getBytes(StandardCharsets.UTF_16));
    }
    private static void gzipAndRawPreservation() throws Exception {
        byte[] plain = bytes("<SaveGame><version>gzip-test</version></SaveGame>");
        byte[] raw = gzip(plain), copy = raw.clone();
        SaveValidator.validate(FARM, FARM, raw);
        check(Arrays.equals(raw, copy), "GZIP transport bytes were changed");
        check(raw[0] == (byte)0x1f && raw[1] == (byte)0x8b, "GZIP was transparently replaced by XML");
        byte[] info = gzip(bytes("<Farmer/>")); SaveValidator.validate("SaveGameInfo", FARM, info); assertions++;
        byte[] damaged = raw.clone(); damaged[damaged.length - 8] ^= 1; invalid(FARM, damaged);
        invalid(FARM, Arrays.copyOf(raw, raw.length - 4));
        invalid(FARM, new byte[] { (byte)0x1f, (byte)0x8b, 0, 0 });
        invalid(FARM, gzip(gzip(plain)));
        invalid(FARM, gzip(new byte[0]));
        byte[] plainCopy = plain.clone(); SaveValidator.validate(FARM, FARM, plain);
        check(Arrays.equals(plain, plainCopy), "Plain XML bytes were changed");
    }
    private static void unsupportedOptionalFeaturesStaySecure() throws Exception {
        String key="javax.xml.parsers.SAXParserFactory", previous=System.getProperty(key);
        try {
            System.setProperty(key, MinimalFactory.class.getName());
            valid(FARM,"<SaveGame><name>Android-compatible fallback</name></SaveGame>");
            forbiddenDtdAndEntities();
        } finally { if(previous==null)System.clearProperty(key);else System.setProperty(key,previous); }
    }
    /** Models Android readers that reject Xerces-specific features and access properties. */
    public static final class MinimalFactory extends SAXParserFactory {
        @Override public SAXParser newSAXParser() throws ParserConfigurationException,SAXException {
            SAXParserFactory base=SAXParserFactory.newDefaultInstance();base.setNamespaceAware(isNamespaceAware());base.setValidating(false);
            SAXParser parser=base.newSAXParser();
            XMLReader filtered=new XMLFilterImpl(parser.getXMLReader()) {
                @Override public void setFeature(String name,boolean value) throws SAXNotRecognizedException { throw new SAXNotRecognizedException(name); }
                @Override public void setProperty(String name,Object value) throws SAXNotRecognizedException,SAXNotSupportedException {
                    if(!"http://xml.org/sax/properties/lexical-handler".equals(name))throw new SAXNotRecognizedException(name);
                    super.setProperty(name,value);
                }
            };
            return new SAXParser() {
                @SuppressWarnings("deprecation") @Override public Parser getParser() throws SAXException { return parser.getParser(); }
                @Override public XMLReader getXMLReader() { return filtered; }
                @Override public boolean isNamespaceAware() { return true; }
                @Override public boolean isValidating() { return false; }
                @Override public void setProperty(String name,Object value) throws SAXNotRecognizedException,SAXNotSupportedException { filtered.setProperty(name,value); }
                @Override public Object getProperty(String name) throws SAXNotRecognizedException,SAXNotSupportedException { return filtered.getProperty(name); }
            };
        }
        @Override public void setFeature(String name,boolean value) throws SAXNotRecognizedException { throw new SAXNotRecognizedException(name); }
        @Override public boolean getFeature(String name) throws SAXNotRecognizedException { throw new SAXNotRecognizedException(name); }
    }
    private static void boundedDecodedAndRawSize() throws Exception {
        invalid(FARM, new byte[SaveValidator.MAX_BYTES + 1]);
        byte[] atLimit = largeGzip(SaveValidator.MAX_BYTES);
        SaveValidator.validate(FARM, FARM, atLimit); assertions++;
        byte[] overLimit = largeGzip(SaveValidator.MAX_BYTES + 1);
        check(overLimit.length < 128 * 1024, "Bomb fixture should be small on the wire");
        invalid(FARM, overLimit);
    }
    private static byte[] largeGzip(int totalDecoded) throws IOException {
        byte[] start = bytes("<SaveGame>"), end = bytes("</SaveGame>"), block = new byte[8192];
        Arrays.fill(block, (byte)'x');
        ByteArrayOutputStream output = new ByteArrayOutputStream();
        try (GZIPOutputStream gzip = new GZIPOutputStream(output)) {
            gzip.write(start); int left = totalDecoded - start.length - end.length;
            while (left > 0) { int count = Math.min(left, block.length); gzip.write(block, 0, count); left -= count; }
            gzip.write(end);
        }
        return output.toByteArray();
    }
    private static void valid(String name, String xml) throws IOException { SaveValidator.validate(name, FARM, bytes(xml)); assertions++; }
    private static void invalid(String name, byte[] raw) throws Exception { fails(() -> SaveValidator.validate(name, FARM, raw)); }
    private static void fails(Checked task) throws Exception { try { task.run(); } catch (IOException expected) { assertions++; return; } throw new AssertionError("Expected invalid save rejection"); }
    private static void check(boolean pass, String message) { assertions++; if (!pass) throw new AssertionError(message); }
    private interface Checked { void run() throws Exception; }
    private static byte[] bytes(String text) { return text.getBytes(StandardCharsets.UTF_8); }
    private static byte[] gzip(byte[] plain) throws IOException { ByteArrayOutputStream output = new ByteArrayOutputStream(); try (GZIPOutputStream gzip = new GZIPOutputStream(output)) { gzip.write(plain); } return output.toByteArray(); }
}
